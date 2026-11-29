from freshbasket.shelf_snapshot.contracts import Event, timestamp
from freshbasket.shelf_snapshot.history import at_time, stock_rows
from freshbasket.shelf_snapshot.service import run
import pytest


NOW = '2026-11-29T08:30:00+08:00'


def event(**changes):
    return {'sku':'OAT','branch':'B','effective':'2026-11-29T08:00:00+08:00','recorded':NOW,
            'version':5,'on_shelf':9,'pending':2,'hold':1,'expires':'2026-12-01T07:00:00+08:00'} | changes


def test_late_backfill_excluded():  # TRAP-42
    late = event(version=6,on_shelf=500,recorded='2026-11-29T08:31:00+08:00')
    assert at_time([late,event()], 'B', NOW) == at_time([event()], 'B', NOW)


def test_same_revision_disagreement():  # TRAP-25
    a,b = event(),event(hold=3)
    assert at_time([a,b],'B',NOW) == at_time([b,a],'B',NOW) == ({},[('OAT','CONFLICTING_STOCK_VERSION')])


def test_sellable_saturation():
    snapshot,issues=at_time([event(pending=10)],'B',NOW)
    assert snapshot['OAT']['sellable'] == 0 and stock_rows(snapshot,issues)[1]['value']=='隔离'


def test_other_branch_and_tz():
    assert at_time([event(branch='C')],'B',NOW) == ({},[])
    with pytest.raises(ValueError, match='TIMEZONE_REQUIRED'):
        timestamp('2026-11-29T08:30:00')


def test_bad_counts_are_local():
    stock,issues=at_time([event(pending=-1),event(sku='SOY')],'B',NOW)
    assert stock['SOY']['sellable'] == 6 and issues[0][0]=='OAT'


def test_replay_is_idempotent():
    case={'query':{'branch':'B','decision_at':NOW},'inventory_events':[event(),event()]}
    assert run(case,{})['metrics'] == {'库存条目':1,'有货品种':1,'需复核':0,'低库存':0}


def test_zone_equivalence():
    original = Event.read(event())
    assert original.recorded == timestamp('2026-11-29T00:30:00+00:00')
