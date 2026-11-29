"""整篮分配工作台服务层：把契约、资格、优化与账本串成业务入口。"""
from dataclasses import replace

from .allocator import solve_basket
from .contracts import (
    REJECTION_LABELS,
    BasketLine,
    Product,
    timestamp,
)
from .dataloader import select_basket
from .eligibility import build_options
from .ledger import replay
from .stockview import stock_view


def _load_lines(basket):
    return tuple(BasketLine.read(item) for item in basket['lines'])


def _load_products(source):
    return tuple(Product.read(item) for item in source['products'])


def _scoped_inventory(basket, source):
    """按篮子的 SKU 范围裁剪库存事件，避免跨场景共享库存串扰。"""

    scope = set(basket.get('sku_scope', ()))
    if not scope:
        return list(source['inventory_events'])
    return [item for item in source['inventory_events'] if item.get('sku') in scope]


def _ranking(basket):
    return {item['line_id']: list(item['candidate_ranking'])
            for item in basket['lines']}


def plan_at(basket, products, inventory_records, cutoff_iso, note=''):
    """在单一决策时点上计算整篮可确认方案。"""

    lines = _load_lines(basket)
    decided_at = timestamp(cutoff_iso)
    snapshot, issues = stock_view(inventory_records, basket['branch'], cutoff_iso)
    rejections = {}
    options = build_options(lines, products, snapshot, _ranking(basket), rejections)
    plan = solve_basket(basket['id'], basket['branch'], decided_at, lines,
                        options, snapshot, rejections=rejections, note=note)
    if issues:
        plan = replace(plan, note='；'.join([text for text in [plan.note] if text] +
                                            [f'隔离 {sku}：{reason}' for sku, reason in issues]))
    return plan


def run_basket(identifier):
    """按场景内置时间线完整重放，返回 (basket, products, ledger)。"""

    from .dataloader import read_baskets
    source = read_baskets()
    basket = select_basket(identifier)
    products = _load_products(source)
    inventory = _scoped_inventory(basket, source)

    def planner(cutoff, snapshot):
        lines = _load_lines(basket)
        rejections = {}
        options = build_options(lines, products, snapshot, _ranking(basket), rejections)
        return solve_basket(basket['id'], basket['branch'], timestamp(cutoff),
                            lines, options, snapshot, rejections=rejections)

    ledger = replay(basket['id'], basket['branch'], _load_lines(basket),
                    inventory, basket['timeline'], planner)
    return basket, products, ledger


# ---- 对外投影：把领域对象转成工作台/接口可消费的纯数据结构 ----

def allocation_view(allocation, names):
    return {'line_id': allocation.line_id, 'sku': allocation.sku,
            'name': names.get(allocation.sku, allocation.sku),
            'units': allocation.units, 'rank': allocation.rank}


def outcome_view(outcome, names):
    return {
        'line_id': outcome.line_id,
        'status': outcome.status,
        'allocations': [allocation_view(item, names) for item in outcome.allocations],
        'rejected': [{'sku': sku, 'reason': reason,
                      'reason_label': REJECTION_LABELS.get(reason, reason)}
                     for sku, reason in outcome.rejected],
        'units': outcome.units,
    }


def plan_view(plan, names):
    return {
        'plan_id': plan.plan_id,
        'basket_id': plan.basket_id,
        'branch': plan.branch,
        'decided_at': plan.decided_at.isoformat(),
        'status': plan.status,
        'supersedes': plan.supersedes,
        'fulfilled_count': plan.fulfilled_count,
        'rank_cost': plan.rank_cost,
        'note': plan.note,
        'stock_basis': plan.stock_basis,
        'outcomes': [outcome_view(item, names) for item in plan.outcomes],
    }


def ledger_view(identifier):
    basket, products, ledger = run_basket(identifier)
    names = {item.sku: item.name for item in products}
    return {
        'basket': {'id': basket['id'], 'label': basket['label'],
                   'branch': basket['branch']},
        'decisions': [
            {'trigger': record.trigger, 'plan': plan_view(record.plan, names)}
            for record in ledger.history()
        ],
    }
