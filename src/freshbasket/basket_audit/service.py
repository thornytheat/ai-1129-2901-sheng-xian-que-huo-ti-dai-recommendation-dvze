from .reconciliation import collect, disposition, evaluate, judgments, reason_counts


ACTIONS={'WAIT_CUSTOMER_CONFIRMATION':'待客户确认替换','MANUAL_CATALOG_LOOKUP':'转客服核对品名',
         'MANUAL_WAREHOUSE_RECHECK':'转仓库复核批次','CONTACT_CUSTOMER_NO_SAFE_SUBSTITUTE':'联系客户处理原缺货行'}


def run(case, previous):
    filters=previous['coldchain_gate']
    rerank=previous['cart_reranking']
    funnel=collect(previous['substitute_recall'],filters,rerank)
    labels=judgments(case['judgments'],case['query']['id'])
    score=evaluate([row['sku'] for row in rerank['ranked']],labels,case['query'].get('limit',5))
    status=disposition(funnel.selected,filters['rejected'])
    return {'summary':ACTIONS[status], 'metrics':{
                '初始候选':len(funnel.recalled),'约束通过':len(funnel.passed),
                '替换选项':len(funnel.selected),'排序评测':round(score['value'],4) if score['value'] is not None else '无法计分'},
            'rows':rerank['rows'],'status':status,'evaluation':score,
            'accounting':{'rejected':len(funnel.rejected),'suppressed':len(funnel.omitted)},
            'rejection_reasons':reason_counts(filters['rejected']),
            'display_reasons':dict(rerank['suppressed'])}
