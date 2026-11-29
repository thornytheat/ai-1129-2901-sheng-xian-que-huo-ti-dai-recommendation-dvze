from .history import at_time, released_state, stock_rows


def run(case, previous):
    scenario = case['query']
    snapshot, issues = at_time(case['inventory_events'], scenario['branch'], scenario['decision_at'])
    return {
        'summary': f"回放 {scenario['branch']} 前置仓可售数量",
        'metrics': {'库存条目': len(snapshot), '有货品种': sum(row['sellable'] > 0 for row in snapshot.values()), '需复核': len(issues),
                    '低库存': sum(released_state(row) == '库存较低' for row in snapshot.values())},
        'rows': stock_rows(snapshot, issues),
        'stock': snapshot,
        'issues': issues,
    }
