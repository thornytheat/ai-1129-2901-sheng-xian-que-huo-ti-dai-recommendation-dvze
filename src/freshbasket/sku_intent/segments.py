import re
import unicodedata
from decimal import Decimal

from .contracts import Intent, Pack, Span

UNIT = re.compile(r'(?<![0-9.])([0-9]+(?:\.[0-9]+)?)\s*(kg|g|千克|克|公斤)(?:\s*[×x*]\s*([1-9][0-9]*))?')
TOKEN = re.compile(r'[^\W_]+(?:[.-][^\W_]+)*')
GRAMS = {'kg': 1000, '千克': 1000, '公斤': 1000, '克': 1, 'g': 1}


def normalized(text):
    groups = []
    for index, char in enumerate(text):
        if groups and unicodedata.combining(char):
            old, start, _ = groups[-1]
            groups[-1] = (old + char, start, index + 1)
        else:
            groups.append((char, index, index + 1))
    chunks = []
    offsets = []
    for chunk, start, end in groups:
        value = unicodedata.normalize('NFKC', chunk).casefold()
        chunks.append(value)
        offsets.extend([(start, end)] * len(value))
    return ''.join(chunks), offsets


def split_query(raw, aliases, fallback_g):
    text, offsets = normalized(raw)
    match = UNIT.search(text)
    pack = Pack(Decimal(str(fallback_g)), 1)
    masked = text
    if match:
        quantity, unit, count = match.groups()
        units = int(count or 1)
        pack = Pack(Decimal(quantity) * GRAMS[unit] * units, units)
        masked = text[:match.start()] + ' ' * len(match.group()) + text[match.end():]
    if pack.unit_g <= 0 or pack.units > 100 or pack.weight_g > 50_000:
        raise ValueError('ORDER_PACK_RANGE')
    spans = [Span(aliases.get(m.group(), m.group()), offsets[m.start()][0], offsets[m.end()-1][1])
             for m in TOKEN.finditer(masked)]
    if match:
        spans.append(Span(f'{pack.weight_g.normalize():f}g', offsets[match.start()][0], offsets[match.end()-1][1]))
    terms = tuple(dict.fromkeys(span.text for span in spans if not re.fullmatch(r'[0-9.]+g', span.text)))
    return terms, pack, sorted(spans, key=lambda item: item.start)


def understand(query, aliases):
    words, pack, spans = split_query(query['order_line'], aliases, query['default_g'])
    if not words:
        raise ValueError('MISSING_PRODUCT_WORDS')
    restrictions = frozenset(query.get('excluded_allergens', ()))
    return Intent(query['missing_sku'], words, pack, restrictions, query.get('allow_brand_change', True)), spans
