(() => {
    'use strict';
    const element = id => document.getElementById(id);
    const scene = element('basket');
    let snapshot, selected = 0;

    const node = (tag, text, name) => {
        const result = document.createElement(tag);
        result.textContent = text;
        if (name) result.className = name;
        return result;
    };

    async function read(path) {
        const response = await fetch(path);
        if (!response.ok) throw new Error(`读取失败（${response.status}）`);
        return response.json();
    }

    const STATUS_LABEL = {
        PENDING_CONFIRMATION: '待客户确认',
        SUPERSEDED: '已被新方案更替',
    };
    const TRIGGER_LABEL = {
        FIRST_DECISION: '首次决策',
        UPSTREAM_STOCK_OVER_ALLOCATION: '库存更新超量重算',
        MANUAL_RECHECK: '人工复核重算',
    };
    const LINE_STATUS = { FULFILLED: '已补齐', UNFULFILLED: '未能补齐' };

    function showMetrics(plan) {
        const metrics = [
            ['补齐缺货行', `${plan.fulfilled_count} / ${plan.outcomes.length}`],
            ['顺位代价', plan.rank_cost],
            ['决策状态', STATUS_LABEL[plan.status] || plan.status],
            ['决策时点', plan.decided_at.replace('T', ' ').slice(0, 19)],
        ];
        element('metrics').replaceChildren(...metrics.map(([name, value]) => {
            const item = node('div', '', 'datum');
            item.append(node('dt', name), node('dd', String(value)));
            return item;
        }));
    }

    function showPlan(index) {
        selected = index;
        const record = snapshot.decisions[index];
        const plan = record.plan;
        element('plan-summary').textContent =
            `${TRIGGER_LABEL[record.trigger] || record.trigger} · 方案 ${plan.plan_id}` +
            (plan.supersedes ? ` · 更替 ${plan.supersedes}` : '') +
            (plan.note ? ` · ${plan.note}` : '');
        showMetrics(plan);
        const blocks = plan.outcomes.map(outcome => {
            const block = node('div', '', 'plan-line');
            const title = node('h3', `缺货行 ${outcome.line_id} `);
            title.append(node('span', LINE_STATUS[outcome.status] || outcome.status,
                `tag tag-${outcome.status.toLowerCase()}`));
            block.append(title);
            for (const allocation of outcome.allocations) {
                block.append(node('p',
                    `替代 ${allocation.name}（${allocation.sku}）× ${allocation.units} 件 · 推荐顺位 #${allocation.rank}`,
                    'plan-detail'));
            }
            for (const rejected of outcome.rejected) {
                const label = rejected.sku ? `${rejected.sku}：${rejected.reason_label}`
                    : rejected.reason_label;
                block.append(node('p', `未采用 ${label}`, 'plan-detail'));
            }
            return block;
        });
        const wrap = node('div', '', 'plan-block');
        wrap.append(...blocks);
        element('records').replaceChildren(wrap);
        renderLedger();
    }

    function renderLedger() {
        const target = element('ledger-list');
        const cards = snapshot.decisions.map((record, index) => {
            const card = node('li', '', `ledger-card${record.plan.status === 'SUPERSEDED' ? ' superseded' : ''}`);
            const button = node('button', '');
            button.type = 'button';
            button.setAttribute('aria-pressed', String(index === selected));
            button.append(
                node('span', record.plan.decided_at.replace('T', ' ').slice(0, 19), 'ledger-when'),
                node('span', TRIGGER_LABEL[record.trigger] || record.trigger, 'ledger-trigger'),
                node('span', `补齐 ${record.plan.fulfilled_count} 行 · ${STATUS_LABEL[record.plan.status] || record.plan.status}`, 'ledger-state'),
            );
            button.addEventListener('click', () => showPlan(index));
            card.append(button);
            return card;
        });
        target.replaceChildren(...cards);
    }

    async function refresh(event) {
        if (event) event.preventDefault();
        const requested = scene.value;
        element('status').textContent = '正在回放';
        element('status').dataset.state = 'busy';
        element('run').disabled = true;
        try {
            snapshot = await read(`/api/basket-replay/${encodeURIComponent(requested)}`);
            selected = snapshot.decisions.length - 1;
            showPlan(selected);
            element('case-name').textContent = snapshot.basket.label;
            element('status').textContent = '回放完成';
            element('status').dataset.state = 'ready';
        } catch (error) {
            element('status').textContent = error.message;
            element('status').dataset.state = 'error';
        } finally {
            element('run').disabled = false;
        }
    }

    async function load() {
        try {
            const index = await read('/api/baskets');
            for (const entry of index.items) {
                const option = node('option', entry.label);
                option.value = entry.id;
                scene.add(option);
            }
            scene.disabled = false;
            await refresh();
        } catch (error) {
            element('status').textContent = error.message;
            element('status').dataset.state = 'error';
        }
    }

    element('form').addEventListener('submit', refresh);
    load();
})();
