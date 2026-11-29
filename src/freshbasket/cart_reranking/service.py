from dataclasses import asdict
from decimal import Decimal

from .acceptance import diversify, historical, score_candidates


def run(case, previous):
    query=case['query']
    old=historical(case['replacement_events'],query['decision_at'])
    budget=int(Decimal(str(query['cost_cap']))*100)
    ratings=score_candidates(previous['coldchain_gate']['passed'],previous['substitute_recall']['hits'],case['products'],old,budget)
    chosen, omitted=diversify(ratings,query.get('limit',5),query.get('max_per_brand',2))
    names={item['sku']:item['name'] for item in case['products']}
    return {'summary':'综合用途相关性、逆倾向接受率和价格，限制同品牌占屏',
            'metrics':{'排名入选':len(chosen),'品牌数':len({row.brand for row in chosen}),
                       '有效曝光':sum(row.examples for row in ratings)},
            'rows':[{'id':row.sku,'title':names[row.sku],
                     'detail':f'￥{row.costs/100:.2f} · {row.units} 件 · 历史接受率 {row.acceptance:.1%}',
                     'value':round(row.score,5)} for row in chosen],
            'ranked':[asdict(row) for row in chosen],'suppressed':omitted}
