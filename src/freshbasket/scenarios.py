"""读取随工程发布的业务回放集。"""
from json import loads
from pathlib import Path
from re import fullmatch

DATA_FILE = Path(__file__).resolve().parents[2] / 'sample_data' / 'scenarios.json'


class UnknownScenario(LookupError):
    """场景 ID 不属于本数据版本。"""


def read_source(path: Path = DATA_FILE) -> dict:
    source = loads(path.read_text(encoding='utf-8'))
    scenes = source.get('queries')
    if not isinstance(scenes, list) or not scenes:
        raise ValueError('场景索引为空')
    identifiers = set()
    for scene in scenes:
        key = scene.get('id')
        if not isinstance(key, str) or not fullmatch(r'[a-z0-9_-]{1,40}', key):
            raise ValueError('场景标识格式无效')
        if key in identifiers:
            raise ValueError('场景标识重复')
        if not isinstance(scene.get('label'), str) or not scene['label'].strip():
            raise ValueError('场景缺少显示名称')
        identifiers.add(key)
    return source


def choices() -> list[dict]:
    return [{key: scene[key] for key in ('id', 'label')}
            for scene in read_source()['queries']]


def select(identifier: str) -> dict:
    source = read_source()
    for entry in source.pop('queries'):
        if entry['id'] == identifier:
            return {**source, 'query': entry}
    raise UnknownScenario(identifier)
