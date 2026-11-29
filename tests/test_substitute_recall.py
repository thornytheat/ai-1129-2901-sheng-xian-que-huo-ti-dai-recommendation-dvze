from math import log1p

import pytest
from freshbasket.substitute_recall.channels import bm25, fuse, recall, use_similarity
from freshbasket.substitute_recall.contracts import Product
from freshbasket.substitute_recall.service import run


def raw(key, words, use, **overrides):
    return dict(sku=key,name=key,search_tokens=words,use_cases=use,chain='cold',brand='日升',grams=250) | overrides


def test_bm25_reference():
    product = Product.read(raw('A',['oat'],['breakfast']))
    assert bm25([product],['oat'])['A'] == pytest.approx(log1p(.5 / 1.5))


def test_heterogeneous_scores():  # TRAP-50
    lexical={'A':32,'B':31}; uses={'B':1,'C':.2}
    assert fuse(lexical,uses)==fuse({key:value*1000 for key,value in lexical.items()},uses)
    assert fuse(lexical,uses)[0].sku=='B'


def test_use_exists_without_lexical():
    a=Product.read(raw('A',['oat'],['早餐'],grams=500))
    b=Product.read(raw('B',['豆乳'],['早餐'],grams=250))
    assert use_similarity([b],a)=={'B':.8}


def test_conflicting_catalog_skus_rejected():
    with pytest.raises(ValueError, match='CONFLICTING_PRODUCT_SEARCH_RECORD'):
        recall([raw('A',['oat'],['早餐']),raw('A',['soy'],['早餐'])],['oat'],'A')


def test_retired_product_excluded():
    catalog=[raw('A',['oat'],['早餐']),raw('B',['oat'],['早餐'],active=False)]
    assert recall(catalog,['oat'],'A') == ([],{}, {})


def test_missing_source_never_guesses():
    assert recall([raw('B',['oat'],['早餐'])],['oat'],'A') == ([],{}, {})


def test_term_empty_document():
    assert bm25([Product.read(raw('blank',[],[]))], ['燕麦'])=={}


def test_bad_intent_preserves_empty_search():
    assert run({'products':[]},{'sku_intent':{'intent':None}})['hits']==[]
