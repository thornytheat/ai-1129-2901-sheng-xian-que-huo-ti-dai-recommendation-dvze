from .segments import understand


def run(case, previous):
    query = case['query']
    try:
        intent, spans = understand(query, case['basket_aliases'])
    except ValueError as error:
        return {'summary': '原订单规格需人工确认', 'metrics': {'识别词': 0}, 'rows': [], 'error': str(error), 'intent': None}
    return {
        'summary': f'按原缺货行的 {intent.pack.weight_g:g} 克核对替代规格',
        'metrics': {'有效品名': len(intent.words), '原订件数': intent.pack.units, '过敏限制': len(intent.excluded)},
        'rows': [span.report(query['order_line']) for span in spans],
        'intent': {
            'product': intent.product,
            'words': list(intent.words),
            'grams': float(intent.pack.weight_g),
            'excluded': sorted(intent.excluded),
            'allow_brand_change': intent.allow_brand_change,
        },
    }
