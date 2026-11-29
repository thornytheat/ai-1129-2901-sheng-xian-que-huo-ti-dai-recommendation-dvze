"""按业务依赖顺序执行本工程各子包。"""
from .presentation import display_stage, seal
from .scenarios import select
from .sku_intent.service import run as sku_intent
from .shelf_snapshot.service import run as shelf_snapshot
from .substitute_recall.service import run as substitute_recall
from .coldchain_gate.service import run as coldchain_gate
from .cart_reranking.service import run as cart_reranking
from .basket_audit.service import run as basket_audit

NAME = '生鲜缺货替代推荐'
STAGES = (
    ('sku_intent', '购物篮需求', sku_intent),
    ('shelf_snapshot', '货架时点', shelf_snapshot),
    ('substitute_recall', '替代召回', substitute_recall),
    ('coldchain_gate', '配送限制', coldchain_gate),
    ('cart_reranking', '替代顺位', cart_reranking),
    ('basket_audit', '篮子复核', basket_audit),
)


def replay(identifier: str) -> dict:
    case = select(identifier)
    outputs = {}
    public = []
    for key, label, operate in STAGES:
        calculated = operate(case, outputs)
        public.append(display_stage(key, label, calculated))
        outputs[key] = calculated
    query = case['query']
    result = {'project': NAME, 'scenario': {'id': identifier, 'label': query['label']},
              'stages': public}
    result['digest'] = seal(result)
    return result
