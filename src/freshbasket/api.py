"""本地工作台和回放接口。"""
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from .allocation_desk.dataloader import basket_choices
from .allocation_desk.service import ledger_view
from .presentation import export_run
from .scenarios import UnknownScenario, choices
from .workflow import NAME, replay

app = FastAPI(title=NAME, version='1.0.0')
WEB = Path(__file__).parent / 'web'
app.mount('/static', StaticFiles(directory=WEB), name='static')


@app.get('/', include_in_schema=False)
def desk():
    return FileResponse(WEB / 'index.html')


@app.get('/basket', include_in_schema=False)
def basket_desk():
    return FileResponse(WEB / 'basket.html')


@app.get('/healthz')
def health():
    return {'status': 'ready', 'project': NAME}


@app.get('/api/scenarios')
def list_scenarios():
    return {'items': choices()}


@app.get('/api/baskets')
def list_baskets():
    return {'items': basket_choices()}


@app.get('/api/basket-replay/{basket}')
def run_basket(basket: str):
    try:
        return ledger_view(basket)
    except LookupError as error:
        raise HTTPException(404, '该整篮场景不存在') from error


@app.get('/api/replay/{scenario}')
def run_scenario(scenario: str):
    try:
        return replay(scenario)
    except UnknownScenario as error:
        raise HTTPException(404, '该业务场景不存在') from error


@app.get('/api/evidence/{scenario}')
def download_evidence(scenario: str):
    output = run_scenario(scenario)
    return Response('\ufeff' + export_run(output), media_type='text/csv',
                    headers={'Content-Disposition': f'attachment; filename="{scenario}-evidence.csv"',
                             'X-Replay-SHA256': output['digest']})
