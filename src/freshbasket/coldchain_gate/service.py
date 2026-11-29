from .restrictions import evaluate, REJECTION_LABELS


def run(case, previous):
    products=case['products']
    names={record['sku']:record['name'] for record in products}
    verdicts = evaluate(previous['substitute_recall']['hits'],products,previous['shelf_snapshot']['stock'],
                        case['query'],previous['sku_intent']['intent'])
    passed=[row.as_record() for row in verdicts if not row.reasons]
    rejected=[row.as_record() for row in verdicts if row.reasons]
    rows=[{'id':row.sku,'title':names[row.sku],
           'detail':'；'.join(REJECTION_LABELS[reason] for reason in row.reasons) or f'{row.units} 件可送 · ￥{row.money:.2f}',
           'value':'拦截' if row.reasons else '可替换'} for row in verdicts]
    return {'summary':'按实际替代件数组合复核每条硬约束',
            'metrics':{'通过约束':len(passed),'淘汰':len(rejected),'原因条数':sum(len(row['reasons']) for row in rejected)},
            'rows':rows,'passed':passed,'rejected':rejected}
