"""整篮共享库存的守恒分配器。

目标是词典序的两个量：

1. 能补齐（完整满足）的缺货行数最多；
2. 行数相同的方案里，候选顺位代价最小——每件被分走的候选都按它在
   该行的推荐名次计费（首选 rank=1），保住各行首选与推荐顺位。

业务约束：

* 一条缺货行的件数需求只能由“一个”候选 SKU 整单承接（替代件数按
  向上取整一次性给出，不跨 SKU 拆单）；
* 同一 SKU 被多行看中时，分出去的总件数受同仓可售量硬约束。

精确模式对“每行选哪个候选（或放弃）”做带回剪的深度优先枚举，
带支配记忆化，结果与遍历顺序无关且完全确定；缺货行超过
``EXACT_LINE_LIMIT`` 时回退到确定性贪心，并在方案注记里标明。
"""
from collections import defaultdict

from .contracts import (
    LINE_DEMAND_UNMEETABLE,
    NO_SHARE_LEFT,
    Allocation,
    BasketPlan,
    LineOutcome,
    FULFILLED,
    UNFULFILLED,
)

# 精确枚举的最大缺货行数；超出后退化为确定性贪心。
# 8 行、每行约 6 个候选时精确枚举在数百毫秒内，更大规模按 O(行×候选)
# 的确定性贪心处理，避免指数枚举拖垮工作台响应。
EXACT_LINE_LIMIT = 8


def _exact_solve(line_ids, options_by_line, stock):
    """带回剪与支配记忆化的精确枚举，返回 (补齐行集合, 顺位代价, 分配, 名次)。"""

    order = tuple(sorted(line_ids))
    sku_order = tuple(sorted(stock))
    initial_remaining = tuple(stock[sku]['sellable'] for sku in sku_order)
    sku_position = {sku: index for index, sku in enumerate(sku_order)}

    # 每行候选按（顺位, SKU）排序，保证枚举与平局取舍确定。
    # 库存快照中不存在的 SKU 视为同仓无可售，不进入分配（资格层通常
    # 已用 NO_STOCK_SNAPSHOT 拦截，这里再做一次防御性过滤）。
    choices = {
        line_id: tuple(sorted(
            (option for option in options_by_line.get(line_id, ())
             if option.sku in sku_position),
            key=lambda option: (option.rank, option.sku)))
        for line_id in order
    }

    best = {'fulfilled': -1, 'cost': None, 'assignment': None}
    # 先用确定性贪心求一个可行下界，让上界剪枝尽早生效。
    greedy_fulfilled, greedy_cost, _alloc, _ranks = _greedy_solve(
        list(order), {line_id: list(options_by_line.get(line_id, ())) for line_id in order},
        stock)
    if greedy_fulfilled:
        best['fulfilled'] = len(greedy_fulfilled)
        best['cost'] = greedy_cost
    # 状态 (行下标, 剩余库存元组) -> 进入该状态时见过的最优 (补齐数, -代价)。
    # 仅在被严格支配时剪枝；同值路径继续探索，以保证分配平局可确定性比较。
    memo = {}

    def dfs(index, remaining, fulfilled, cost, assignment):
        # 上界剪枝：剩余行全部补齐也追不上当前最优补齐数。
        if fulfilled + (len(order) - index) < best['fulfilled']:
            return
        if index == len(order):
            if best['assignment'] is None:
                accept = True
            else:
                current_key = (fulfilled, -cost)
                best_key = (best['fulfilled'], -best['cost'])
                accept = current_key > best_key or (
                    current_key == best_key
                    and tuple(sorted(assignment)) < tuple(sorted(best['assignment'])))
            if accept:
                best['fulfilled'] = fulfilled
                best['cost'] = cost
                best['assignment'] = tuple(assignment)
            return
        state = (index, remaining)
        marker = (fulfilled, -cost)
        if memo.get(state) is not None and marker < memo[state]:
            return
        if memo.get(state) is None or marker > memo[state]:
            memo[state] = marker

        line_id = order[index]
        # 先尝试该行的各个候选（按推荐顺位），再尝试放弃该行。
        for option in choices[line_id]:
            position = sku_position[option.sku]
            if remaining[position] < option.units:
                continue
            updated = list(remaining)
            updated[position] -= option.units
            dfs(index + 1, tuple(updated), fulfilled + 1,
                cost + option.units * option.rank,
                assignment + ((line_id, option.sku, option.units, option.rank),))
        dfs(index + 1, remaining, fulfilled, cost, assignment)

    dfs(0, initial_remaining, 0, 0, ())

    if best['assignment'] is None:
        return frozenset(), 0, {}, {}
    allocations = {}
    ranks = {}
    fulfilled_lines = set()
    for line_id, sku, units, rank in best['assignment']:
        allocations[(line_id, sku)] = units
        ranks[(line_id, sku)] = rank
        fulfilled_lines.add(line_id)
    return frozenset(fulfilled_lines), best['cost'], allocations, ranks


def _greedy_solve(line_ids, options_by_line, stock):
    """确定性贪心回退：候选最少的行优先锁定，再按顺位取货。"""

    remaining = {sku: item['sellable'] for sku, item in stock.items()}
    fulfilled = set()
    allocations = {}
    ranks = {}
    order = sorted(line_ids, key=lambda line: (len(options_by_line.get(line, ())), line))
    for line_id in order:
        chosen = sorted(options_by_line.get(line_id, ()),
                        key=lambda option: (option.rank, option.sku))
        for option in chosen:  # 单候选整单承接，不拆单
            if remaining.get(option.sku, 0) >= option.units:
                remaining[option.sku] -= option.units
                allocations[(line_id, option.sku)] = option.units
                ranks[(line_id, option.sku)] = option.rank
                fulfilled.add(line_id)
                break
    cost = sum(units * ranks[key] for key, units in allocations.items())
    return frozenset(fulfilled), cost, allocations, ranks


def solve_basket(basket_id, branch, decided_at, lines, options, stock,
                 rejections=None, exact_limit=EXACT_LINE_LIMIT, note=''):
    """计算整篮替代方案并组装为可确认的 BasketPlan。"""

    line_ids = [line.line_id for line in lines]
    options_by_line = defaultdict(list)
    for option in options:
        options_by_line[option.line_id].append(option)

    if len(line_ids) <= exact_limit:
        fulfilled, cost, allocations, ranks = _exact_solve(
            line_ids, options_by_line, stock)
        mode_note = note
    else:
        fulfilled, cost, allocations, ranks = _greedy_solve(
            line_ids, options_by_line, stock)
        mode_note = ((note + '；') if note else '') + \
            f'缺货行超过 {exact_limit} 行，采用确定性贪心分配'

    outcomes = []
    for line in sorted(lines, key=lambda item: item.line_id):
        line_id = line.line_id
        line_allocs = tuple(
            Allocation(line_id=line_id, sku=sku, units=units, rank=ranks[(line_id, sku)])
            for (owner, sku), units in sorted(allocations.items()) if owner == line_id
        )
        line_rejections = list(rejections.get(line_id, ())) if rejections else []
        if line_id in fulfilled:
            status = FULFILLED
        else:
            status = UNFULFILLED
            hard_rejected = {sku for sku, _reason in line_rejections}
            soft_options = sorted(option.sku for option in options_by_line.get(line_id, ())
                                  if option.sku not in hard_rejected)
            for sku in soft_options:
                line_rejections.append((sku, NO_SHARE_LEFT))
            if not soft_options:
                line_rejections.append(('', LINE_DEMAND_UNMEETABLE))
        outcomes.append(LineOutcome(line_id=line_id, status=status,
                                    allocations=line_allocs,
                                    rejected=tuple(line_rejections)))
    return BasketPlan(
        basket_id=basket_id, branch=branch, decided_at=decided_at,
        stock_basis={sku: {'sellable': item['sellable'], 'expires': item['expires'],
                           'version': item.get('version')}
                     for sku, item in sorted(stock.items())},
        outcomes=tuple(outcomes), fulfilled_count=len(fulfilled),
        rank_cost=cost, note=mode_note,
    )
