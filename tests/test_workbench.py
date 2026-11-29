import csv
import json
from io import StringIO

import pytest
from fastapi.testclient import TestClient

from freshbasket.api import app
from freshbasket.cli import main
from freshbasket.presentation import csv_cell, display_stage, seal
from freshbasket.scenarios import choices
from freshbasket.workflow import replay


@pytest.fixture
def client():
    return TestClient(app)


def test_catalog_documents_both_scenarios(client):
    reply = client.get('/api/scenarios')
    assert reply.status_code == 200
    identifiers = [item['id'] for item in reply.json()['items']]
    assert len(set(identifiers)) == len(identifiers)
    assert {'baseline', 'exception'} <= set(identifiers)


def test_health_identifies_the_project(client):
    assert client.get('/healthz').json() == {'status': 'ready', 'project': '生鲜缺货替代推荐'}


def test_unknown_scenario_has_no_default_fallback(client):
    response = client.get('/api/replay/missing-scenario')
    assert response.status_code == 404
    assert response.json()['detail'] == '该业务场景不存在'


def test_every_scenario_produces_ordered_public_stages():
    for item in choices():
        payload = replay(item['id'])
        assert payload['scenario'] == item
        assert [row['key'] for row in payload['stages']] == ['sku_intent', 'shelf_snapshot', 'substitute_recall', 'coldchain_gate', 'cart_reranking', 'basket_audit']
        assert all(stage['summary'] and stage['metrics'] for stage in payload['stages'])


def test_alternate_scenario_changes_business_result(client):
    baseline = client.get('/api/replay/baseline').json()
    exception = client.get('/api/replay/exception').json()
    assert baseline['stages'] != exception['stages']
    assert baseline['stages'][-1] != exception['stages'][-1]


def test_public_digest_covers_all_stages():
    original = replay('baseline')
    assert replay('baseline') == original
    digest = original.pop('digest')
    assert seal(original) == digest
    original['stages'][0]['summary'] += '更改'
    assert seal(original) != digest


def test_http_csv_has_full_evidence_for_its_version(client):
    payload = client.get('/api/replay/baseline').json()
    response = client.get('/api/evidence/baseline')
    assert response.status_code == 200
    assert response.headers['X-Replay-SHA256'] == payload['digest']
    lines = list(csv.DictReader(StringIO(response.content.decode('utf-8-sig'))))
    assert len(lines) == sum(len(stage['rows']) for stage in payload['stages'])
    assert lines and {line['回放摘要'] for line in lines} == {payload['digest']}


def test_cli_and_http_share_the_same_scenario(client, capsys):
    assert main(['replay', 'baseline']) == 0
    assert json.loads(capsys.readouterr().out) == client.get('/api/replay/baseline').json()


def test_csv_text_is_literal_and_signed_numbers_stay_numeric():
    assert csv_cell(' =C2') == "' =C2"
    assert csv_cell(-4.2) == '-4.2'
    assert csv_cell('正常条目') == '正常条目'


def test_stage_projection_discards_internal_fields():
    private = {'summary': '正常', 'metrics': {'命中': 1}, 'private_match': '内部',
               'rows': [{'id': 'A', 'title': '公开', 'detail': '依据', 'value': 1, 'raw_secret': '内部'}]}
    view = display_stage('key', '标签', private)
    assert 'private_match' not in view
    assert view['rows'] == [{'id': 'A', 'title': '公开', 'detail': '依据', 'value': 1}]
