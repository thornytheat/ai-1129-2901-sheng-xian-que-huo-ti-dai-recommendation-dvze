(() => {
    'use strict';
    const element = id => document.getElementById(id);
    const scene = element('scenario');
    let snapshot, selected, generation = 0;

    function node(tag, text, name) {
        const result = document.createElement(tag);
        result.textContent = text;
        if (name) result.className = name;
        return result;
    }

    async function read(path) {
        const response = await fetch(path);
        if (!response.ok) throw new Error(`读取失败（${response.status}）`);
        return response.json();
    }

    function showMetrics(stage) {
        const metrics = Object.entries(stage.metrics).map(([name, value]) => {
            const item = node('div', '', 'datum');
            item.append(node('dt', name), node('dd', String(value)));
            return item;
        });
        element('metrics').replaceChildren(...metrics);
    }

    function showRows(stage) {
        const target = element('records');
        if (!stage.rows.length) {
            target.replaceChildren(node('p', '此阶段没有可列出的条目。请查看阶段说明与筛查依据。', 'empty'));
            return;
        }
        const list = node('ol', '', 'record-list');
        for (const row of stage.rows) {
            const record = node('li', '', 'record');
            const details = node('details', '', 'record-entry');
            const opener = node('summary', '', 'record-summary');
            const identity = node('span', '', 'record-name');
            identity.append(node('small', row.id, 'record-id'), node('strong', row.title));
            opener.append(identity, node('span', String(row.value), 'reading'));
            const evidence = node('p', row.detail, 'record-detail');
            details.append(opener, evidence);
            record.append(details);
            list.append(record);
        }
        target.replaceChildren(list);
    }

    function showTrace() {
        const entries = snapshot.stages.map((stage, index) => {
            const item = node('li', '', 'trace-step');
            const button = node('button', '', 'trace-button');
            button.type = 'button';
            button.setAttribute('aria-pressed', String(index === selected));
            const quantity = node('span', String(stage.rows.length), 'trace-number');
            const label = node('span', stage.label, 'trace-label');
            const guide = node('span', '', 'trace-scale');
            const longest = Math.max(1, ...snapshot.stages.map(view => view.rows.length));
            guide.style.setProperty('--amount', `${100 * stage.rows.length / longest}%`);
            guide.setAttribute('aria-hidden', 'true');
            button.append(label, guide, quantity);
            button.addEventListener('click', () => selectStage(index));
            item.append(button);
            return item;
        });
        element('trace-list').replaceChildren(...entries);
    }

    function selectStage(index) {
        selected = index;
        const stage = snapshot.stages[index];
        element('stage-title').textContent = stage.label;
        element('stage-summary').textContent = stage.summary;
        showMetrics(stage);
        showRows(stage);
        showTrace();
        for (const link of element('module-links').querySelectorAll('button')) {
            link.setAttribute('aria-current', String(Number(link.dataset.stage) === index));
        }
    }

    async function refresh(event) {
        if (event) event.preventDefault();
        const request = ++generation;
        const requested = scene.value;
        element('status').textContent = '正在回放';
        element('status').dataset.state = 'busy';
        element('run').disabled = true;
        try {
            const result = await read(`/api/replay/${encodeURIComponent(requested)}`);
            if (request !== generation) return;
            snapshot = result;
            selectStage(result.stages.length - 1);
            element('case-name').textContent = result.scenario.label;
            const download = element('download');
            download.href = `/api/evidence/${encodeURIComponent(requested)}`;
            download.removeAttribute('hidden');
            element('run-id').textContent = result.digest.slice(0, 12);
            element('status').textContent = '回放完成';
            element('status').dataset.state = 'ready';
        } catch (error) {
            if (request !== generation) return;
            element('status').textContent = error.message;
            element('status').dataset.state = 'error';
        } finally {
            if (request === generation) element('run').disabled = false;
        }
    }

    async function load() {
        try {
            const index = await read('/api/scenarios');
            for (const entry of index.items) {
                const option = node('option', entry.label);
                option.value = entry.id;
                scene.add(option);
            }
            if (index.items.some(item => item.id === 'baseline')) scene.value = 'baseline';
            scene.disabled = false;
            await refresh();
        } catch (error) {
            element('status').textContent = error.message;
            element('status').dataset.state = 'error';
        }
    }

    element('form').addEventListener('submit', refresh);
    element('module-links').addEventListener('click', event => {
        const link = event.target.closest('button[data-stage]');
        if (link && snapshot) selectStage(Number(link.dataset.stage));
    });
    load();
})();
