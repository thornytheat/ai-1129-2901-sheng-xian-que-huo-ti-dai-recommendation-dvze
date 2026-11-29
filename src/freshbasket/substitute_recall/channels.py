from collections import Counter
from math import log1p

from .contracts import Hit, Product


def bm25(products, terms):
    if not products or not terms:
        return {}
    frequencies = {item.key:Counter(item.words) for item in products}
    avg_length = sum(map(len,(item.words for item in products))) / len(products)
    if not avg_length:
        return {}
    stats = {word:sum(word in counts for counts in frequencies.values()) for word in set(terms)}
    result = {}
    for item in products:
        count = frequencies[item.key]
        correction = 1.2 * (0.25 + 0.75 * len(item.words) / avg_length)
        score = 0.0
        for word,n in sorted(stats.items()):
            if n and count[word]:
                idf = log1p((len(products) - n + .5) / (n + .5))
                score += idf * 2.2 * count[word] / (count[word] + correction)
        if score > 0:
            result[item.key] = score
    return result


def use_similarity(products, source):
    result = {}
    for item in products:
        shared = len(item.use_cases & source.use_cases)
        if shared:
            value = shared / len(item.use_cases | source.use_cases)
            size_fit = min(item.grams,source.grams) / max(item.grams,source.grams)
            result[item.key] = value * (0.6 + 0.4 * size_fit)
    return result


def fuse(*channels):
    positions = [{key:index for index,key in enumerate(sorted(scores,key=lambda key:(-scores[key],key)),1)}
                 for scores in channels]
    hits = [Hit(sku,tuple(ranking.get(sku) for ranking in positions),
                sum(1 / (12 + ranking[sku]) for ranking in positions if sku in ranking))
            for sku in set().union(*positions)]
    return sorted(hits,key=lambda hit:(-hit.fused,hit.sku))


def searchable_products(catalog):
    active = {}
    for raw in catalog:
        if not raw.get('active', True):
            continue
        item = Product.read(raw)
        if item.key in active and active[item.key] != item:
            raise ValueError('CONFLICTING_PRODUCT_SEARCH_RECORD')
        active[item.key] = item
    return list(active.values())


def recall(catalog, words, source_key):
    items = searchable_products(catalog)
    initial = next((item for item in items if item.key == source_key),None)
    if initial is None:
        return [], {}, {}
    candidates = [item for item in items if item.key != source_key]
    lexical = bm25(candidates,words)
    purpose = use_similarity(candidates,initial)
    return fuse(lexical,purpose),lexical,purpose
