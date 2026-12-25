// The task table of a Hub group. One set of data, three layouts: a row per person, a split cell, or a row that opens.
document.addEventListener('DOMContentLoaded', () => {
    const page = byId('ht-page'); if (!page) return;
    const base = page.dataset.api, host = byId('ht'), store = 'hub.table:' + base, ROLE = {preparer:'Preparer', reviewer:'Reviewer'};
    const view = {scale:'week', start:'', measure:'budget', query:'', sub:'', mine:false, open:false, folded:[]};
    try { Object.assign(view, JSON.parse(localStorage.getItem(store) || '{}'), {start:'', query:''}); } catch (_) {}
    let data = null, lastColumn = null, columnsShown = false;
    const expanded = new Set(), dirty = new Set();
    const remember = () => { try { localStorage.setItem(store, JSON.stringify(view)); } catch (_) {} };
    const fail = err => showToast(err.message, 5000);
    const el = (tag, cls, text) => { const node = document.createElement(tag); if (cls) node.className = cls; if (text !== undefined) node.textContent = text; return node; };
    const num = value => value ? formatHours(value) : '', short = day => day ? day.slice(8) + '/' + day.slice(5, 7) : '';
    const fold = text => text.toLocaleLowerCase('tr-TR');
    const person = id => data.members.find(m => m.id === id), taskOf = id => data.tasks.find(t => t.id === Number(id));
    const roles = () => data.fields.includes('reviewer') ? ['preparer','reviewer'] : ['preparer'];
    const outcome = task => data.statuses.find(s => s.id === task.status)?.outcome || '';
    const canWrite = (task, role, measure) => measure === 'budget' ? task.can.plan : measure === 'actual' && task.can.actual.includes(role);

    async function remove(path) {
        const response = await fetch(base + path, {method:'DELETE'}), result = await response.json().catch(() => ({}));
        if (!response.ok || !result.success) throw new Error(result.error || 'İşlem tamamlanamadı. Tekrar deneyin.');
    }
    const fetchTable = () => api(base + '/table?' + new URLSearchParams({scale:view.scale, start:view.start}));

    // ============ DRAWING ============
    const shape = () => JSON.stringify([data.columns.map(c => c.start), data.layout, data.fields, view.measure, view.folded, [...expanded], data.engagements.map(e => [e.id, e.plan]), data.statuses, data.tags,
        shown().map(([e, tasks]) => [e.id, tasks.map(t => [t.id, t.name, t.preparer, t.reviewer, t.priority, t.tags, t.can])])]);
    let drawn = '';
    function shown() {
        const words = fold(view.query).split(/\s+/).filter(Boolean), filtered = words.length || view.mine || view.sub;
        return data.engagements.filter(e => !view.sub || e.subs.includes(Number(view.sub)) || data.tasks.some(t => t.engagement === e.id && [t.preparer, t.reviewer].some(id => person(id)?.subs.includes(Number(view.sub))))).map(e => {
            const tasks = data.tasks.filter(t => t.engagement === e.id && !(view.open && outcome(t)) && (!view.mine || [t.preparer, t.reviewer].includes(data.me)) &&
                words.every(word => fold([t.name, e.name, e.client, person(t.preparer)?.name, person(t.reviewer)?.name].join(' ')).includes(word)));
            return [e, tasks];
        }).filter(([e, tasks]) => tasks.length || !filtered);
    }
    function overloaded(task, role, i) {
        const load = data.load[task[role]]?.[i];
        return load && load[0] + load[1] > data.capacity[i];
    }
    // One place for hours: an input where this account may write, text elsewhere.
    function slot(parent, task, role, i, measure) {
        const hours = task.hours[role], budget = hours.budget[i], actual = hours.actual[i];
        if (measure === 'compare') {
            const node = el('span', 'ht-text' + (actual > budget ? ' ht-more' : actual ? ' ht-fine' : ''), budget || actual ? `${formatHours(actual)} / ${formatHours(budget)}` : '');
            parent.append(node); return;
        }
        if (!canWrite(task, role, measure)) { parent.append(el('span', 'ht-text', num(hours[measure][i]))); return; }
        const input = el('input', 'ht-in'); input.inputMode = 'decimal'; input.autocomplete = 'off';
        input.value = input.dataset.saved = num(hours[measure][i]);
        Object.assign(input.dataset, {task:task.id, role, col:i, measure});
        input.setAttribute('aria-label', `${task.name}, ${ROLE[role]} ${person(task[role])?.name || 'atanmadı'}, ${data.columns[i].label}, ${measure === 'budget' ? 'budget' : 'actual'} saat`);
        if (measure === 'actual' && budget) input.placeholder = formatHours(budget);
        parent.append(input);
    }
    function columnClass(task, i, role) {
        const column = data.columns[i], inside = task && (task.start || task.end) && (!task.start || column.end >= task.start) && (!task.end || column.start <= task.end);
        return 'ht-cell' + (column.now ? ' ht-now' : '') + (inside ? ' ht-inside' : '') + (role && task.hours[role].budget[i] && overloaded(task, role, i) ? ' ht-over' : '');
    }
    function total(td, task, list) {
        let budget = 0, actual = 0, planned = 0;
        for (const role of list) { budget += task.hours[role].sum[0]; actual += task.hours[role].sum[1]; planned += task[role + '_budget']; }
        [budget, actual, planned] = [budget, actual, planned].map(v => Math.round(v * 100) / 100);
        if (view.measure === 'budget') {
            td.textContent = planned && planned !== budget ? `${formatHours(budget)} / ${formatHours(planned)}` : num(budget);
            if (planned && planned !== budget) { td.classList.add('ht-gap'); td.title = budget < planned ? `${formatHours(planned - budget)} sa henüz haftalara dağıtılmadı` : `Budget time ${formatHours(budget - planned)} sa aşıldı`; }
        } else if (view.measure === 'actual') td.textContent = num(actual);
        else { td.textContent = budget || actual ? `${formatHours(actual)} / ${formatHours(budget)}` : ''; td.classList.toggle('ht-more', actual > budget); }
    }
    function personButton(parent, task, role, tag) {
        const who = person(task[role]), node = el(task.can.plan ? 'button' : 'span', 'ht-who' + (who ? '' : ' ht-nobody'));
        if (tag) node.append(el('b', '', ROLE[role][0]));
        node.append(el('span', '', who ? who.name : task.can.plan ? ROLE[role] + ' seç' : '—'));
        if (who) node.title = `${ROLE[role]}: ${who.name} · ${who.title}`;
        if (task.can.plan) { node.type = 'button'; node.dataset.who = role; node.dataset.task = task.id; }
        parent.append(node);
    }
    function lead(row, task, span) {
        const name = el('td', 'ht-name'), status = el('td', 'ht-status-cell'); name.rowSpan = status.rowSpan = span;
        if (data.layout === 'detail') {
            const toggle = el('button', 'ht-toggle'); toggle.type = 'button'; toggle.dataset.expand = task.id; toggle.setAttribute('aria-expanded', String(expanded.has(task.id))); toggle.setAttribute('aria-label', task.name + ' saatleri');
            toggle.append(el('i', 'fas ' + (expanded.has(task.id) ? 'fa-chevron-down' : 'fa-chevron-right'))); name.append(toggle);
        }
        const open = el('button', 'ht-open', task.name); open.type = 'button'; open.dataset.edit = task.id; name.append(open);
        if (data.fields.includes('priority') && task.priority) { const mark = el('i', 'fas ' + (task.priority === 'high' ? 'fa-arrow-up ht-high' : 'fa-arrow-down ht-low')); mark.title = task.priority === 'high' ? 'Yüksek öncelik' : 'Düşük öncelik'; name.append(mark); }
        if (data.fields.includes('tags')) for (const id of task.tags) { const tag = data.tags.find(t => t.id === id); if (tag) { const chip = el('span', 'hub-chip', tag.name); chip.style.setProperty('--chip', tag.color); name.append(chip); } }
        const select = el('select', 'ht-status'), current = data.statuses.find(s => s.id === task.status); select.dataset.status = task.id; select.disabled = !task.can.status;
        select.setAttribute('aria-label', task.name + ' durumu'); select.style.setProperty('--c', current?.color || 'var(--border-color)');
        for (const s of [{id:'', name:'Durum yok'}, ...data.statuses]) select.add(new Option(s.name, s.id, false, s.id === (task.status || '')));
        status.append(select); row.append(name, status);
    }
    function dates(row, task, span) {
        const td = el('td', 'ht-dates'), late = task.end && task.end < data.today && !outcome(task); td.rowSpan = span;
        const node = el(task.can.plan ? 'button' : 'span', late ? 'ht-late' : '', task.start || task.end ? `${short(task.start) || '…'} – ${short(task.end) || '…'}` : task.can.plan ? 'Tarih seç' : '—');
        if (task.can.plan) { node.type = 'button'; node.dataset.edit = task.id; node.dataset.focus = 'start'; }
        if (late) node.title = 'Bitiş tarihi geçti';
        td.append(node); row.append(td);
    }
    function taskRows(body, task) {
        const cols = data.columns.map((_, i) => i), list = roles(), row = () => { const tr = el('tr', 'ht-task' + (outcome(task) ? ' ht-closed' : '')); tr.dataset.row = task.id; body.append(tr); return tr; };
        if (data.layout === 'rows') {
            list.forEach((role, k) => {
                const tr = row(); if (!k) lead(tr, task, list.length);
                personButton(tr.appendChild(el('td', 'ht-people-cell')), task, role, list.length > 1); if (!k) dates(tr, task, list.length);
                total(tr.appendChild(el('td', 'ht-total')), task, [role]);
                for (const i of cols) slot(tr.appendChild(el('td', columnClass(task, i, role))), task, role, i, view.measure);
                if (k < list.length - 1) tr.classList.add('ht-pair');
            });
            return;
        }
        const tr = row(); lead(tr, task, 1);
        const people = tr.appendChild(el('td', 'ht-people-cell')); for (const role of list) personButton(people, task, role, list.length > 1);
        dates(tr, task, 1); total(tr.appendChild(el('td', 'ht-total')), task, list);
        if (data.layout === 'split') {
            for (const i of cols) { const td = tr.appendChild(el('td', columnClass(task, i) + ' ht-split')); for (const role of list) { const half = el('div', task.hours[role].budget[i] && overloaded(task, role, i) ? 'ht-over' : ''); slot(half, task, role, i, view.measure); td.append(half); } }
            return;
        }
        for (const i of cols) {
            const sum = key => list.reduce((s, role) => s + task.hours[role][key][i], 0), budget = sum('budget'), actual = sum('actual'), td = tr.appendChild(el('td', columnClass(task, i)));
            td.append(el('span', 'ht-text' + (view.measure === 'compare' && actual > budget ? ' ht-more' : ''), view.measure === 'compare' ? (budget || actual ? `${formatHours(actual)} / ${formatHours(budget)}` : '') : num(view.measure === 'budget' ? budget : actual)));
        }
        if (!expanded.has(task.id)) return;
        for (const role of list) for (const measure of data.fields.includes('actual') ? ['budget','actual'] : ['budget']) {
            const line = row(); line.classList.add('ht-detail');
            const label = line.appendChild(el('td', 'ht-name ht-detail-label', `${ROLE[role]}${person(task[role]) ? ' · ' + person(task[role]).name : ''} · ${measure === 'budget' ? 'Budget' : 'Actual'}`)); label.colSpan = 4;
            line.append(el('td', 'ht-total', num(task.hours[role].sum[measure === 'budget' ? 0 : 1])));
            for (const i of cols) slot(line.appendChild(el('td', columnClass(task, i, measure === 'budget' && role))), task, role, i, measure);
        }
    }
    function build() {
        const table = el('table', `ht-table ht-as-${data.layout}`), columns = table.appendChild(el('colgroup'));
        for (const width of [230, 122, 160, 104, 88, ...data.columns.map(() => view.measure === 'compare' ? 62 : 54)]) columns.append(Object.assign(el('col'), {style:`width:${width}px`}));
        const head = table.createTHead(), top = head.insertRow(), sub = head.insertRow();
        for (const [text, cls] of [['Görev','ht-name'],['Status','ht-status-cell'],[data.fields.includes('reviewer') ? 'Kişiler' : 'Preparer','ht-people-cell'],['Tarih','ht-dates'],[{budget:'Budget', actual:'Actual', compare:'Actual / Budget'}[view.measure],'ht-total']]) { const th = el('th', cls, text); th.rowSpan = 2; th.scope = 'col'; top.append(th); }
        data.columns.forEach((column, i) => {
            if (!i || data.columns[i - 1].top !== column.top) { const th = el('th', 'ht-month', column.top); th.colSpan = data.columns.filter((c, k) => k >= i && c.top === column.top).length; th.scope = 'colgroup'; top.append(th); }
            const th = el('th', 'ht-cell' + (column.now ? ' ht-now' : '')); th.scope = 'col'; if (column.sub) th.append(el('small', '', column.sub)); th.append(el('span', '', column.label)); if (column.now) th.setAttribute('aria-current','date'); sub.append(th);
        });
        for (const [engagement, tasks] of shown()) table.append(engagementBody(engagement, tasks));
        return table;
    }
    function engagementBody(engagement, tasks) {
        const body = el('tbody'), row = body.insertRow(), title = el('td', 'ht-name'), closed = view.folded.includes(engagement.id); row.className = 'ht-eng'; title.colSpan = 4;
        const toggle = el('button', 'ht-toggle'); toggle.type = 'button'; toggle.dataset.fold = engagement.id; toggle.setAttribute('aria-expanded', String(!closed)); toggle.setAttribute('aria-label', engagement.name + ' görevleri'); toggle.append(el('i', 'fas ' + (closed ? 'fa-chevron-right' : 'fa-chevron-down')));
        title.append(toggle, el('strong', '', engagement.name), el('small', '', [engagement.client, tasks.length + ' görev', engagement.planners.length ? 'Planner: ' + engagement.planners.join(', ') : 'Planner yok'].filter(Boolean).join(' · '))); row.append(title);
        const list = roles(), sum = (key, i) => tasks.reduce((s, t) => outcome(t) === 'cancelled' ? s : s + list.reduce((u, role) => u + t.hours[role][key][i], 0), 0);
        const all = k => tasks.reduce((s, t) => outcome(t) === 'cancelled' ? s : s + list.reduce((u, role) => u + t.hours[role].sum[k], 0), 0);
        const text = (budget, actual) => view.measure === 'compare' ? (budget || actual ? `${formatHours(actual)} / ${formatHours(budget)}` : '') : num(Math.round((view.measure === 'budget' ? budget : actual) * 100) / 100);
        row.append(el('td', 'ht-total', text(all(0), all(1)))); data.columns.forEach((c, i) => row.append(el('td', columnClass(null, i), text(sum('budget', i), sum('actual', i)))));
        if (closed) return body;
        for (const task of tasks) taskRows(body, task);
        if (engagement.plan) {
            const add = body.insertRow(); add.className = 'ht-add'; const td = el('td', 'ht-name'); td.colSpan = 5 + data.columns.length;
            const input = el('input'); input.placeholder = '+ Görev adı yaz, Enter’a bas'; input.maxLength = 200; input.dataset.add = engagement.id; input.setAttribute('aria-label', engagement.name + ' için yeni görev'); td.append(input); add.append(td);
        }
        return body;
    }
    // What the numbers of one engagement depend on: its tasks and how loaded their people are.
    const contentOf = ([engagement, tasks]) => JSON.stringify([tasks, tasks.flatMap(t => [data.load[t.preparer], data.load[t.reviewer]])]);
    let contents = [];
    function draw() {
        const left = host.scrollLeft, topScroll = host.scrollTop;
        byId('ht-new').hidden = !data.engagements.some(e => e.plan);
        byId('ht-measure').hidden = !data.fields.includes('actual'); if (byId('ht-measure').hidden) view.measure = 'budget';
        document.querySelectorAll('[data-scale]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.scale === view.scale)));
        document.querySelectorAll('[data-measure].ht-pressable, #ht-measure button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.measure === view.measure)));
        const sub = byId('ht-sub'); sub.hidden = !data.subs.length; sub.replaceChildren(new Option('Bütün subhub’lar', ''), ...data.subs.map(s => new Option(s.name, s.id))); sub.value = data.subs.some(s => String(s.id) === view.sub) ? view.sub : ''; view.sub = sub.value;
        byId('ht-mine').checked = view.mine; byId('ht-open').checked = view.open;
        const rows = shown();
        if (!data.engagements.length) {
            const empty = el('p', 'staff-empty', 'Bu grupta henüz engagement yok. '); if (data.manage) { const link = el('a', '', 'Kurulumdan ekle'); link.href = page.dataset.settings; empty.append(link); } host.replaceChildren(empty);
        } else if (!rows.length) host.replaceChildren(el('p', 'staff-empty', 'Filtrelere uygun görev yok.'));
        else host.replaceChildren(build());
        host.scrollLeft = left; host.scrollTop = topScroll; drawn = shape(); contents = rows.map(contentOf);
        if (!columnsShown) columnsShown = true;
    }
    // After a save: same rows and columns, so only the numbers change and a cell being typed in stays untouched.
    function patch() {
        const live = host.querySelector('table');
        if (!live || drawn !== shape()) { redrawKeepingFocus(); return; }
        const list = shown(), now = list.map(contentOf);
        list.forEach(([engagement, tasks], i) => { if (now[i] !== contents[i]) patchBody(live.tBodies[i], engagementBody(engagement, tasks)); });
        contents = now;
    }
    function patchBody(body, next) {
        const fresh = [...next.rows];
        [...body.rows].forEach((row, r) => [...row.cells].forEach((cell, c) => {
            const other = fresh[r].cells[c], inputs = cell.querySelectorAll('.ht-in'), values = other.querySelectorAll('.ht-in');
            cell.className = other.className; cell.title = other.title;
            if (inputs.length && inputs.length === values.length) inputs.forEach((input, i) => {
                input.dataset.saved = values[i].dataset.saved; input.placeholder = values[i].placeholder; if (input.parentElement !== cell) input.parentElement.className = values[i].parentElement.className;
                if (input !== document.activeElement && !dirty.has(input)) input.value = values[i].value; else if (input === document.activeElement && !dirty.has(input) && !input.dataset.typed) { input.value = values[i].value; input.select(); }
            });
            else if (!cell.contains(document.activeElement)) cell.replaceChildren(...other.childNodes);
        }));
    }
    const keyOf = node => node?.dataset ? ['task','role','col','measure','status','add','who','edit','expand','fold'].filter(k => k in node.dataset).map(k => `[data-${k}="${node.dataset[k]}"]`).join('') : '';
    function redrawKeepingFocus() {
        const key = host.contains(document.activeElement) ? keyOf(document.activeElement) : '';
        draw(); if (key) host.querySelector(key)?.focus({preventScroll:true});
    }
    let requested = 0;
    async function refresh(full = false) {
        const mine = ++requested;
        try { const fresh = await fetchTable(); if (mine !== requested) return; data = fresh; view.start = data.start; if (full) redrawKeepingFocus(); else patch(); showLoad(); }
        catch (err) { fail(err); }
    }
    // Saves run one after another; the table is read again when the last one is done.
    let queue = Promise.resolve(), waiting = 0;
    function save(work) {
        waiting++;
        const result = queue.then(work); queue = result.catch(() => {});
        return result.finally(() => { if (!--waiting) return refresh(); });
    }

    // ============ HOURS ============
    let picked = [], undoCard = null;
    const sameLine = (a, b) => ['task','role','measure'].every(k => a.dataset[k] === b.dataset[k]);
    const line = input => [...host.querySelectorAll(`.ht-in[data-task="${input.dataset.task}"][data-role="${input.dataset.role}"][data-measure="${input.dataset.measure}"]`)].sort((a, b) => a.dataset.col - b.dataset.col);
    function pick(list) { picked.forEach(i => i.classList.remove('ht-picked')); picked = list; if (list.length > 1) list.forEach(i => i.classList.add('ht-picked')); }
    function pickTo(end) { const from = picked.anchor || picked[0]; if (!from || !sameLine(from, end)) return; const all = line(from), [a, b] = [all.indexOf(from), all.indexOf(end)].sort((x, y) => x - y); const list = all.slice(a, b + 1); list.anchor = from; pick(list); }
    function parse(text) { const value = text.trim() === '' ? 0 : Number(text.trim().replace(',', '.')); return Number.isFinite(value) && value >= 0 && value <= (view.scale === 'day' ? 24 : 120) ? Math.round(value * 100) / 100 : null; }
    function offerUndo(task, role, measure, before, count) {
        undoCard?.remove(); if (!before.length) return;
        const bar = el('div', 'booking-undo'), button = el('button', 'btn btn-outline btn-sm', 'Geri al'); button.type = 'button';
        bar.append(el('span', '', count > 1 ? `${count} hücre kaydedildi.` : 'Kaydedildi.'), button); const card = undoCard = toastStack.add(bar, 20000);
        button.addEventListener('click', () => { card.remove(); save(() => api(`${base}/task/${task}/hours`, {role, measure, scale:'day', cells:before})).then(() => showToast('Geri alındı.'), fail); });
    }
    function write(cells) {
        // cells: [[input, hours]] of one line
        const {task, role, measure} = cells[0][0].dataset;
        for (const [input, hours] of cells) { input.value = num(hours); delete input.dataset.typed; dirty.add(input); }
        save(() => api(`${base}/task/${task}/hours`, {role, measure, scale:view.scale, cells:cells.map(([input, hours]) => ({start:data.columns[input.dataset.col].start, hours}))}))
            .then(({before}) => offerUndo(task, role, measure, before, cells.length), err => { fail(err); for (const [input] of cells) input.value = input.dataset.saved; })
            .finally(() => cells.forEach(([input]) => dirty.delete(input)));
        // Errors leave the old numbers; the refresh after the last save shows what is stored.
    }
    host.addEventListener('input', event => { if (event.target.matches('.ht-in')) event.target.dataset.typed = '1'; });
    host.addEventListener('change', event => {
        const input = event.target;
        if (input.matches('.ht-in')) {
            const hours = parse(input.value), targets = picked.length > 1 && picked.includes(input) ? picked : [input];
            if (hours === null) { showToast(`Saat 0 ile ${view.scale === 'day' ? 24 : 120} arasında bir sayı olmalı.`, 4000); input.value = input.dataset.saved; delete input.dataset.typed; return; }
            if (targets.length === 1 && num(hours) === input.dataset.saved) { input.value = input.dataset.saved; delete input.dataset.typed; return; }
            write([...targets].map(item => [item, hours])); pick([]);
        }
        if (input.matches('[data-status]')) {
            const task = taskOf(input.dataset.status);
            save(() => api(`${base}/task/${task.id}`, {status_id:input.value ? Number(input.value) : null})).catch(err => { fail(err); input.value = task.status || ''; });
            input.style.setProperty('--c', data.statuses.find(s => String(s.id) === input.value)?.color || 'var(--border-color)');
        }
    });
    host.addEventListener('keydown', event => {
        const input = event.target;
        if (input.matches('[data-add]') && event.key === 'Enter' && input.value.trim()) {
            const name = input.value; input.value = '';
            save(() => api(base + '/tasks', {engagement_id:Number(input.dataset.add), name})).catch(err => { fail(err); input.value = name; }); return;
        }
        if (!input.matches('.ht-in')) return;
        if (event.key === 'Escape') { input.value = input.dataset.saved; delete input.dataset.typed; pick([]); input.select(); return; }
        const step = {ArrowLeft:-1, ArrowRight:1}[event.key], up = {ArrowUp:-1, ArrowDown:1, Enter:event.shiftKey ? -1 : 1}[event.key];
        if (step) {
            const whole = input.selectionStart === 0 && input.selectionEnd === input.value.length, edge = step < 0 ? input.selectionEnd === 0 : input.selectionStart === input.value.length;
            if (event.shiftKey) { const all = line(input), end = picked.length > 1 ? (picked[0] === input ? picked.at(-1) : picked[0]) : input, to = all[all.indexOf(end) + step]; if (!to) return; event.preventDefault(); if (!picked.length) { picked = [input]; } picked.anchor = input; pickTo(to); return; }
            if (!whole && !edge) return;
            const all = line(input), next = all[all.indexOf(input) + step]; if (next) { event.preventDefault(); next.focus(); }
        }
        if (up) { event.preventDefault(); const all = [...host.querySelectorAll(`.ht-in[data-col="${input.dataset.col}"]`)], next = all[all.indexOf(input) + up]; if (event.key === 'Enter' && input.dataset.typed) input.dispatchEvent(new Event('change', {bubbles:true})); if (next) next.focus(); else input.blur(); }
        if (event.key === 'Delete' && picked.length > 1) { event.preventDefault(); write(picked.map(item => [item, 0])); pick([]); }
    });
    host.addEventListener('paste', event => {
        const input = event.target, text = event.clipboardData?.getData('text') || ''; if (!input.matches('.ht-in') || !/[\t\n]/.test(text.trim())) return;
        event.preventDefault();
        const rows = text.replace(/\r/g, '').replace(/\n$/, '').split('\n').map(r => r.split('\t').map(parse)), below = [...host.querySelectorAll(`.ht-in[data-col="${input.dataset.col}"]`)], from = below.indexOf(input);
        if (rows.flat().includes(null)) { showToast('Yapıştırılan alanda saat olmayan bir değer var.', 5000); return; }
        rows.forEach((values, r) => { const first = below[from + r]; if (!first) return; const cells = line(first), start = cells.indexOf(first); const list = values.map((hours, c) => [cells[start + c], hours]).filter(([cell]) => cell); if (list.length) write(list); });
    });
    // Dragging over cells of one line selects them; the next number goes into all of them.
    let dragging = null;
    host.addEventListener('pointerdown', event => { const input = event.target.closest('.ht-in'); if (!input || event.button) return; if (event.shiftKey && picked.length) { event.preventDefault(); pickTo(input); return; } const list = [input]; list.anchor = input; pick(list); dragging = input; });
    host.addEventListener('pointerover', event => { if (!dragging || !(event.buttons & 1)) return; const input = event.target.closest('.ht-in'); if (input && input !== dragging) { pickTo(input); getSelection()?.removeAllRanges(); } });
    window.addEventListener('pointerup', () => { if (dragging && picked.length > 1) { dragging.focus(); dragging.select(); } dragging = null; });
    host.addEventListener('focusin', event => {
        const input = event.target; if (!input.matches('.ht-in')) return;
        if (!picked.includes(input)) { const list = [input]; list.anchor = input; pick(list); }
        if (!dragging) input.select(); lastColumn = Number(input.dataset.col); showLoad(input);
    });

    // ============ LOAD ============
    const level = (hours, cap) => !cap ? '' : hours > cap ? 'red' : hours >= cap * .85 ? 'yellow' : 'green';
    function meter(hours, cap, label) { const bar = el('span', 'ht-meter ht-' + level(hours, cap)); bar.title = `${label}: ${formatHours(hours)} / ${formatHours(cap)} sa`; const fill = el('i'); fill.style.width = Math.min(100, cap ? 100 * hours / cap : 0) + '%'; bar.append(fill); return bar; }
    const round = value => Math.round(value * 100) / 100;
    function showLoad(input = document.activeElement) {
        if (!input?.matches?.('.ht-in') || !data) return;
        const task = taskOf(input.dataset.task), i = Number(input.dataset.col), column = data.columns[i], box = byId('ht-load'), who = task && person(task[input.dataset.role]); if (!task || !column) return;
        const when = view.scale === 'day' ? `${column.sub} ${column.label}` : `${column.label} haftası`;
        if (!who) { box.replaceChildren(el('span', 'text-muted', `${ROLE[input.dataset.role]} seçilmemiş. Kişi seçince ${when} yoğunluğu burada görünür.`)); return; }
        const [here, others, plan] = data.load[who.id]?.[i] || [0, 0, 0], cap = data.capacity[i];
        const job = round(data.tasks.reduce((s, t) => t.engagement !== task.engagement || outcome(t) === 'cancelled' ? s : s + roles().reduce((u, role) => u + (t[role] === who.id ? t.hours[role].budget[i] : 0), 0), 0)), booked = data.booked[`${who.id}:${task.engagement}`]?.[i] || 0;
        const parts = [el('strong', '', who.name), el('span', '', when), meter(here + others, cap, 'Hub'), el('span', '', `Hub ${formatHours(round(here + others))} / ${formatHours(cap)} sa${others ? ` (bu grup ${formatHours(here)}, diğer gruplar ${formatHours(others)})` : ''}`), meter(plan, cap, 'Plan'), el('span', '', `Plan ${formatHours(plan)} sa`)];
        const note = el('span', job > booked ? 'ht-gap' : 'text-muted', booked ? `Bu işte booking ${formatHours(booked)}, görev ${formatHours(job)} sa` : job ? `Bu işte ${formatHours(job)} sa görev var, planda booking yok` : 'Bu işte booking yok'); parts.push(note);
        box.replaceChildren(...parts);
    }

    // ============ PERSON PICKER ============
    const picker = byId('ht-picker'), search = byId('ht-picker-search'), period = byId('ht-picker-period'), people = byId('ht-picker-list');
    let choose = null, anchor = null, loads = null, loadToken = 0;
    function closePicker(focus = false) { if (picker.style.display !== 'block') return; picker.style.display = 'none'; choose = null; if (focus) anchor?.focus({preventScroll:true}); }
    function listPeople() {
        const words = fold(search.value).split(/\s+/).filter(Boolean), {current, engagement} = choose, subs = data.engagements.find(e => e.id === engagement)?.subs || [], near = m => m.subs.some(id => subs.includes(id));
        const hub = m => loads ? round(loads.load[m.id]?.[0] + loads.load[m.id]?.[1]) : 0, plan = m => loads ? loads.load[m.id]?.[2] || 0 : 0;
        const found = data.members.filter(m => (m.active || m.id === current) && words.every(word => fold(m.name + ' ' + m.title).includes(word))).sort((a, b) => near(b) - near(a) || hub(a) - hub(b) || plan(a) - plan(b));
        const row = (m, inside) => { const b = el('button', 'ht-option'); b.type = 'button'; b.setAttribute('aria-pressed', String((m?.id ?? null) === current)); b.append(...inside); b.addEventListener('click', () => { const done = choose.done; closePicker(true); done(m?.id ?? null); }); return b; };
        people.replaceChildren(...(words.length ? [] : [row(null, [el('span', 'text-muted', 'Boş bırak')])]), ...found.slice(0, 60).map(m => row(m, [el('strong', '', m.name), el('small', '', [m.title, near(m) && data.subs.filter(s => m.subs.includes(s.id) && subs.includes(s.id)).map(s => s.name).join(', ')].filter(Boolean).join(' · ')),
            ...(loads ? [meter(hub(m), loads.capacity, 'Hub'), el('em', '', `Hub ${formatHours(hub(m))} · Plan ${formatHours(plan(m))} / ${formatHours(loads.capacity)} sa`)] : [])])));
        if (!found.length) people.append(el('p', 'text-muted', 'Uygun üye yok.')); else if (found.length > 60) people.append(el('small', 'text-muted', `${found.length - 60} kişi daha var, yazarak daralt.`));
    }
    async function readLoads() {
        const [from, to] = period.value.split('|'), mine = ++loadToken;
        try { const result = await api(base + '/load?' + new URLSearchParams({from, to})); if (mine === loadToken && choose) { loads = result; listPeople(); positionCellPopup(picker, anchor); } } catch (err) { fail(err); }
    }
    // Shows how busy each member is in the task's own dates, or in a week or day chosen here.
    function openPicker(button, {role, current, engagement, start, end, done}) {
        anchor = button; loads = null; choose = {current, engagement, done}; (button.closest('dialog') || document.body).append(picker);
        byId('ht-picker-title').textContent = ROLE[role] + ' seç'; search.value = ''; period.replaceChildren();
        if (start && end && start <= end) period.add(new Option(`Görevin tarihleri (${short(start)} – ${short(end)})`, `${start}|${end}`));
        data.columns.forEach((c, i) => period.add(new Option(view.scale === 'day' ? `${c.sub} ${c.label}` : `${c.label} haftası`, `${c.start}|${c.end}`, false, false)));
        if (!(start && end && start <= end)) period.selectedIndex = lastColumn ?? Math.max(0, data.columns.findIndex(c => c.now));
        listPeople(); positionCellPopup(picker, button); search.focus({preventScroll:true}); readLoads();
    }
    period.addEventListener('change', readLoads); search.addEventListener('input', listPeople);
    search.addEventListener('keydown', event => { if (event.key === 'Enter') { event.preventDefault(); [...people.querySelectorAll('.ht-option')].find(b => b.querySelector('strong'))?.click(); } if (event.key === 'ArrowDown') { event.preventDefault(); people.querySelector('button')?.focus(); } });
    picker.addEventListener('keydown', event => { if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); closePicker(true); } if (['ArrowDown','ArrowUp'].includes(event.key) && event.target.matches('.ht-option')) { event.preventDefault(); (event.key === 'ArrowDown' ? event.target.nextElementSibling : event.target.previousElementSibling || search)?.focus(); } });
    picker.querySelector('[data-close]').addEventListener('click', () => closePicker(true));
    document.addEventListener('pointerdown', event => { if (!picker.contains(event.target) && !anchor?.contains(event.target)) closePicker(); });

    // ============ TASK FORM ============
    const dialog = byId('ht-dialog'), form = dialog.querySelector('form'), error = dialog.querySelector('.hub-error');
    let editing = null, draft = {};
    const field = name => form.elements[name];
    function paintPeople() { for (const role of ['preparer','reviewer']) { const who = person(draft[role]); form.querySelector(`[data-pick="${role}"]`).textContent = who ? who.name : 'Seçilmedi'; } }
    function openTask(task, engagement = null, focus = 'name') {
        editing = task; const plan = task ? task.can.plan : true, choices = data.engagements.filter(e => task ? e.id === task.engagement : e.plan); draft = {preparer:task?.preparer ?? null, reviewer:task?.reviewer ?? null};
        form.reset(); error.textContent = ''; byId('ht-dialog-title').textContent = task ? 'Görev' : 'Yeni görev';
        field('engagement_id').replaceChildren(...choices.map(e => new Option(e.name, e.id))); if (engagement) field('engagement_id').value = engagement;
        field('status_id').replaceChildren(new Option('Durum yok', ''), ...data.statuses.map(s => new Option(s.name, s.id))); field('status_id').value = task ? task.status || '' : data.statuses.find(s => !s.outcome)?.id || '';
        for (const key of ['name','start','end','priority','note']) field(key).value = task?.[key] || '';
        for (const role of ['preparer','reviewer']) field(role + '_budget').value = task?.[role + '_budget'] || '';
        form.querySelector('[data-role-row=reviewer]').hidden = !data.fields.includes('reviewer');
        form.querySelectorAll('[data-extra]').forEach(part => { part.hidden = !data.fields.includes(part.dataset.extra) || part.dataset.extra === 'tags' && !data.tags.length; });
        byId('ht-tags').replaceChildren(...data.tags.map(t => { const label = el('label', 'hub-chip'), box = el('input'); box.type = 'checkbox'; box.name = 'tag'; box.value = t.id; box.checked = task?.tags.includes(t.id) || false; label.style.setProperty('--chip', t.color); label.append(box, ' ' + t.name); return label; }));
        field('spread').checked = !task; form.querySelector('.ht-spread span:last-child').textContent = task ? 'Kaydederken budget’ı tarihlere yeniden eşit dağıt (yazılmış budget saatlerinin yerine geçer)' : 'Budget’ı başlangıç ve bitiş arasındaki iş günlerine eşit dağıt';
        for (const control of form.elements) if (!control.hasAttribute('data-close')) control.disabled = !plan; field('engagement_id').disabled = Boolean(task) || !plan; field('status_id').disabled = task ? !task.can.status : false;
        form.querySelector('.ht-spread').hidden = !plan; byId('ht-delete').hidden = !task || !plan; form.querySelector('[type=submit]').hidden = !plan && !task?.can.status; form.querySelector('[type=submit]').disabled = false;
        paintPeople(); dialog.showModal(); (field(focus)?.disabled ? form.querySelector('[data-close]') : field(focus)).focus();
    }
    form.addEventListener('click', event => {
        const button = event.target.closest('[data-pick]'); if (!button) return; const role = button.dataset.pick;
        openPicker(button, {role, current:draft[role], engagement:Number(field('engagement_id').value), start:field('start').value, end:field('end').value, done:id => { draft[role] = id; paintPeople(); }});
    });
    dialog.addEventListener('close', () => { closePicker(); document.body.append(picker); });
    dialog.addEventListener('click', event => { if (event.target.closest('[data-close]') && !picker.contains(event.target)) dialog.close(); });
    form.addEventListener('submit', async event => {
        event.preventDefault(); const plan = editing ? editing.can.plan : true, value = {}; error.textContent = '';
        if (plan) {
            const number = name => Number(field(name).value || 0), wants = field('spread').checked;
            Object.assign(value, {name:field('name').value, preparer_id:draft.preparer, preparer_budget:number('preparer_budget'), start:field('start').value, end:field('end').value, note:field('note').value});
            if (data.fields.includes('reviewer')) Object.assign(value, {reviewer_id:draft.reviewer, reviewer_budget:number('reviewer_budget')});
            if (data.fields.includes('priority')) value.priority = field('priority').value;
            if (data.fields.includes('tags')) value.tags = [...form.querySelectorAll('[name=tag]:checked')].map(box => Number(box.value));
            if (!editing) value.engagement_id = Number(field('engagement_id').value);
            // A new task without dates or budget is fine; there is just nothing to spread yet.
            if (wants && (editing || value.start && value.end && (value.preparer_budget || value.reviewer_budget))) value.spread = true;
        }
        const status = field('status_id').value ? Number(field('status_id').value) : null; if (!editing || status !== editing.status) value.status_id = status;
        const button = form.querySelector('[type=submit]'); button.disabled = true;
        try { await save(() => api(editing ? `${base}/task/${editing.id}` : base + '/tasks', value)); dialog.close(); showToast(editing ? 'Görev kaydedildi.' : 'Görev eklendi.'); }
        catch (err) { error.textContent = err.message; } finally { button.disabled = false; }
    });
    byId('ht-delete').addEventListener('click', async () => { try { await save(() => remove('/task/' + editing.id)); dialog.close(); showToast('Görev silindi.'); } catch (err) { error.textContent = err.message; } });

    // ============ TOOLBAR ============
    host.addEventListener('click', event => {
        const node = event.target.closest('[data-edit],[data-who],[data-fold],[data-expand]'); if (!node) return;
        if (node.dataset.edit) openTask(taskOf(node.dataset.edit), null, node.dataset.focus);
        if (node.dataset.who) { const task = taskOf(node.dataset.task), role = node.dataset.who; openPicker(node, {role, current:task[role], engagement:task.engagement, start:task.start, end:task.end, done:id => { if (id !== task[role]) save(() => api(`${base}/task/${task.id}`, {[role + '_id']:id})).catch(fail); }}); }
        if (node.dataset.fold) { const id = Number(node.dataset.fold); view.folded = view.folded.includes(id) ? view.folded.filter(x => x !== id) : [...view.folded, id]; remember(); redrawKeepingFocus(); }
        if (node.dataset.expand) { const id = Number(node.dataset.expand); if (!expanded.delete(id)) expanded.add(id); redrawKeepingFocus(); }
    });
    byId('ht-new').addEventListener('click', () => openTask(null));
    document.querySelectorAll('.ht-seg [data-scale]').forEach(b => b.addEventListener('click', () => { if (view.scale === b.dataset.scale) return; view.scale = b.dataset.scale; lastColumn = null; if (data.columns.some(c => c.now)) view.start = data.today; remember(); refresh(true); }));
    document.querySelectorAll('#ht-measure button').forEach(b => b.addEventListener('click', () => { view.measure = b.dataset.measure; remember(); draw(); }));
    const go = start => { view.start = start; lastColumn = null; refresh(true); };
    byId('ht-prev').addEventListener('click', () => go(data.previous)); byId('ht-next').addEventListener('click', () => go(data.next)); byId('ht-today').addEventListener('click', () => go(''));
    byId('ht-search').addEventListener('input', event => { view.query = event.target.value; draw(); });
    byId('ht-sub').addEventListener('change', event => { view.sub = event.target.value; remember(); draw(); });
    byId('ht-mine').addEventListener('change', event => { view.mine = event.target.checked; remember(); draw(); });
    byId('ht-open').addEventListener('change', event => { view.open = event.target.checked; remember(); draw(); });
    refresh(true);
});
