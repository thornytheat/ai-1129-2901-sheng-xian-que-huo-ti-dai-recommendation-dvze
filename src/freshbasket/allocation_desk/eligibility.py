"""逐行候选硬闸与临期窗口判定。

工作台不重新排序：调用方通过 candidate_ranking 给出每个候选在各行的
推荐顺位（1 为首选）。这里只做硬约束判定，且库存与保质期都按
“候选替给哪一行”逐行核验——同一 SKU 对 A 行合规、对 B 行可能已
进入 B 行的临期窗口而不可用。
"""
from datetime import datetime, timedelta
from decimal import ROUND_CEILING

from .contracts import (
    INSUFFICIENT_BRANCH_STOCK,
    NEAR_EXPIRY_FOR_LINE,
    BasketLine,
    CandidateOption,
    Product,
)

NO_STOCK_SNAPSHOT = 'NO_STOCK_SNAPSHOT'

# 与 M4 coldchain_gate 保持一致的硬闸顺序，确保多原因同时命中时
# 输出稳定、可对账。
GATE_ORDER = (
    'INGREDIENT_UNVERIFIED',
    'ALLERGEN_MISMATCH',
    'DIFFERENT_BRAND',
    'ROUTE_TEMP_UNAVAILABLE',
    'NO_STOCK_SNAPSHOT',
    INSUFFICIENT_BRANCH_STOCK,
    NEAR_EXPIRY_FOR_LINE,
    'PACK_OVERFILL',
    'TOTAL_PRICE_LIMIT',
)


def units_for(line: BasketLine, product: Product) -> int:
    """按向上取整件数补齐该行净重。"""
    amount = (line.need_g / product.grams).to_integral_value(rounding=ROUND_CEILING)
    return int(amount)


def gate_reasons(line, product, source_brand, stock):
    """返回候选对该行命中的全部硬闸原因码，固定业务顺序。"""

    reasons = []
    if product.allergens is None and line.excluded_allergens:
        reasons.append('INGREDIENT_UNVERIFIED')
    elif product.allergens is not None and line.excluded_allergens.intersection(product.allergens):
        reasons.append('ALLERGEN_MISMATCH')
    if not line.allow_brand_change and product.brand != source_brand:
        reasons.append('DIFFERENT_BRAND')
    if product.chain not in line.allowed_chains:
        reasons.append('ROUTE_TEMP_UNAVAILABLE')
    if not stock:
        reasons.append(NO_STOCK_SNAPSHOT)
    else:
        # 库存是整篮共享资源：单候选不在这里按件数硬判，能否分到由
        # 分配器在所有缺货行间守恒求解；这里只核验逐行临期窗口。
        # 末端排除：剩余保质期恰等于阈值时即进入临期窗口（TRAP-23）。
        # 窗口按“该行”的运达时刻与阈值逐行计算。
        expires = datetime.fromisoformat(stock['expires'])
        if expires <= line.arrival_at + timedelta(hours=line.min_shelf_hours):
            reasons.append(NEAR_EXPIRY_FOR_LINE)
    units = units_for(line, product)
    surplus = product.grams * units - line.need_g
    if surplus > line.need_g * line.max_overfill:
        reasons.append('PACK_OVERFILL')
    if product.price * units > line.cost_cap:
        reasons.append('TOTAL_PRICE_LIMIT')
    return tuple(sorted(reasons, key=GATE_ORDER.index))


def build_options(lines, products, stock, candidate_ranking=None, rejected=None):
    """生成每行通过硬闸的候选选项，并在 rejected 中留痕全部拦截。

    candidate_ranking: {line_id: [sku, ...]} 推荐顺位；缺省时按 SKU 排序，
      保证纯库存场景仍有确定名次。
    rejected: 可选字典，调用后填入 {line_id: [(sku, reason), ...]}，
      只记录第一道（固定顺序中的首个）硬闸，避免重复噪声，同时保留
      “临期不可替”这类关键解释。
    """

    catalog = {item.sku: item for item in products}
    options = []
    rejected = rejected if rejected is not None else {}
    for line in lines:
        ranking = candidate_ranking.get(line.line_id) if candidate_ranking else None
        if not ranking:
            ranking = sorted(item.sku for item in products if item.sku != line.missing_sku)
        rank_by_sku = {sku: index for index, sku in enumerate(ranking, 1)}
        source_brand = catalog[line.missing_sku].brand
        line_rejections = []
        for sku in ranking:
            product = catalog.get(sku)
            if product is None or sku == line.missing_sku:
                continue
            reasons = gate_reasons(line, product, source_brand, stock.get(sku))
            if reasons:
                line_rejections.append((sku, reasons[0]))
                continue
            units = units_for(line, product)
            options.append(CandidateOption(
                line_id=line.line_id, sku=sku, rank=rank_by_sku.get(sku, len(ranking)),
                units=units, cost_cents=int(product.price * units * 100),
            ))
        rejected[line.line_id] = line_rejections
    return tuple(options)
