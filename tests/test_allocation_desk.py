"""整篮分配工作台（M7）测试。

同时兼容 pytest 与标准库 unittest 运行（无 pytest 专属夹具），
覆盖：共享库存守恒、逐行临期窗口、晚到补录、上游超量重算、
补齐行数与候选顺位的词典序取舍。
"""
from datetime import datetime
from decimal import Decimal
from itertools import product
import unittest

from freshbasket.allocation_desk.allocator import solve_basket, _exact_solve, _greedy_solve
from freshbasket.allocation_desk.contracts import (
    Allocation,
    BasketLine,
    CandidateOption,
    Product,
    FULFILLED,
    PENDING_CONFIRMATION,
    SUPERSEDED,
    UNFULFILLED,
)
from freshbasket.allocation_desk.eligibility import build_options, gate_reasons, units_for
from freshbasket.allocation_desk.ledger import replay
from freshbasket.allocation_desk.service import ledger_view, run_basket
from freshbasket.allocation_desk.stockview import is_over_allocated, stock_view

DECISION = '2026-11-29T08:30:00+08:00'
ARRIVAL = '2026-11-29T10:00:00+08:00'


def product_record(sku, grams=250, price=8, chain='cold', brand='北麦', allergens=None):
    return Product(sku=sku, name=sku, brand=brand, chain=chain,
                   grams=Decimal(str(grams)), price=Decimal(str(price)), allergens=allergens)


def stock(sellable, expires='2026-11-30T16:00:00+08:00', version=1):
    return {'sellable': sellable, 'expires': expires, 'version': version,
            'effective': '2026-11-29T08:00:00+08:00'}


def line(line_id='L1', need_g=250, arrival=ARRIVAL, min_hours=6, chains=('cold', 'ambient'),
         allergens=(), brand_change=True, cap=30):
    return BasketLine(
        line_id=line_id, missing_sku='MISS', need_g=Decimal(str(need_g)),
        arrival_at=datetime.fromisoformat(arrival), min_shelf_hours=min_hours,
        allowed_chains=frozenset(chains), excluded_allergens=frozenset(allergens),
        allow_brand_change=brand_change, cost_cap=Decimal(str(cap)))


def option(line_id, sku, rank, units=1):
    return CandidateOption(line_id=line_id, sku=sku, rank=rank, units=units,
                           cost_cents=units * 800)


class EligibilityTests(unittest.TestCase):

    def test_units_round_up_to_cover_weight(self):
        assert units_for(line(need_g=500), product_record('X', grams=250)) == 2
        assert units_for(line(need_g=501), product_record('X', grams=250)) == 3

    def test_expiry_window_is_line_specific_and_excludes_boundary(self):
        # 恰等于阈值：进入临期窗口（TRAP-23 末端排除）。
        boundary = stock(5, expires='2026-11-29T16:00:00+08:00')
        reasons = gate_reasons(line(arrival='2026-11-29T10:00:00+08:00', min_hours=6),
                               product_record('E'), '北麦', boundary)
        assert 'EXPIRY_MARGIN' in reasons
        # 同一 SKU 对更早送达的另一行仍在窗口外，可替给那一行。
        early = line(line_id='L0', arrival='2026-11-29T09:00:00+08:00', min_hours=6)
        assert 'EXPIRY_MARGIN' not in gate_reasons(early, product_record('E'), '北麦', boundary)

    def test_options_keep_ranking_and_reject_first_hard_gate(self):
        products = (product_record('MISS', brand='北麦'), product_record('A'),
                    product_record('B', chain='frozen'))
        lines = (line(),)
        rejected = {}
        options = build_options(lines, products, {'A': stock(2), 'B': stock(2)},
                                {'L1': ['A', 'B']}, rejected)
        assert {option.sku for option in options} == {'A'}
        assert options[0].rank == 1
        assert rejected['L1'] == [('B', 'ROUTE_TEMP_UNAVAILABLE')]

    def test_zero_stock_candidate_still_visible_to_allocator(self):
        # 单候选件数不足不在资格阶段硬判：库存由整篮分配器守恒处理，
        # 零库存候选仍作为选项进入求解，最终分不到时记 NO_SHARE_LEFT。
        products = (product_record('MISS'), product_record('A'))
        rejected = {}
        options = build_options((line(),), products, {'A': stock(0)},
                                {'L1': ['A']}, rejected)
        assert rejected['L1'] == [] and len(options) == 1
        plan = solve_basket('B', '浦东三仓', datetime.fromisoformat(DECISION),
                            [line()], options, {'A': stock(0)})
        outcome = plan.outcomes[0]
        assert outcome.status == UNFULFILLED
        assert ('A', 'NO_SHARE_LEFT') in outcome.rejected


class AllocatorInvariantTests(unittest.TestCase):

    def test_shared_sku_total_never_exceeds_branch_sellable(self):
        lines = [line('L1'), line('L2'), line('L3')]
        options = [option('L1', 'X', 1), option('L1', 'Y', 2),
                   option('L2', 'X', 1), option('L2', 'Y', 2),
                   option('L3', 'X', 1), option('L3', 'Y', 2)]
        snapshot = {'X': stock(2), 'Y': stock(2)}
        plan = solve_basket('B', '浦东三仓', datetime.fromisoformat(DECISION),
                            lines, options, snapshot)
        used = {}
        for allocation in plan.allocations():
            used[allocation.sku] = used.get(allocation.sku, 0) + allocation.units
        assert all(used[sku] <= snapshot[sku]['sellable'] for sku in used)
        # 4 件总容量、每行 1 件，最多补齐 4 行中的 ... 这里 3 行可全部补齐。
        assert plan.fulfilled_count == 3

    def test_each_fulfilled_line_uses_single_sku_no_split(self):
        lines = [line('L1', need_g=500), line('L2', need_g=500)]
        options = [CandidateOption('L1', 'X', 1, 2, 1600),
                   CandidateOption('L1', 'Z', 2, 1, 1600),
                   CandidateOption('L2', 'X', 1, 2, 1600)]
        snapshot = {'X': stock(3), 'Z': stock(2)}
        plan = solve_basket('B', '浦东三仓', datetime.fromisoformat(DECISION),
                            lines, options, snapshot)
        for outcome in plan.outcomes:
            if outcome.status == FULFILLED:
                assert len(outcome.allocations) == 1

    def test_fulfilled_count_outranks_preference(self):
        # L1 首选 X 次选 Y；L2 只有 X。X 仅一件，Y 一件。
        # 保首选只能补 1 行；让 L1 退 Y 可补齐 2 行，必须选后者。
        lines = [line('L1'), line('L2')]
        options = [option('L1', 'X', 1), option('L1', 'Y', 2), option('L2', 'X', 1)]
        plan = solve_basket('B', '浦东三仓', datetime.fromisoformat(DECISION),
                            lines, options, {'X': stock(1), 'Y': stock(1)})
        chosen = {outcome.line_id: outcome.allocations[0].sku
                  for outcome in plan.outcomes if outcome.status == FULFILLED}
        assert plan.fulfilled_count == 2
        assert chosen == {'L1': 'Y', 'L2': 'X'}

    def test_rank_cost_breaks_tie_when_line_count_equal(self):
        # 两种方案都补齐 1 行：把唯一一件给顺位代价更低的行。
        lines = [line('L1'), line('L2')]
        options = [option('L1', 'X', 2), option('L2', 'X', 1)]
        plan = solve_basket('B', '浦东三仓', datetime.fromisoformat(DECISION),
                            lines, options, {'X': stock(1)})
        assert plan.fulfilled_count == 1
        assert plan.outcomes[1].status == FULFILLED  # L2 首选拿到
        assert plan.rank_cost == 1

    def test_unique_option_line_is_protected_in_contention(self):
        # 两行争最后一件，L2 只有这一种替代；补齐数相同时 L2 拿到，
        # L1 记录 NO_SHARE_LEFT 而非硬闸失败。
        lines = [line('L1'), line('L2')]
        options = [option('L1', 'X', 1), option('L1', 'Y', 2), option('L2', 'X', 1)]
        plan = solve_basket('B', '浦东三仓', datetime.fromisoformat(DECISION),
                            lines, options, {'X': stock(1), 'Y': stock(1)})
        outcomes = {item.line_id: item for item in plan.outcomes}
        assert outcomes['L2'].status == FULFILLED
        assert outcomes['L1'].status == FULFILLED  # L1 还有 Y，两行都补齐
        # 真正只有一件共享、无后备时，落空行须能解释让货原因。
        tight = solve_basket('B', '浦东三仓', datetime.fromisoformat(DECISION),
                             lines, [option('L1', 'X', 1), option('L2', 'X', 1)],
                             {'X': stock(1)})
        empty = next(item for item in tight.outcomes if item.status == UNFULFILLED)
        assert ('X', 'NO_SHARE_LEFT') in empty.rejected

    def test_exact_solver_matches_brute_force(self):
        lines = [line('L1'), line('L2'), line('L3')]
        skus = ['X', 'Y']
        options = [option(owner, sku, rank)
                   for owner in ('L1', 'L2', 'L3') for rank, sku in enumerate(skus, 1)]
        snapshot = {'X': stock(1), 'Y': stock(1)}
        by_line = {}
        for opt in options:
            by_line.setdefault(opt.line_id, []).append(opt)
        fulfilled, cost, allocations, _ = _exact_solve(
            [item.line_id for item in lines], by_line, snapshot)

        # 暴力枚举所有“每行选一个 SKU 或放弃”的组合，独立求最优。
        best = None
        for picks in product([None] + skus, repeat=3):
            used = {}
            okay = True
            score = 0
            count = 0
            for owner, pick in zip(('L1', 'L2', 'L3'), picks):
                if pick is None:
                    continue
                opt = next(o for o in by_line[owner] if o.sku == pick)
                used[pick] = used.get(pick, 0) + opt.units
                if used[pick] > snapshot[pick]['sellable']:
                    okay = False
                    break
                score += opt.units * opt.rank
                count += 1
            if okay:
                key = (count, -score)
                if best is None or key > best[0]:
                    best = (key, picks)
        assert len(fulfilled) == best[0][0]
        assert cost == -best[0][1]

    def test_greedy_and_exact_agree_on_small_cases(self):
        lines = [line('L1'), line('L2')]
        options = [option('L1', 'X', 1), option('L1', 'Y', 2),
                   option('L2', 'X', 1), option('L2', 'Y', 2)]
        snapshot = {'X': stock(1), 'Y': stock(1)}
        by_line = {}
        for opt in options:
            by_line.setdefault(opt.line_id, []).append(opt)
        exact = _exact_solve(['L1', 'L2'], by_line, snapshot)
        greedy = _greedy_solve(['L1', 'L2'], by_line, snapshot)
        assert exact[0] == greedy[0] and exact[1] == greedy[1]

    def test_candidate_missing_from_stock_snapshot_does_not_crash(self):
        lines = [line('L1')]
        # 选项引用了快照中不存在的 SKU，应被防御性跳过而非抛 KeyError。
        options = [option('L1', 'GHOST', 1), option('L1', 'X', 2)]
        plan = solve_basket('B', '浦东三仓', datetime.fromisoformat(DECISION),
                            lines, options, {'X': stock(1)})
        assert plan.outcomes[0].status == FULFILLED
        assert plan.outcomes[0].allocations[0].sku == 'X'

    def test_greedy_fallback_engages_beyond_exact_limit(self):
        many_lines = [line(f'L{i}') for i in range(9)]
        options = [option(item.line_id, 'X', 1) for item in many_lines]
        plan = solve_basket('B', '浦东三仓', datetime.fromisoformat(DECISION),
                            many_lines, options, {'X': stock(9)}, exact_limit=8)
        assert plan.fulfilled_count == 9 and '贪心' in plan.note


class StockViewTests(unittest.TestCase):

    def _event(self, sku, recorded, effective='2026-11-29T08:00:00+08:00',
               version=1, on_shelf=5, expires='2026-11-30T16:00:00+08:00'):
        return {'branch': '浦东三仓', 'effective': effective, 'recorded': recorded,
                'version': version, 'on_shelf': on_shelf, 'pending': 0, 'hold': 0,
                'expires': expires, 'sku': sku}

    def test_late_backfill_invisible_at_original_decision(self):
        events = [self._event('X', '2026-11-29T08:05:00+08:00', on_shelf=1),
                  self._event('X', '2026-11-29T09:10:00+08:00', version=2, on_shelf=50)]
        view, issues = stock_view(events, '浦东三仓', DECISION)
        assert view['X']['sellable'] == 1 and view['X']['version'] == 1
        later, _ = stock_view(events, '浦东三仓', '2026-11-29T09:30:00+08:00')
        assert later['X']['sellable'] == 50

    def test_conflicting_revision_isolates_sku(self):
        events = [self._event('X', DECISION, version=1, on_shelf=5),
                  self._event('X', DECISION, version=1, on_shelf=6)]
        view, issues = stock_view(events, '浦东三仓', '2026-11-29T09:00:00+08:00')
        assert 'X' not in view
        assert issues == [('X', 'CONFLICTING_STOCK_VERSION')]

    def test_over_allocation_detection(self):
        from freshbasket.allocation_desk.contracts import BasketPlan, LineOutcome
        plan = BasketPlan(
            basket_id='B', branch='浦东三仓', decided_at=datetime.fromisoformat(DECISION),
            stock_basis={}, outcomes=(LineOutcome(
                'L1', FULFILLED, (Allocation('L1', 'X', 2, 1),)),),
            fulfilled_count=1, rank_cost=2)
        assert is_over_allocated(plan, {'X': stock(1)})
        assert not is_over_allocated(plan, {'X': stock(2)})


class LedgerTests(unittest.TestCase):

    def _planner_factory(self, lines, options_by_cutoff, stock_by_cutoff):
        def planner(cutoff, snapshot):
            return solve_basket('B', '浦东三仓', datetime.fromisoformat(cutoff),
                                lines, options_by_cutoff[cutoff], snapshot)
        return planner

    def test_late_backfill_keeps_original_plan_unchanged(self):
        lines = [line('L1')]
        events = [
            {'branch': '浦东三仓', 'effective': '2026-11-29T08:00:00+08:00',
             'recorded': '2026-11-29T08:05:00+08:00', 'version': 1, 'on_shelf': 1,
             'pending': 0, 'hold': 0, 'expires': '2026-11-30T16:00:00+08:00', 'sku': 'X'},
            {'branch': '浦东三仓', 'effective': '2026-11-29T08:00:00+08:00',
             'recorded': '2026-11-29T09:10:00+08:00', 'version': 2, 'on_shelf': 50,
             'pending': 0, 'hold': 0, 'expires': '2026-11-30T16:00:00+08:00', 'sku': 'X'},
        ]
        options = [option('L1', 'X', 1)]
        planner = self._planner_factory(
            lines, {DECISION: options, '2026-11-29T09:30:00+08:00': options}, None)
        ledger = replay('B', '浦东三仓', lines, events, [
            {'at': DECISION, 'kind': 'decision'},
            {'at': '2026-11-29T09:30:00+08:00', 'kind': 'decision'}], planner)
        assert len(ledger.history()) == 1
        assert ledger.latest().plan.status == PENDING_CONFIRMATION

    def test_upstream_shrink_over_allocation_triggers_full_recompute(self):
        lines = [line('L1'), line('L2')]
        events = [
            {'branch': '浦东三仓', 'effective': '2026-11-29T08:00:00+08:00',
             'recorded': '2026-11-29T08:05:00+08:00', 'version': 1, 'on_shelf': 2,
             'pending': 0, 'hold': 0, 'expires': '2026-11-30T16:00:00+08:00', 'sku': 'X'},
            {'branch': '浦东三仓', 'effective': '2026-11-29T08:50:00+08:00',
             'recorded': '2026-11-29T08:55:00+08:00', 'version': 2, 'on_shelf': 0,
             'pending': 0, 'hold': 0, 'expires': '2026-11-30T16:00:00+08:00', 'sku': 'X'},
        ]
        options = [option('L1', 'X', 1), option('L2', 'X', 1)]
        planner = self._planner_factory(lines, {DECISION: options,
                                                '2026-11-29T09:00:00+08:00': options}, None)
        ledger = replay('B', '浦东三仓', lines, events, [
            {'at': DECISION, 'kind': 'decision'},
            {'at': '2026-11-29T09:00:00+08:00', 'kind': 'stock_update'}], planner)
        assert len(ledger.history()) == 2
        old, new = ledger.history()
        assert old.plan.status == SUPERSEDED
        assert new.plan.status == PENDING_CONFIRMATION
        assert new.plan.supersedes == old.plan.plan_id
        assert new.plan.fulfilled_count == 0

    def test_non_breaking_stock_update_does_not_replan(self):
        lines = [line('L1')]
        events = [
            {'branch': '浦东三仓', 'effective': '2026-11-29T08:00:00+08:00',
             'recorded': '2026-11-29T08:05:00+08:00', 'version': 1, 'on_shelf': 5,
             'pending': 0, 'hold': 0, 'expires': '2026-11-30T16:00:00+08:00', 'sku': 'X'},
            {'branch': '浦东三仓', 'effective': '2026-11-29T08:50:00+08:00',
             'recorded': '2026-11-29T08:55:00+08:00', 'version': 2, 'on_shelf': 9,
             'pending': 0, 'hold': 0, 'expires': '2026-11-30T16:00:00+08:00', 'sku': 'X'},
        ]
        options = [option('L1', 'X', 1)]
        planner = self._planner_factory(lines, {DECISION: options,
                                                '2026-11-29T09:00:00+08:00': options}, None)
        ledger = replay('B', '浦东三仓', lines, events, [
            {'at': DECISION, 'kind': 'decision'},
            {'at': '2026-11-29T09:00:00+08:00', 'kind': 'stock_update'}], planner)
        assert len(ledger.history()) == 1

    def test_superseded_plan_keeps_original_snapshot_and_identity(self):
        lines = [line('L1'), line('L2')]
        events = [
            {'branch': '浦东三仓', 'effective': '2026-11-29T08:00:00+08:00',
             'recorded': '2026-11-29T08:05:00+08:00', 'version': 1, 'on_shelf': 2,
             'pending': 0, 'hold': 0, 'expires': '2026-11-30T16:00:00+08:00', 'sku': 'X'},
            {'branch': '浦东三仓', 'effective': '2026-11-29T08:50:00+08:00',
             'recorded': '2026-11-29T08:55:00+08:00', 'version': 2, 'on_shelf': 0,
             'pending': 0, 'hold': 0, 'expires': '2026-11-30T16:00:00+08:00', 'sku': 'X'},
        ]
        options = [option('L1', 'X', 1), option('L2', 'X', 1)]
        planner = self._planner_factory(lines, {DECISION: options,
                                                '2026-11-29T09:00:00+08:00': options}, None)
        ledger = replay('B', '浦东三仓', lines, events, [
            {'at': DECISION, 'kind': 'decision'},
            {'at': '2026-11-29T09:00:00+08:00', 'kind': 'stock_update'}], planner)
        old, new = ledger.history()
        # 旧方案保留原决策时点的库存依据，不被新视图改写。
        assert old.plan.stock_basis['X']['sellable'] == 2
        assert new.plan.stock_basis['X']['sellable'] == 0
        assert old.plan.plan_id != new.plan.plan_id
        assert new.plan.supersedes == old.plan.plan_id


class SampleScenarioTests(unittest.TestCase):

    def test_every_sample_scenario_is_conservative_and_deterministic(self):
        from freshbasket.allocation_desk.dataloader import basket_choices
        for entry in basket_choices():
            first = ledger_view(entry['id'])
            second = ledger_view(entry['id'])
            assert first == second  # 固定输入结果稳定
            for record in first['decisions']:
                plan = record['plan']
                used = {}
                for outcome in plan['outcomes']:
                    for allocation in outcome['allocations']:
                        used[allocation['sku']] = used.get(allocation['sku'], 0) + allocation['units']
                for sku, units in used.items():
                    assert units <= plan['stock_basis'][sku]['sellable']
                assert plan['fulfilled_count'] == sum(
                    outcome['status'] == FULFILLED for outcome in plan['outcomes'])

    def test_named_scenarios_encode_the_five_rules(self):
        expiry = ledger_view('expiry_window')['decisions'][0]['plan']
        for outcome in expiry['outcomes']:
            assert all(item['reason'] != 'EXPIRY_MARGIN' or item['sku'] == 'SUB-E'
                       for item in outcome['rejected'])
        assert all(o['status'] == FULFILLED for o in expiry['outcomes'])

        backfill = ledger_view('late_backfill')
        assert len(backfill['decisions']) == 1

        shrink = ledger_view('upstream_shrink')
        assert [d['plan']['status'] for d in shrink['decisions']] == [SUPERSEDED, PENDING_CONFIRMATION]

        unique = ledger_view('last_unit_to_unique_line')['decisions'][0]['plan']
        assert unique['fulfilled_count'] == 2

        contention = ledger_view('single_option_line')['decisions'][0]['plan']
        assert contention['fulfilled_count'] == 1

    def test_run_basket_returns_products_and_ledger(self):
        basket, products, ledger = run_basket('shared_last_unit')
        assert basket['id'] == 'shared_last_unit'
        assert len(products) >= 4
        assert ledger.latest().plan.fulfilled_count == 2


class ApiAndCliTests(unittest.TestCase):

    def test_cli_basket_commands(self):
        from freshbasket.cli import main
        import io
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert main(['baskets']) == 0
            assert main(['basket', 'shared_last_unit']) == 0
        payload = buf.getvalue()
        assert 'shared_last_unit' in payload and 'FULFILLED' in payload

    def test_http_endpoints(self):
        try:
            from fastapi.testclient import TestClient
        except ModuleNotFoundError:  # 本地精简环境无 fastapi，Docker 内执行
            self.skipTest('fastapi 未安装')
        from freshbasket.api import app
        client = TestClient(app)
        listing = client.get('/api/baskets')
        assert listing.status_code == 200 and listing.json()['items']
        replay_response = client.get('/api/basket-replay/shared_last_unit')
        assert replay_response.status_code == 200
        assert replay_response.json()['decisions'][0]['plan']['fulfilled_count'] == 2
        assert client.get('/api/basket-replay/missing').status_code == 404
        assert client.get('/basket').status_code == 200


if __name__ == '__main__':
    unittest.main()
