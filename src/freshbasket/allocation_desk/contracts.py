"""整篮分配工作台的领域契约。

与 M1–M6 单行流水线不同，本模块一次处理同一购物篮的多条缺货行：
候选库存是篮子内共享资源，需要在行间守恒分配，并按“先补齐行数、
再保候选顺位”的词典序目标取舍。
"""
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal


# 缺货行结论。
FULFILLED = 'FULFILLED'
UNFULFILLED = 'UNFULFILLED'

# 决策状态。
PENDING_CONFIRMATION = 'PENDING_CONFIRMATION'
SUPERSEDED = 'SUPERSEDED'

# 候选对某行不可用的原因码（沿用 coldchain_gate 语义，新增整篮专属码）。
INSUFFICIENT_BRANCH_STOCK = 'INSUFFICIENT_BRANCH_STOCK'
NEAR_EXPIRY_FOR_LINE = 'EXPIRY_MARGIN'
NO_SHARE_LEFT = 'NO_SHARE_LEFT'
LINE_DEMAND_UNMEETABLE = 'LINE_DEMAND_UNMEETABLE'

REJECTION_LABELS = {
    'INGREDIENT_UNVERIFIED': '配料表待核验',
    'ALLERGEN_MISMATCH': '过敏原或交叉接触',
    'DIFFERENT_BRAND': '未授权更换品牌',
    'ROUTE_TEMP_UNAVAILABLE': '配送温层不支持',
    'NO_STOCK_SNAPSHOT': '同仓无可核实库存',
    INSUFFICIENT_BRANCH_STOCK: '同仓可售件数不足',
    NEAR_EXPIRY_FOR_LINE: '到货时已进入该行临期窗口',
    'PACK_OVERFILL': '替代规格超出容差',
    'TOTAL_PRICE_LIMIT': '替代合计金额超过上限',
    NO_SHARE_LEFT: '共享库存被整篮方案优先让给其他缺货行',
    LINE_DEMAND_UNMEETABLE: '可用候选合计无法补齐该行',
}


def timestamp(value):
    result = datetime.fromisoformat(value)
    if result.tzinfo is None:
        raise ValueError('TIMESTAMP_TIMEZONE_REQUIRED')
    return result


@dataclass(frozen=True)
class StockEvent:
    """同仓库存事件，复用货架快照的可见性与隔离规则。"""

    sku: str
    branch: str
    effective: datetime
    recorded: datetime
    version: int
    on_shelf: int
    pending: int
    hold: int
    expires: datetime

    @classmethod
    def read(cls, item):
        counts = tuple(item[key] for key in ('on_shelf', 'pending', 'hold'))
        if any(type(number) is not int or number < 0 for number in counts):
            raise ValueError('INVALID_INVENTORY_COUNTS')
        return cls(item['sku'], item['branch'], timestamp(item['effective']),
                   timestamp(item['recorded']), item['version'], *counts,
                   timestamp(item['expires']))

    @property
    def sellable(self):
        return max(0, self.on_shelf - self.pending - self.hold)


@dataclass(frozen=True)
class Product:
    sku: str
    name: str
    brand: str
    chain: str
    grams: Decimal
    price: Decimal
    allergens: tuple[str, ...] | None

    @classmethod
    def read(cls, item):
        allergens = None if item.get('allergens') is None else tuple(item['allergens'])
        return cls(item['sku'], item['name'], item['brand'], item['chain'],
                   Decimal(str(item['grams'])), Decimal(str(item['price'])), allergens)


@dataclass(frozen=True)
class BasketLine:
    """一条缺货行。

    need_g 为该行需要补齐的净重；min_shelf_hours 是该行自己的临期窗口
    阈值（不同行可不同），候选在该行运达时刻的剩余保质期恰等于阈值时
    即判定进入临期窗口，不得替给该行。
    """

    line_id: str
    missing_sku: str
    need_g: Decimal
    arrival_at: datetime
    min_shelf_hours: int
    allowed_chains: frozenset[str]
    excluded_allergens: frozenset[str]
    allow_brand_change: bool
    cost_cap: Decimal
    max_overfill: Decimal = Decimal('0.3')

    @classmethod
    def read(cls, item):
        arrival = timestamp(item['arrival_at'])
        return cls(
            str(item['line_id']), item['missing_sku'], Decimal(str(item['need_g'])),
            arrival, int(item['min_shelf_hours']), frozenset(item['delivery_chains']),
            frozenset(item.get('excluded_allergens', ())),
            bool(item.get('allow_brand_change', True)),
            Decimal(str(item['cost_cap'])),
            Decimal(str(item.get('max_overfill', 0.3))),
        )


@dataclass(frozen=True)
class CandidateOption:
    """候选对一条缺货行的可用关系。

    rank 从 1 开始，是该候选在该行推荐顺位中的名次（由上游召回/重排
    给出，工作台不再重新排序）。units 是补齐该行净重所需的件数，
    按向上取整计算。
    """

    line_id: str
    sku: str
    rank: int
    units: int
    cost_cents: int

    @property
    def edge_key(self):
        return self.line_id, self.sku


@dataclass(frozen=True)
class Allocation:
    line_id: str
    sku: str
    units: int
    rank: int


@dataclass(frozen=True)
class LineOutcome:
    line_id: str
    status: str
    allocations: tuple[Allocation, ...] = ()
    rejected: tuple[tuple[str, str], ...] = ()  # (sku, reason)

    @property
    def units(self):
        return sum(item.units for item in self.allocations)


@dataclass(frozen=True)
class BasketPlan:
    """一个决策时点上整篮可确认的替代方案。"""

    basket_id: str
    branch: str
    decided_at: datetime
    stock_basis: dict
    outcomes: tuple[LineOutcome, ...]
    fulfilled_count: int
    rank_cost: int
    status: str = PENDING_CONFIRMATION
    plan_id: str = ''
    supersedes: str = ''
    note: str = ''

    def allocations(self):
        for outcome in self.outcomes:
            yield from outcome.allocations


@dataclass(frozen=True)
class DecisionRecord:
    """决策账本中的一条不可变记录。"""

    plan: BasketPlan
    trigger: str
    stock_event_versions: tuple[tuple[str, int], ...] = field(default_factory=tuple)
