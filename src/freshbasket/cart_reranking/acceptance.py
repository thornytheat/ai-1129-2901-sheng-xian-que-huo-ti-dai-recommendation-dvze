from collections import Counter, defaultdict
from datetime import datetime
from math import fsum

from .contracts import Impression, Rating


def historical(records, cutoff):
    end=datetime.fromisoformat(cutoff)
    groups=defaultdict(set)
    for raw in records:
        try:
            impression=Impression.read(raw)
        except (ValueError, KeyError, TypeError):
            continue
        if impression.time < end:
            groups[impression.event_key].add(impression)
    by_sku=defaultdict(list)
    for _, variants in sorted(groups.items()):
        if len(variants)==1:
            item=next(iter(variants))
            by_sku[item.sku].append(item)
    return by_sku


def ips_rate(events, prior=(2,6), cap=5.0):
    weight=[min(cap,1/item.propensity) for item in events]
    successes=fsum(value for item,value in zip(events,weight) if item.accepted)
    return (successes + prior[0]) / (fsum(weight) + prior[1])


def score_candidates(accepted, recall, catalog, events, budget):
    brand_by={item['sku']:item['brand'] for item in catalog}
    ordinal={item['id']:item['score'] for item in recall}
    ratings=[]
    for record in accepted:
        sku=record['id']
        history=events.get(sku,())
        fit=ips_rate(history)
        price_pressure=record['cost_cents'] / max(1,budget)
        relevance=ordinal.get(sku,0) * 6.5
        value=.5*relevance + .45*fit - .14*price_pressure
        ratings.append(Rating(sku,value,fit,len(history),brand_by[sku],record['cost_cents'],record['units']))
    return ratings


def diversify(ratings, limit, brand_max=2):
    brands=Counter()
    selected=[]
    suppressed=[]
    available=sorted(ratings,key=lambda item:(-item.score,item.costs,item.sku))
    while available:
        winner=min(available,key=lambda item:(-(item.score-.09*brands[item.brand]),item.costs,item.sku))
        available.remove(winner)
        if brands[winner.brand]>=brand_max:
            suppressed.append((winner.sku,'BRAND_EXPOSURE_LIMIT'))
        elif len(selected)>=limit:
            suppressed.append((winner.sku,'SCREEN_LIMIT'))
        else:
            selected.append(winner)
            brands[winner.brand]+=1
    return selected,suppressed
