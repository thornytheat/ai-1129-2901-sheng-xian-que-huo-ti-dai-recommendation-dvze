from math import log2

import pytest
from freshbasket.basket_audit.contracts import Funnel, Relevance
from freshbasket.basket_audit.reconciliation import collect, disposition, evaluate, judgments


def test_empty_and_no_positive_are_distinct():  # TRAP-43
    assert evaluate([],{},3)=={'value':None,'state':'UNJUDGED','judged':0}
    assert evaluate(['A'],{'A':0},3)=={'value':None,'state':'NO_POSITIVE_LABELS','judged':1}


def test_reference_ndcg_two_items():
    result=evaluate(['B','A'],{'A':3,'B':1},2)
    assert result['value']==pytest.approx((1+7/log2(3))/(7+1/log2(3)))


def test_disjoint_stage_accounting():
    funnel=collect({'hits':[{'id':'A'},{'id':'B'}]}, {'passed':[{'id':'A'}],'rejected':[{'id':'B'}]},
                   {'ranked':[{'sku':'A'}],'suppressed':[]})
    assert funnel.selected == {'A'} and funnel.rejected == {'B'}


def test_conservation_detects_illegal_output():
    with pytest.raises(ValueError,match='GATE_ACCOUNTING_MISMATCH'):
        Funnel(frozenset({'A'}),frozenset({'B'}),frozenset(),frozenset(),frozenset()).assert_conserved()


def test_followup_depends_on_block_kind():
    assert disposition(set(),[{'reasons':['NO_STOCK_SNAPSHOT']}])=='MANUAL_WAREHOUSE_RECHECK'
    assert disposition(set(),[{'reasons':['ALLERGEN_MISMATCH']}])=='CONTACT_CUSTOMER_NO_SAFE_SUBSTITUTE'


def test_conflicting_grades_refused():
    with pytest.raises(ValueError,match='JUDGMENT_CONFLICT'):
        judgments([{'query_id':'q','sku':'A','grade':1},{'query_id':'q','sku':'A','grade':2}],'q')


def test_reason_count_is_per_candidate():
    from freshbasket.basket_audit.reconciliation import reason_counts

    assert reason_counts([{'reasons':['B','B','A']},{'reasons':['A']}])=={'A':2,'B':1}


def test_grades_stay_integral():
    with pytest.raises(ValueError,match='INVALID_JUDGMENT_GRADE'):
        Relevance.read({'sku':'A','grade':.5})


def test_repeated_recall_is_not_silently_counted_once():
    with pytest.raises(ValueError, match='DUPLICATE_RECALL_EVIDENCE'):
        collect({'hits':[{'id':'A'},{'id':'A'}]}, {'passed':[{'id':'A'}],'rejected':[]},
                {'ranked':[{'sku':'A'}],'suppressed':[]})
