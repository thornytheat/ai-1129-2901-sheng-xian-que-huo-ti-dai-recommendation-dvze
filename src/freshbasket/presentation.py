"""只投影可公开的阶段结果，并给导出文件加上回放凭据。"""
from hashlib import sha256
from io import StringIO
from json import dumps
from csv import writer
from math import isfinite


def display_value(value):
    if isinstance(value, (str, int)) and not isinstance(value, bool):
        return value
    if isinstance(value, float) and isfinite(value):
        return value
    raise TypeError('工作台数值必须为文本或有限数字')


def display_stage(key: str, label: str, result: dict) -> dict:
    rows = []
    for row in result['rows']:
        rows.append({'id': str(row['id']), 'title': str(row['title']),
                     'detail': str(row['detail']), 'value': display_value(row['value'])})
    return {'key': key, 'label': label, 'summary': str(result['summary']),
            'metrics': {str(name): display_value(value) for name, value in result['metrics'].items()},
            'rows': rows}


def seal(public: dict) -> str:
    payload = dumps(public, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(',', ':'))
    return sha256(payload.encode('utf-8')).hexdigest()


def csv_cell(value) -> str:
    if not isinstance(value, str):
        return str(value)
    if value.lstrip().startswith(('=', '+', '-', '@', '\t', '\r')):
        return "'" + value
    return value


def export_run(result: dict) -> str:
    stream = StringIO(newline='')
    output = writer(stream)
    output.writerow(['场景', '回放摘要', '阶段', '编号', '条目', '依据', '读数'])
    for stage in result['stages']:
        for row in stage['rows']:
            data = [result['scenario']['label'], result['digest'], stage['label'],
                    row['id'], row['title'], row['detail'], row['value']]
            output.writerow([csv_cell(item) for item in data])
    return stream.getvalue()
