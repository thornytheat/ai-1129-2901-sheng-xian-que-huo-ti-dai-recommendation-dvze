import pytest
from freshbasket.sku_intent.contracts import Pack
from freshbasket.sku_intent.segments import normalized, split_query, understand
from freshbasket.sku_intent.service import run


def test_normalized_offsets():  # TRAP-45
    source = '🥛 ＯＡＴ cafe\u0301 ２５０Ｇ×２'
    words, pack, spans = split_query(source, {'oat':'燕麦'}, 200)
    assert words == ('燕麦','café') and pack.weight_g == 500
    assert [source[x.start:x.end] for x in spans] == ['ＯＡＴ','cafe\u0301','２５０Ｇ×２']


def test_casefold_expansion():
    value, offsets = normalized('éß')
    assert value == 'éss' and offsets == [(0,1),(1,2),(1,2)]


def test_default_weight():
    assert split_query('早餐 奶',{}, 320)[1].unit_g == 320


def test_weight_with_quantity():
    pack = split_query('燕麦 0.25kgx3',{}, 250)[1]
    assert pack == Pack(750,3) and pack.unit_g == 250


def test_empty_product():
    case={'query':{'order_line':'🥛 ２５０g','default_g':250,'missing_sku':'OLD'},'basket_aliases':{}}
    assert run(case,{})['error'] == 'MISSING_PRODUCT_WORDS'


def test_excess_quantity():
    with pytest.raises(ValueError, match='ORDER_PACK_RANGE'):
        split_query('米 2kgx101', {}, 2)


def test_restrictions_carry_forward():
    query={'order_line':'奶','default_g':250,'missing_sku':'A','excluded_allergens':['奶','奶'],'allow_brand_change':False}
    intent,_=understand(query,{})
    assert intent.excluded == {'奶'} and not intent.allow_brand_change
