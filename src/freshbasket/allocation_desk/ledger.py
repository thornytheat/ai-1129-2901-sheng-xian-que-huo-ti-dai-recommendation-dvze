"""缺货回放账本：按时点事件重放整篮方案的生成与更替。

账本只追加、不改写历史决策：

* 盘点补录即使在现实中晚到，也按它自身的 recorded/effective 时间归位。
  晚于历史决策点的补录对该时点不可见，原方案原样保留；
* 上游库存更新到达新时点后，若原方案在新视图下超量（分出去的件数
  超过同仓可售量），才在新时点重算整篮方案，旧方案标记为
  SUPERSEDED，新方案记录 supersedes 链路；未超量则不动原方案。
"""
from dataclasses import dataclass, field

from .contracts import PENDING_CONFIRMATION, SUPERSEDED, DecisionRecord
from .stockview import is_over_allocated, stock_view

# 触发原因。
TRIGGER_FIRST = 'FIRST_DECISION'
TRIGGER_OVER_ALLOCATION = 'UPSTREAM_STOCK_OVER_ALLOCATION'
TRIGGER_MANUAL_RECHECK = 'MANUAL_RECHECK'


@dataclass
class Ledger:
    basket_id: str
    branch: str
    records: list = field(default_factory=list)
    decisions: list = field(default_factory=list)

    def latest(self):
        return self.decisions[-1] if self.decisions else None

    def history(self):
        return tuple(self.decisions)


def _plan_identity(basket_id, decided_at, sequence):
    return f'{basket_id}@{decided_at.isoformat()}#{sequence:02d}'


def replay(basket_id, branch, lines, inventory_records, timeline, planner):
    """按 timeline 上的决策/事件时点依次重放。

    timeline: [{'at': iso8601, 'kind': 'decision'|'stock_update'|'manual'}]
      库存事件本身携带 effective/recorded，时点只决定“何时查看账本”。
    planner(cutoff_iso, snapshot) -> BasketPlan：由服务层注入，负责
      候选资格与整篮优化，账本只负责时点可见性与方案更替纪律。
    """

    ledger = Ledger(basket_id=basket_id, branch=branch, records=list(inventory_records))
    sequence = 0
    for point in sorted(timeline, key=lambda item: item['at']):
        cutoff = point['at']
        snapshot, issues = stock_view(inventory_records, branch, cutoff)
        current = ledger.latest()
        kind = point['kind']
        if current is None:
            if kind not in ('decision', 'manual'):
                continue
            sequence += 1
            plan = planner(cutoff, snapshot)
            plan = _with_identity(plan, basket_id, sequence, trigger=TRIGGER_FIRST)
            ledger.decisions.append(DecisionRecord(plan=plan, trigger=TRIGGER_FIRST))
            continue

        active_plan = current.plan
        if kind == 'stock_update':
            # 上游库存更新：只有让原方案超量才触发整篮重算。
            if not is_over_allocated(active_plan, snapshot):
                continue
            sequence += 1
            fresh = planner(cutoff, snapshot)
            fresh = _with_identity(fresh, basket_id, sequence,
                                   trigger=TRIGGER_OVER_ALLOCATION,
                                   supersedes=active_plan.plan_id,
                                   note='上游库存更新致原方案超量，整篮重算')
            ledger.decisions[-1] = DecisionRecord(
                plan=_replace_status(active_plan, SUPERSEDED),
                trigger=current.trigger)
            ledger.decisions.append(DecisionRecord(plan=fresh,
                                                    trigger=TRIGGER_OVER_ALLOCATION))
        elif kind == 'manual':
            sequence += 1
            fresh = planner(cutoff, snapshot)
            fresh = _with_identity(fresh, basket_id, sequence,
                                   trigger=TRIGGER_MANUAL,
                                   supersedes=active_plan.plan_id,
                                   note='人工要求按新时点重算')
            ledger.decisions[-1] = DecisionRecord(
                plan=_replace_status(active_plan, SUPERSEDED),
                trigger=current.trigger)
            ledger.decisions.append(DecisionRecord(plan=fresh,
                                                    trigger=TRIGGER_MANUAL))
        else:
            # kind == 'decision'：在新时点复核。晚到的盘点补录若不改变
            # 方案，则原决策原样保留；若让原方案超量，则整篮重算并留痕。
            if not is_over_allocated(active_plan, snapshot):
                continue
            sequence += 1
            fresh = planner(cutoff, snapshot)
            fresh = _with_identity(fresh, basket_id, sequence,
                                   trigger=TRIGGER_OVER_ALLOCATION,
                                   supersedes=active_plan.plan_id,
                                   note='新时点复核发现原方案超量，整篮重算')
            ledger.decisions[-1] = DecisionRecord(
                plan=_replace_status(active_plan, SUPERSEDED),
                trigger=current.trigger)
            ledger.decisions.append(DecisionRecord(plan=fresh,
                                                    trigger=TRIGGER_OVER_ALLOCATION))
    return ledger


def _with_identity(plan, basket_id, sequence, trigger, supersedes='', note=''):
    from dataclasses import replace
    merged_note = '；'.join(text for text in (plan.note, note) if text)
    return replace(plan, plan_id=_plan_identity(basket_id, plan.decided_at, sequence),
                   status=PENDING_CONFIRMATION, supersedes=supersedes, note=merged_note)


def _replace_status(plan, status):
    from dataclasses import replace
    return replace(plan, status=status)
