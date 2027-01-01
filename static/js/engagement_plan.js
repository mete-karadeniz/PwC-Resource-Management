document.addEventListener('DOMContentLoaded', () => {
    const start = byId('booking-start');

    const popup = byId('booking-start-popup'),
        search = byId('booking-start-search'),
        list = byId('booking-start-list');
    const only = byId('plan-assigned-only');
    const entries = [...document.querySelectorAll('[data-plan-engagement]')];
    const rows = [...document.querySelectorAll('[data-plan-id]')];
    const key = 'assigned-only:' + location.pathname;
    let revealed = null;
    const showPeople = byId('plan-show-people');
    const free = document.querySelector('[data-grid-scale]').value === 'free',
        scale = free ? 'week' : document.querySelector('[data-grid-scale]').value;
    const currentWeek = document.querySelector('[data-grid-scale]').dataset.currentWeek;
    const preference = 'show-people:' + location.pathname;
    const tables = [...new Set(rows.map((row) => row.closest('table')))];
    const summaries = new Map();
    let daily = readDaily(document);
    bindPlanPopover(byId('plan-settings'), byId('plan-settings-popup'));
    try {
        showPeople.checked = localStorage.getItem(preference) !== 'false';
    } catch (_) {}
    function readDaily(doc) {
        try {
            return JSON.parse(doc.getElementById('grid-daily-data')?.textContent || '{}');
        } catch (_) {
            return {};
        }
    }
    const add = (parent, tag, cls, label) => {
        const el = document.createElement(tag);
        if (cls) el.className = cls;
        if (label !== undefined) el.textContent = label;
        parent.append(el);
        return el;
    };
    const names = [
        'Ocak',
        'Şubat',
        'Mart',
        'Nisan',
        'Mayıs',
        'Haziran',
        'Temmuz',
        'Ağustos',
        'Eylül',
        'Ekim',
        'Kasım',
        'Aralık',
    ];
    function makeSummary(source, host) {
        const weeks = [...source.querySelectorAll('.week-header-row th[data-week]')].map((th) => th.dataset.week);
        const periods = [];
        weeks.forEach((w, i) => {
            const key = scale === 'year' ? w.slice(0, 4) : scale === 'month' ? w.slice(0, 7) : w;
            if (periods.at(-1)?.key !== key) periods.push({ key, indices: [i] });
            else periods.at(-1).indices.push(i);
        });
        const table = document.createElement('table');
        table.className = 'gantt-table engagement-total-grid';
        table.dataset.readOnly = '';
        table.setAttribute('aria-label', 'Engagement toplam booking saatleri');
        const thead = add(table, 'thead'),
            months = add(thead, 'tr', 'month-row');
        const showMonths = scale === 'week' || scale === 'day';
        const dateRow = showMonths ? add(thead, 'tr', 'week-header-row') : months;
        const totals = add(thead, 'tr', 'totals-row');
        const name = add(months, 'th', 'sticky-col col-engagement col-engagement-single', 'Engagement');
        name.scope = 'col';
        name.rowSpan = showMonths ? 3 : 2;
        const withStatus = !!source.querySelector('thead .col-status');
        if (withStatus) {
            const th = add(months, 'th', 'sticky-col col-status col-status-single', 'Status');
            th.scope = 'col';
            th.rowSpan = name.rowSpan;
        }
        if (showMonths)
            for (let i = 0; i < weeks.length;) {
                const key = weeks[i].slice(0, 7);
                let j = i + 1;
                while (j < weeks.length && weeks[j].startsWith(key)) j++;
                add(months, 'th', 'month-cell', names[Number(key.slice(5)) - 1] + ' ' + key.slice(0, 4)).colSpan =
                    j - i;
                i = j;
            }
        for (const period of periods) {
            const k = period.key;
            const label =
                scale === 'year'
                    ? k
                    : scale === 'month'
                      ? names[Number(k.slice(5)) - 1] + ' ' + k.slice(0, 4)
                      : gridDay(k);
            const heading = add(dateRow, 'th', showMonths ? 'week-cell' : 'month-cell', label);
            heading.scope = 'col';
            if (free) heading.dataset.week = k;
            if (scale === 'day') {
                heading.classList.add('planner-total-day');
                heading.textContent = '';
                const strip = add(heading, 'span', 'day-header-row');
                ['Pzt', 'Sal', 'Çar', 'Per', 'Cum'].forEach((d, i) => {
                    const item = add(strip, 'span', 'day-header-item');
                    add(item, 'span', 'day-name', d);
                    add(item, 'span', 'day-date', daily[k]?.days[i] || '');
                });
            }
            if (period.indices.some((i) => weeks[i] === currentWeek)) {
                heading.classList.add('planner-current-week');
                heading.setAttribute('aria-current', 'date');
                heading.title = 'Bu haftayı içerir';
            }
        }
        const sum = periods.map(() => 0),
            body = add(table, 'tbody'),
            groups = new Map();
        const sourceRows = source.querySelectorAll('tbody tr[data-plan-id]');
        for (const row of sourceRows) {
            const id = row.dataset.planId;
            if (!groups.has(id)) groups.set(id, { first: row, rows: [] });
            if (!row.hidden) groups.get(id).rows.push(row);
        }
        let used = 0;
        for (const group of groups.values()) {
            if (!group.rows.length) continue;
            used++;
            const tr = add(body, 'tr', 'gantt-row plan-block-start');
            tr.dataset.totalPlanId = group.first.dataset.planId;
            const identity = add(tr, 'th', 'sticky-col col-engagement col-engagement-single');
            identity.scope = 'row';
            const link = group.rows[0].querySelector('.eng-link');
            if (link) identity.append(link.cloneNode(true));
            if (withStatus) {
                const cell =
                    group.rows
                        .map((row) => row.querySelector(':scope > .col-status'))
                        .find(Boolean)
                        ?.cloneNode(true) || document.createElement('td');
                cell.className = 'sticky-col col-status col-status-single';
                cell.rowSpan = 1;
                tr.append(cell);
            }
            identity.dataset.exportClient = group.rows[0].querySelector('[data-plan-engagement]')?.dataset.client || '';
            const values = weeks.map(() => ({ hours: 0, missing: 0, days: [0, 0, 0, 0, 0] }));
            for (const row of group.rows) {
                [...row.querySelectorAll(':scope > .gantt-cell')].forEach((slot, i) => {
                    const bin = values[i];
                    if (!bin) return;
                    bin.hours += Number(slot.dataset.hours || 0);
                    bin.missing += Number(slot.dataset.bookingMissing || 0);
                    if (scale === 'day') {
                        const record = daily[weeks[i]]?.rows[slot.dataset.personId + ':' + slot.dataset.engagementId];
                        record?.daily.forEach((h, j) => {
                            bin.days[j] += h;
                        });
                    }
                });
            }
            periods.forEach(({ indices }, i) => {
                const td = add(tr, 'td', 'gantt-cell');
                const hours = indices.reduce((n, j) => n + values[j].hours, 0);
                sum[i] += hours;
                if (free) {
                    td.dataset.week = periods[i].key;
                    td.dataset.hours = hours;
                }
                if (scale === 'day') {
                    td.classList.add('planner-total-day');
                    const { days } = values[indices[0]],
                        left = Math.round((hours - days.reduce((a, b) => a + b, 0)) * 100) / 100;
                    const strip = add(td, 'div', 'day-cells-container');
                    days.forEach((h) =>
                        add(
                            strip,
                            'span',
                            'day-cell grid-day-read' + (h ? ' day-has-hours' : ''),
                            h ? formatHours(h) : '',
                        ),
                    );
                    if (left > 0) markBookingMissing(td, left);
                } else if (hours) {
                    td.classList.add('booked', 'planner-total-hours');
                    td.textContent = formatHours(hours);
                    td.title = formatHours(hours) + ' saat booking';
                    markBookingMissing(
                        td,
                        indices.reduce((s, j) => s + values[j].missing, 0),
                    );
                }
            });
        }
        sum.forEach((h) => add(totals, 'th', 'week-total-cell' + (h ? ' has-hours' : ''), h ? formatHours(h) : ''));
        if (!used)
            add(add(body, 'tr'), 'td', 'grid-scale-empty', 'Gösterilecek engagement yok.').colSpan =
                periods.length + (withStatus ? 2 : 1);
        const x = host.scrollLeft,
            y = host.scrollTop;
        host.replaceChildren(table);
        window.addColumnTools?.(table);
        if (free) window.freeColumns?.(table);
        host.scrollLeft = x;
        host.scrollTop = y;
    }
    function refreshTotals() {
        if (showPeople.checked) return;
        for (const source of tables) {
            if (!summaries.has(source)) {
                const host = document.createElement('div');
                host.className = 'gantt-table-container engagement-total-scroll';
                host.tabIndex = 0;
                host.setAttribute('role', 'region');
                host.setAttribute('aria-label', 'Engagement toplamları');
                source.closest('.gantt-outer').append(host);
                summaries.set(source, host);
            }
            makeSummary(source, summaries.get(source));
        }
    }
    function applyPeople() {
        document.body.classList.toggle('engagement-totals-mode', !showPeople.checked);
        setPlannerReadonly(!showPeople.checked);
        refreshTotals();
    }
    showPeople.addEventListener('change', () => {
        if (saving || assignSaving) {
            showPeople.checked = !showPeople.checked;
            showToast('Önce açık booking değişikliklerini bitir.');
            return;
        }
        if (afterDays(() => showPeople.dispatchEvent(new Event('change')))) return;
        closeCellPopup();
        closeAssign();
        try {
            localStorage.setItem(preference, String(showPeople.checked));
        } catch (_) {}
        applyPeople();
    });
    window.refreshEngagementTotals = (doc) => {
        daily = readDaily(doc);
        refreshTotals();
    };
    // An engagement in several units is listed once per unit, so blocks are identified by unit and engagement.
    const blockKey = (el) => el.dataset.planKey || el.dataset.planEngagement || el.dataset.planId;
    const catalog = new Map(entries.map((e) => [blockKey(e), e]));
    const groups = new Map();
    for (const row of rows) {
        const id = blockKey(row);
        if (!groups.has(id)) groups.set(id, { rows: [], cell: catalog.get(id)?.closest('.engagement-cell') });
        groups.get(id).rows.push(row);
    }
    for (const group of groups.values())
        group.status = group.rows.map((row) => row.querySelector(':scope > .col-status')).find(Boolean);
    const fields = new Map(
        [...byId('eng-filter-popup').querySelectorAll('[data-eng-filter]')].map((node) => [
            node.dataset.engFilter,
            node,
        ]),
    );
    const normalize = (value) =>
        String(value || '')
            .trim()
            .toLocaleLowerCase('tr-TR');
    const field = (node) => node.querySelector('input,select');
    const multipicks = {
        name: planOptions(entries.map((x) => [x.dataset.planEngagement, x.dataset.name])),
        person: planOptions(
            rows.map((row) => [row.querySelector('[data-person-id]')?.dataset.personId, row.dataset.planPerson]),
        ),
        title: planOptions(rows.map((row) => [row.dataset.planTitle, row.dataset.planTitle])),
    };
    const statusCell = (list) => list.map((row) => row.querySelector(':scope > .col-status')).find(Boolean),
        statusOf = (group) => group.status?.dataset.exportText || 'Status yok',
        statusChoices = () => planOptions([...groups.values()].map((group) => [statusOf(group), statusOf(group)]));
    if (fields.has('status')) multipicks.status = statusChoices();
    for (const [k, choices] of Object.entries(multipicks)) {
        const node = fields.get(k),
            input = field(node);
        mountPlanMulti(input, choices, node.dataset.label);
    }
    window.refreshStatusFilter = () => {
        multipicks.status.splice(0, multipicks.status.length, ...statusChoices());
        filter();
    };
    // Someone was added, replaced or undone: point the filters at the new rows of those engagements.
    window.replacePlanRows = (pairs) => {
        for (const [old, next] of pairs) {
            const id = blockKey(next.querySelector('[data-plan-id]')),
                entry = next.querySelector('[data-plan-engagement]'),
                fresh = [...next.querySelectorAll('[data-plan-id]')];
            rows.splice(
                rows.findIndex((row) => blockKey(row) === id),
                groups.get(id).rows.length,
                ...fresh,
            );
            entries.splice(entries.indexOf(catalog.get(id)), 1, entry);
            catalog.set(id, entry);
            groups.set(id, { rows: fresh, cell: entry.closest('.engagement-cell'), status: statusCell(fresh) });
        }
        multipicks.person.splice(
            0,
            multipicks.person.length,
            ...planOptions(
                rows.map((row) => [row.querySelector('[data-person-id]')?.dataset.personId, row.dataset.planPerson]),
            ),
        );
        if (multipicks.status) multipicks.status.splice(0, multipicks.status.length, ...statusChoices());
        window.syncReplaceTriggers?.();
        filter();
        window.planColumns?.refresh(pairs.flatMap(([, next]) => [...next.rows]));
    };
    // Sorting by a heading (plan_columns.js). Without a comparer the usual order comes back.
    const usual = new Map([...groups.keys()].map((id, i) => [id, i]));
    window.orderPlanRows = (blocks, people) => {
        for (const group of groups.values()) {
            group.usual ||= [...group.rows];
            group.rows = people ? [...group.usual].sort(people) : [...group.usual];
            group.rows[0].parentElement.append(...group.rows);
        }
        const order = [...groups].sort(
            ([a, one], [b, two]) =>
                (blocks && blocks(one.cell.parentElement, two.cell.parentElement)) || usual.get(a) - usual.get(b),
        );
        for (const [, group] of order) {
            const body = group.rows[0].parentElement;
            body.parentElement.append(body);
        }
        filter();
    };
    const matchesChoice = (key, value) => {
        const selected = planSelection(field(fields.get(key)));
        return !selected.length || selected.includes(value);
    };
    function filter() {
        const v = Object.fromEntries([...fields].map(([k, node]) => [k, normalize(field(node).value)]));
        const count = [...fields].filter(([k, node]) =>
            Object.hasOwn(multipicks, k) ? planSelection(field(node)).length : normalize(field(node).value),
        ).length;
        for (const node of fields.values()) field(node).syncPlanMulti?.();
        const badge = byId('eng-filter-count');
        badge.hidden = !count;
        badge.textContent = count;
        for (const [id, group] of groups) {
            const e = catalog.get(id)?.dataset || {};
            const matches =
                matchesChoice('name', e.planEngagement) &&
                (!v.client || normalize(e.client).includes(v.client)) &&
                (!v.unit || normalize(e.unit) === v.unit) &&
                (!multipicks.status || matchesChoice('status', statusOf(group)));
            const visible = [];
            for (const row of group.rows) {
                const show =
                    id === revealed ||
                    (matches &&
                        (!only.checked || row.dataset.planAssigned === '1') &&
                        matchesChoice('person', row.querySelector('[data-person-id]')?.dataset.personId) &&
                        matchesChoice('title', row.dataset.planTitle));
                if (row.hidden === show) row.hidden = !show;
                row.classList.remove('plan-block-start');
                if (show) visible.push(row);
            }
            const first = visible[0] || group.rows[0];
            if (group.cell) {
                if (group.cell.parentElement !== first) first.prepend(group.cell);
                group.cell.rowSpan = Math.max(1, visible.length);
            }
            if (group.status) {
                if (group.status.parentElement !== first) group.cell.after(group.status);
                group.status.rowSpan = Math.max(1, visible.length);
            }
            first.classList.add('plan-block-start');
        }
        tables.forEach(syncPlanChunks);
        tables.forEach((table) => window.planColumns?.syncBlocks(table));
        window.syncPlanScaleRows?.();
        refreshTotals();
    }
    function setupFilters() {
        bindPlanPopover(byId('eng-filter-toggle'), byId('eng-filter-popup'));
        const host = byId('eng-filter-pins'),
            plus = byId('eng-filter-plus'),
            options = byId('eng-pin-options');
        const picker = bindPlanPopover(plus, byId('eng-pin-popup')),
            storage = 'planner.engagement.filterPins:' + location.pathname;
        let pins = [];
        try {
            const saved = JSON.parse(localStorage.getItem(storage));
            if (Array.isArray(saved)) pins = [...new Set(saved.filter((k) => fields.has(k)))].slice(0, 3);
        } catch (_) {}
        const mirrors = new Map();
        function change() {
            revealed = null;
            for (const [k, control] of mirrors) {
                control.value = field(fields.get(k)).value;
                control.syncPlanMulti?.();
            }
            filter();
        }
        function save() {
            try {
                localStorage.setItem(storage, JSON.stringify(pins));
            } catch (_) {}
            render();
        }
        function render() {
            host.replaceChildren();
            options.replaceChildren();
            mirrors.clear();
            for (const k of pins) {
                const source = fields.get(k),
                    node = source.cloneNode(true),
                    control = field(node);
                control.value = field(source).value;
                node.querySelector('[data-multi-widget]')?.remove();
                if (multipicks[k]) mountPlanMulti(control, multipicks[k], source.dataset.label);
                mirrors.set(k, control);
                for (const event of ['input', 'change'])
                    control.addEventListener(event, () => {
                        field(source).value = control.value;
                        change();
                    });
                const wrap = add(host, 'div', 'team-pin');
                wrap.append(node);
                const remove = add(wrap, 'button', 'btn btn-outline btn-sm team-pin-remove', '×');
                remove.type = 'button';
                remove.setAttribute('aria-label', source.dataset.label + ' kısayolunu kaldır');
                remove.onclick = () => {
                    pins = pins.filter((x) => x !== k);
                    save();
                    plus.focus();
                };
            }
            for (const [k, node] of fields)
                if (!pins.includes(k)) {
                    const b = add(options, 'button', 'planner-pick-option', node.dataset.label);
                    b.type = 'button';
                    b.onclick = () => {
                        if (pins.length >= 3) return;
                        picker.close();
                        pins.push(k);
                        save();
                        mirrors.get(k)?.focus();
                    };
                }
            plus.disabled = pins.length >= 3;
        }
        for (const node of fields.values())
            for (const event of ['input', 'change']) field(node).addEventListener(event, change);
        byId('eng-filter-reset').onclick = () => {
            for (const node of fields.values()) field(node).value = '';
            change();
        };
        render();
    }
    const carried = planFilters.take();
    if (carried) for (const [k, node] of fields) if (typeof carried[k] === 'string') field(node).value = carried[k];
    planFilters.track(() => Object.fromEntries([...fields].map(([k, node]) => [k, field(node).value])));
    setupFilters();
    // A group has few engagements, so those without people show there unless they are switched off.
    try {
        only.checked = (sessionStorage.getItem(key) ?? String(!appRoot)) !== 'false';
    } catch (_) {}
    applyPeople();
    filter();
    window.planColumns?.refresh();
    only.addEventListener('change', () => {
        revealed = null;
        try {
            sessionStorage.setItem(key, String(only.checked));
        } catch (_) {}
        filter();
    });
    if (!start) return;
    function close(focus = false) {
        popup.style.display = 'none';
        start.setAttribute('aria-expanded', 'false');
        if (focus) start.focus({ preventScroll: true });
    }
    function pick(entry) {
        revealed = blockKey(entry);
        filter();
        close();
        const cell = entry.closest('.engagement-cell');
        cell.scrollIntoView({ block: 'center', inline: 'nearest' });
        cell.classList.add('plan-highlight');
        setTimeout(() => cell.classList.remove('plan-highlight'), 1300);
        const target = entry.querySelector(entry.dataset.assigned === '0' ? '.assign-trigger' : '.eng-link');
        target?.focus({ preventScroll: true });
        if (entry.dataset.assigned === '0' && target) openAssign(target);
    }
    function update() {
        const q = search.value.trim().toLocaleLowerCase('tr-TR');
        list.replaceChildren();
        for (const entry of entries) {
            const { name, client, unit } = entry.dataset;
            if (!(name + ' ' + client + ' ' + unit).toLocaleLowerCase('tr-TR').includes(q)) continue;
            const option = document.createElement('button');
            option.type = 'button';
            option.className = 'planner-pick-option';
            option.textContent = [name, client, unit].filter(Boolean).join(' · ');
            option.addEventListener('click', () => pick(entry));
            list.append(option);
        }
        if (!list.childElementCount) list.textContent = 'Engagement bulunamadı.';
    }
    start.addEventListener('click', () => {
        if (!showPeople.checked) return;
        if (start.getAttribute('aria-expanded') === 'true') {
            close(true);
            return;
        }
        closeAssign();
        closeCellPopup();
        search.value = '';
        update();
        positionCellPopup(popup, start);
        start.setAttribute('aria-expanded', 'true');
        search.focus({ preventScroll: true });
    });
    search.addEventListener('input', () => {
        update();
        positionCellPopup(popup, start);
    });
    search.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') list.querySelector('button')?.click();
    });
    byId('booking-start-close').addEventListener('click', () => close(true));
    document.addEventListener('pointerdown', (e) => {
        if (!e.target.closest('#booking-start-popup, #booking-start')) close();
    });
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && start.getAttribute('aria-expanded') === 'true') close(true);
    });
    window.addEventListener('resize', () => {
        if (start.getAttribute('aria-expanded') === 'true') positionCellPopup(popup, start);
    });
});
