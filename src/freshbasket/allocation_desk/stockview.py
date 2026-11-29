"""决策时点可见的同仓库存视图。

直接复用 M2 shelf_snapshot 的两条时间可见性与版本隔离规则：
生效时间和记录时间均须不晚于决策点；同一生效时间与版本存在分歧的
SKU 整 SKU 隔离（不可用于分配）。这样“晚到的盘点补录”天然不会
进入历史时点的视图，原决策方案保持原样。
"""
from collections import defaultdict

from .contracts import StockEvent, timestamp


def stock_view(records, branch, cutoff_iso):
    """返回 (snapshot, issues)。

    snapshot[sku] = {'sellable', 'expires', 'version', 'effective'}
    issues 为 (sku, reason) 的稳定序列，隔离 SKU 不进入 snapshot。
    """

    cutoff = timestamp(cutoff_iso)
    history = defaultdict(list)
    issues = []
    for row in records:
        if row.get('branch') != branch:
            continue
        try:
            event = StockEvent.read(row)
        except (ValueError, KeyError, TypeError) as error:
            issues.append((row.get('sku', '?'), f'INVALID_EVENT {error}'))
            continue
        if event.effective > cutoff or event.recorded > cutoff:
            continue
        history[event.sku].append(event)

    snapshot = {}
    for sku, group in sorted(history.items()):
        latest_key = max((item.effective, item.version) for item in group)
        latest = [item for item in group if (item.effective, item.version) == latest_key]
        facts = {(item.on_shelf, item.pending, item.hold, item.expires) for item in latest}
        if len(facts) != 1:
            issues.append((sku, 'CONFLICTING_STOCK_VERSION'))
            continue
        item = min(latest, key=lambda entry: entry.recorded)
        snapshot[sku] = {
            'sellable': item.sellable,
            'expires': item.expires.isoformat(),
            'version': item.version,
            'effective': item.effective.isoformat(),
        }
        if item.pending + item.hold > item.on_shelf:
            issues.append((sku, 'RESERVATIONS_EXCEED_COUNT'))
    return snapshot, sorted(issues)


def plan_stock_versions(plan):
    """方案所依据的库存版本指纹，用于事后超量核对。"""

    return tuple(sorted((sku, item['version']) for sku, item in plan.stock_basis.items()))


def is_over_allocated(plan, current_stock):
    """上游库存更新后，原方案的分货是否超过当前同仓可售量。"""

    used = defaultdict(int)
    for allocation in plan.allocations():
        used[allocation.sku] += allocation.units
    for sku, units in used.items():
        stock = current_stock.get(sku)
        if stock is None or stock['sellable'] < units:
            return True
    return False
