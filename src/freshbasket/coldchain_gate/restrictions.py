from datetime import datetime, timedelta
from decimal import Decimal, ROUND_CEILING

from .contracts import BasketLimits, Judgment


REJECTION_LABELS = {
    'INGREDIENT_UNVERIFIED':'配料表待核验', 'ALLERGEN_MISMATCH':'过敏原或交叉接触',
    'DIFFERENT_BRAND':'未授权更换品牌', 'ROUTE_TEMP_UNAVAILABLE':'配送温层不支持',
    'NO_STOCK_SNAPSHOT':'无可核实库存', 'INSUFFICIENT_UNITS':'仓内件数不足',
    'EXPIRY_MARGIN':'成交时已进入临期窗口', 'PACK_OVERFILL':'替代规格超出容差',
    'TOTAL_PRICE_LIMIT':'替代合计金额超过上限',
}


def judge(product, stock, source_brand, policy, eta):
    grams=Decimal(product['grams'])
    amount=int((policy.units_needed / grams).to_integral_value(rounding=ROUND_CEILING))
    cost=Decimal(str(product['price'])) * amount
    surplus=grams * amount - policy.units_needed
    reasons=[]
    table=product.get('allergens')
    if table is None and policy.allergens:
        reasons.append('INGREDIENT_UNVERIFIED')
    elif table is not None and policy.allergens.intersection(table):
        reasons.append('ALLERGEN_MISMATCH')
    if policy.same_brand and product['brand'] != source_brand:
        reasons.append('DIFFERENT_BRAND')
    if product['chain'] not in policy.temperature:
        reasons.append('ROUTE_TEMP_UNAVAILABLE')
    if not stock:
        reasons.append('NO_STOCK_SNAPSHOT')
    else:
        if stock['sellable'] < amount:
            reasons.append('INSUFFICIENT_UNITS')
        expiration=datetime.fromisoformat(stock['expires'])
        if expiration <= eta + timedelta(hours=policy.min_shelf_hours):
            reasons.append('EXPIRY_MARGIN')
    if surplus > policy.units_needed * policy.max_overfill:
        reasons.append('PACK_OVERFILL')
    if cost > policy.cost_cap:
        reasons.append('TOTAL_PRICE_LIMIT')
    return Judgment(product['sku'],tuple(reasons),amount,cost,surplus)


def evaluate(hits, products, stock, scenario, intent):
    if not intent or not hits:
        return []
    policy = BasketLimits.read(scenario,intent)
    if policy.cost_cap < 0 or policy.min_shelf_hours < 0 or policy.max_overfill < 0:
        raise ValueError('INVALID_SUBSTITUTION_LIMITS')
    eta=datetime.fromisoformat(scenario['arrival_at'])
    if eta.tzinfo is None:
        raise ValueError('DELIVERY_TIMEZONE_REQUIRED')
    by_id={product['sku']:product for product in products}
    origin=by_id[intent['product']]
    return [judge(by_id[hit['id']],stock.get(hit['id']),origin['brand'],policy,eta) for hit in hits]
