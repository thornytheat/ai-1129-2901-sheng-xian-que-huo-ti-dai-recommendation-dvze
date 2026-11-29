from .channels import recall


def run(case, previous):
    intent = previous['sku_intent']['intent']
    if intent:
        hits,lexical,purpose = recall(case['products'],intent['words'],intent['product'])
    else:
        hits,lexical,purpose = [],{},{}
    names = {row['sku']:row['name'] for row in case['products']}
    rows = [{'id':hit.sku,'title':names[hit.sku],
             'detail':f'商品词名次 {hit.ranks[0] or "—"} · 同用途名次 {hit.ranks[1] or "—"}',
             'value':round(hit.fused,5)} for hit in hits]
    return {'summary':'商品词检索与同用途清单合并，保留各路名次',
            'metrics':{'商品词命中':len(lexical),'同用途命中':len(purpose),'合并候选':len(hits)},
            'rows':rows,'hits':[hit.evidence() for hit in hits]}
