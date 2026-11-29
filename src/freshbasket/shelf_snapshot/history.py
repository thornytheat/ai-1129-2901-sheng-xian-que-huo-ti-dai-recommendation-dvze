from collections import defaultdict

from .contracts import Event, timestamp


def at_time(records, branch, iso):
    cutoff = timestamp(iso)
    history = defaultdict(list)
    issues = []
    for row in records:
        if row.get('branch') != branch:
            continue
        try:
            event = Event.read(row)
        except (ValueError, KeyError, TypeError) as error:
            issues.append((row.get('sku','?'),f'INVALID_EVENT {error}'))
            continue
        if event.effective > cutoff or event.recorded > cutoff:
            continue
        history[event.sku].append(event)
    snapshot = {}
    for sku, group in sorted(history.items()):
        latest_key = max((item.effective,item.version) for item in group)
        latest = [item for item in group if (item.effective,item.version) == latest_key]
        facts = {(item.on_shelf,item.pending,item.hold,item.expires) for item in latest}
        if len(facts) != 1:
            issues.append((sku,'CONFLICTING_STOCK_VERSION'))
            continue
        item = min(latest,key=lambda entry: entry.recorded)
        snapshot[sku] = {
            'sellable': item.sellable,
            'expires': item.expires.isoformat(),
            'version': item.version,
            'effective': item.effective.isoformat(),
        }
        if item.pending + item.hold > item.on_shelf:
            issues.append((sku,'RESERVATIONS_EXCEED_COUNT'))
    return snapshot, sorted(issues)


def released_state(item):
    remaining = item['sellable']
    if remaining == 0:
        return '当前无货'
    if remaining <= 2:
        return '库存较低'
    return '有可售件数'


def stock_rows(snapshot, issues):
    by_warehouse_state = {sku: released_state(item) for sku,item in snapshot.items()}
    rows = [{'id':sku,'title':sku,'value':item['sellable'],
             'detail':f"{by_warehouse_state[sku]} · 库存版本 {item['version']} · 保质到 {item['expires']}"}
            for sku,item in snapshot.items()]
    rows.extend({'id':f'{sku}-{index}','title':sku,'value':'隔离','detail':reason}
                for index,(sku,reason) in enumerate(issues, 1))
    return rows
