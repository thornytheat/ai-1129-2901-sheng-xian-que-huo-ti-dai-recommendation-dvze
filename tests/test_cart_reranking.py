from freshbasket.cart_reranking.acceptance import diversify, historical, ips_rate, score_candidates
from freshbasket.cart_reranking.contracts import Impression, Rating
import pytest


CUTOFF='2026-11-29T08:00:00+08:00'


def exp(**patch):
    return {'event_id':'e1','sku':'S','shown_at':'2026-11-27T08:00:00+08:00','propensity':.2,'accepted':True} | patch


def test_ips_counterexample():  # TRAP-50
    events=[Impression.read(exp()), Impression.read(exp(propensity=1,accepted=False))]
    assert ips_rate(events)==pytest.approx(7/12)
    assert ips_rate(events)!=pytest.approx(3/8)


def test_exposure_exact_cutoff_is_future():  # TRAP-42
    assert historical([exp(shown_at=CUTOFF)],CUTOFF)=={}


def test_conflicting_id_is_excluded():
    assert historical([exp(),exp(accepted=False)],CUTOFF)=={}


def test_identical_events_seen_once():
    assert len(historical([exp(),exp()],CUTOFF)['S'])==1


def test_no_history_prior():
    assert ips_rate([])==pytest.approx(1/3)


def test_soft_brand_penalty_and_hard_cap():
    ratings=[Rating(key,score,.5,10,brand,300,1) for key,score,brand in
             [('A',.9,'X'),('B',.86,'X'),('C',.82,'Y'),('D',.7,'X')]]
    chosen, omitted=diversify(ratings,4,2)
    assert [row.sku for row in chosen]==['A','C','B']
    assert omitted==[('D','BRAND_EXPOSURE_LIMIT')]


def test_no_sibling_pool_statistics():  # TRAP-53
    first={'id':'S','cost_cents':500,'units':2}
    second={'id':'T','cost_cents':1000,'units':2}
    hits=[{'id':'S','score':.1},{'id':'T','score':.9}]
    catalog=[{'sku':'S','brand':'A'},{'sku':'T','brand':'B'}]
    assert score_candidates([first],hits,catalog,{},1100)[0]==score_candidates([second,first],hits,catalog,{},1100)[1]
