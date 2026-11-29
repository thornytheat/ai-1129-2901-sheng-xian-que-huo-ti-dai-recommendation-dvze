from datetime import datetime
from freshbasket.coldchain_gate.contracts import BasketLimits
from freshbasket.coldchain_gate.restrictions import evaluate, judge


ETA=datetime.fromisoformat('2026-11-29T12:00:00+08:00')
POLICY=BasketLimits.read({'cost_cap':'12.00','delivery_chains':['cold'],'min_hours':6},
                         {'grams':500,'excluded':['milk'],'allow_brand_change':False})


def item(**patch):
    return dict(sku='X',brand='A',allergens=[],grams=250,price='5.80',chain='cold') | patch


def stock(**patch):
    return dict(sellable=5,expires='2026-11-29T19:00:00+08:00') | patch


def test_exact_expiry_boundary():  # TRAP-23
    verdict=judge(item(),stock(expires='2026-11-29T18:00:00+08:00'),'A',POLICY,ETA)
    assert verdict.reasons == ('EXPIRY_MARGIN',)


def test_multireason_priority():  # TRAP-19
    verdict=judge(item(allergens=['milk'],brand='B',chain='frozen',price=10),None,'A',POLICY,ETA)
    assert verdict.reasons == ('ALLERGEN_MISMATCH','DIFFERENT_BRAND','ROUTE_TEMP_UNAVAILABLE','NO_STOCK_SNAPSHOT','TOTAL_PRICE_LIMIT')


def test_actual_multipack_total():
    assert judge(item(),stock(),'A',POLICY,ETA).as_record()=={'id':'X','reasons':[],'units':2,'cost_cents':1160,'extra_g':0}


def test_unverified_ingredients():
    assert judge(item(allergens=None),stock(),'A',POLICY,ETA).reasons==('INGREDIENT_UNVERIFIED',)


def test_budget_boundary_and_overfill():
    assert not judge(item(price=6),stock(),'A',POLICY,ETA).reasons
    assert 'PACK_OVERFILL' in judge(item(grams=330),stock(),'A',POLICY,ETA).reasons


def test_stock_checked_per_candidate():
    assert 'INSUFFICIENT_UNITS' in judge(item(),stock(sellable=1),'A',POLICY,ETA).reasons


def test_invalid_intent_halts():
    assert evaluate([],[],{}, {},None)==[]
