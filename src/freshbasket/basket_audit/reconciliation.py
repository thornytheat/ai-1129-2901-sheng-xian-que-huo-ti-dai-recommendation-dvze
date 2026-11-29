from collections import Counter
from math import fsum, log2

from .contracts import Funnel, Relevance


def judgments(rows, query_id):
    grades={}
    for item in rows:
        if item['query_id'] != query_id:
            continue
        record=Relevance.read(item)
        original=grades.setdefault(record.sku,record.grade)
        if original != record.grade:
            raise ValueError('JUDGMENT_CONFLICT')
    return grades


def discounted(grades):
    return fsum((2**grade-1)/log2(pos+2) for pos,grade in enumerate(grades))


def evaluate(order, labels, limit):
    ideal=discounted(sorted(labels.values(),reverse=True)[:limit])
    if not labels:
        return {'value':None,'state':'UNJUDGED','judged':0}
    visible=order[:limit]
    judged=sum(key in labels for key in visible)
    if not ideal:
        return {'value':None,'state':'NO_POSITIVE_LABELS','judged':judged}
    return {'value':discounted([labels.get(key,0) for key in visible])/ideal,
            'state':'SCORED','judged':judged}


def unique(keys, label):
    materialized = tuple(keys)
    distinct = frozenset(materialized)
    if len(distinct) != len(materialized):
        raise ValueError(f'DUPLICATE_{label}_EVIDENCE')
    return distinct


def collect(recall, eligibility, rerank):
    funnel=Funnel(unique((row['id'] for row in recall['hits']),'RECALL'),
                  unique((row['id'] for row in eligibility['passed']),'PASS'),
                  unique((row['id'] for row in eligibility['rejected']),'REJECTION'),
                  unique((row['sku'] for row in rerank['ranked']),'DISPLAY'),
                  unique((sku for sku,_reason in rerank['suppressed']),'OMISSION'))
    funnel.assert_conserved()
    return funnel


def reason_counts(rejected):
    counter = Counter()
    for record in rejected:
        counter.update(set(record['reasons']))
    return dict(sorted(counter.items(),key=lambda item:(-item[1],item[0])))


def disposition(selected, rejected):
    if selected:
        return 'WAIT_CUSTOMER_CONFIRMATION'
    if not rejected:
        return 'MANUAL_CATALOG_LOOKUP'
    reasons=reason_counts(rejected)
    if set(reasons) <= {'NO_STOCK_SNAPSHOT','INSUFFICIENT_UNITS','EXPIRY_MARGIN'}:
        return 'MANUAL_WAREHOUSE_RECHECK'
    return 'CONTACT_CUSTOMER_NO_SAFE_SUBSTITUTE'
