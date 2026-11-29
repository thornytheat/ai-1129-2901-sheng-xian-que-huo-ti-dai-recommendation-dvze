"""读取整篮回放工作台的随包数据。"""
from json import loads
from pathlib import Path
from re import fullmatch

BASKET_FILE = Path(__file__).resolve().parents[3] / 'sample_data' / 'basket_plans.json'


def read_baskets(path: Path = BASKET_FILE) -> dict:
    source = loads(path.read_text(encoding='utf-8'))
    baskets = source.get('baskets')
    if not isinstance(baskets, list) or not baskets:
        raise ValueError('整篮场景索引为空')
    identifiers = set()
    for basket in baskets:
        key = basket.get('id')
        if not isinstance(key, str) or not fullmatch(r'[a-z0-9_-]{1,40}', key):
            raise ValueError('整篮场景标识格式无效')
        if key in identifiers:
            raise ValueError('整篮场景标识重复')
        if not isinstance(basket.get('label'), str) or not basket['label'].strip():
            raise ValueError('整篮场景缺少显示名称')
        identifiers.add(key)
    return source


def basket_choices(path: Path = BASKET_FILE):
    return [{'id': item['id'], 'label': item['label']} for item in read_baskets(path)['baskets']]


def select_basket(identifier: str, path: Path = BASKET_FILE) -> dict:
    source = read_baskets(path)
    for entry in source['baskets']:
        if entry['id'] == identifier:
            return entry
    raise LookupError(identifier)
