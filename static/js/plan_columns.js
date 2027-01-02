// Extra columns of the plan tables, and sorting by a heading. What may be shown comes from pages/columns.py. The choice
// stays in this browser, like the column widths.
(() => {
    const source = document.getElementById('plan-columns');
    if (!source) return;
    const { page, fields, titles, hours_from, hours_to } = JSON.parse(source.textContent),
        known = new Map(fields.map((field) => [field.name, field])),
        KEY = 'planner.extraColumns:' + page,
        SORT = 'planner.sort:' + page,
        MOST = 4,
        TITLE = ':is(.col-title, .col-title-single)',
        collator = new Intl.Collator('tr', { numeric: true, sensitivity: 'base' });
    const read = (key, fallback) => {
        try {
            return JSON.parse(localStorage.getItem(key)) ?? fallback;
        } catch (_) {
            return fallback;
        }
    };
    const write = (key, value) => {
        try {
            localStorage.setItem(key, JSON.stringify(value));
        } catch (_) {}
    };
    const saved = read(KEY, []);
    let shown = Array.isArray(saved) ? [...new Set(saved)].filter((name) => known.has(name)).slice(0, MOST) : [];
    // In the Engagement Planı the engagements and the people within each of them are sorted separately.
    const sorts = { block: null, row: null };
    for (const part of Object.keys(sorts)) {
        const kept = read(SORT, {})?.[part];
        if (kept && typeof kept.by === 'string' && [1, -1].includes(kept.dir)) sorts[part] = kept;
    }
    let values = null,
        loading = null,
        sorted = false;

    // ============ CELLS ============
    const style = document.createElement('style');
    document.head.append(style);
    function paintWidths() {
        const before = {
            'plan-columns-solo': 'var(--col-person-solo, 150px) + var(--col-title-solo, 132px)',
            'plan-columns':
                'var(--sticky-eng-w) + var(--status-w, 0px) + var(--sticky-person-w) + var(--sticky-title-w)',
        };
        const rules = [];
        for (const [table, start] of Object.entries(before)) {
            let left = start;
            for (const name of shown) {
                rules.push(`.${table} .col-x-${name}{left:calc(${left})}`);
                left += ` + var(--col-x-${name}, 120px)`;
            }
        }
        for (const name of shown) {
            const width = `var(--col-x-${name}, 120px)`;
            rules.push(`.gantt-table .col-x-${name}{width:${width};min-width:${width};max-width:${width}}`);
        }
        style.textContent = rules.join('\n');
    }
    const personOf = (row) =>
        row
            .querySelector(':scope > :is(.col-person, .col-person-single) .person-link')
            ?.getAttribute('href')
            .match(/\/person\/(\d+)/)?.[1];
    const engagementOf = (row) => row.dataset.planId || row.dataset.scaleEngagement;
    // ---- Hours are added up from the cells of the weekly table. The other views show the same people without its cells.
    const sum = (rows, read) =>
        Math.round(rows.flatMap((row) => [...row.querySelectorAll(':scope > .gantt-cell')]).reduce((n, cell) => n + read(cell), 0) * 100) / 100;
    const inPeriod = (cell) => cell.dataset.week >= hours_from && cell.dataset.week <= hours_to;
    let teamRows = null;
    function hoursOf(name, row) {
        if (page === 'team') {
            teamRows ||= new Map(
                [...document.querySelectorAll('#av-table [data-team-person-id]')].map((r) => [r.dataset.teamPersonId, r]),
            );
            const own = row.dataset.teamPersonId ? row : teamRows.get(personOf(row));
            if (!own) return '';
            return name === 'person-total'
                ? sum([own], (cell) => (inPeriod(cell) ? Number(cell.dataset.scaleHours) : 0))
                : // An overbooked week does not use up the free hours of another.
                  sum([own], (cell) => (inPeriod(cell) ? Math.max(0, cell.dataset.scaleCap - cell.dataset.scaleHours) : 0));
        }
        const own = row.scaleSource || row;
        return sum(
            name === 'person-total' ? [own] : [...own.parentElement.rows],
            (cell) => Number(cell.dataset.hours || 0),
        );
    }
    const valueOf = (name, row) =>
        known.get(name).hours
            ? hoursOf(name, row)
            : (known.get(name).of === 'person'
                  ? values?.person[personOf(row)]
                  : values?.engagement[engagementOf(row)])?.[name] || '';
    function makeCell(name, row) {
        const cell = document.createElement('td'),
            value = valueOf(name, row),
            text = value === '' ? '' : known.get(name).hours ? formatHours(value) : value;
        cell.className = `sticky-col col-extra col-x-${name}` + (known.get(name).hours ? ' col-hours' : '');
        if (known.get(name).hours && text) cell.dataset.exportText = value;
        cell.dataset.of = known.get(name).of;
        if (text) cell.appendChild(document.createElement('span')).textContent = cell.title = text;
        return cell;
    }
    const ofJobs = () => shown.some((name) => known.get(name).of === 'engagement');
    // A detail of the engagement stands once, next to all of its people, like its name. span: how many rows that are;
    // 0 in the rows that it already covers.
    function decorateRow(row, span = 0) {
        for (const old of row.querySelectorAll(':scope > .col-extra')) old.remove();
        const last = row.querySelector(`:scope > ${TITLE}, :scope > .col-person[colspan]`);
        if (last)
            for (const name of [...shown].reverse()) {
                const own = known.get(name).of === 'person';
                if (!own && !span) continue;
                const cell = makeCell(name, row);
                if (!own) cell.rowSpan = span;
                last.after(cell);
            }
        else if (!row.querySelector(':scope > .gantt-cell') && row.cells[0]) {
            // A line such as "Filtrelere uygun kişi yok".
            const cell = row.cells[0];
            cell.dataset.ownSpan ||= cell.colSpan;
            cell.colSpan = Number(cell.dataset.ownSpan) + shown.length;
        }
    }
    // Filters and sorting change which row of an engagement is the first and how many of its rows are seen.
    function syncBlocks(table, all = false) {
        if (!all && !ofJobs()) return;
        const rows = [...table.tBodies].flatMap((body) => [...body.rows]);
        for (let i = 0; i < rows.length; ) {
            const id = engagementOf(rows[i]);
            let end = i + 1;
            while (id && end < rows.length && rows[end].parentElement === rows[i].parentElement && engagementOf(rows[end]) === id) end++;
            const block = rows.slice(i, end),
                seen = block.filter((row) => !row.hidden),
                first = seen[0] || block[0],
                span = id ? Math.max(1, seen.length) : 0;
            for (const row of block) {
                const now = row === first ? span : 0;
                if (!all && row.columnSpan === now) continue;
                row.columnSpan = now;
                decorateRow(row, now);
            }
            i = end;
        }
    }
    function decorate(table) {
        for (const th of table.querySelectorAll('thead .sticky-col')) makeSortable(th);
        const title = table.querySelector(`thead ${TITLE}`);
        if (!title) return;
        table.classList.add(title.classList.contains('col-title') ? 'plan-columns' : 'plan-columns-solo');
        for (const old of table.querySelectorAll('thead .col-extra')) old.remove();
        title.after(
            ...shown.map((name) => {
                const th = document.createElement('th');
                th.className = `sticky-col col-extra col-x-${name}`;
                th.rowSpan = title.rowSpan;
                th.textContent = known.get(name).label;
                if (known.get(name).hint) th.title = known.get(name).hint;
                return th;
            }),
        );
        syncBlocks(table, true);
        for (const th of table.querySelectorAll('thead .col-extra')) makeSortable(th);
    }
    const tables = () => document.querySelectorAll('.gantt-table');
    function load() {
        loading ||= api('/api/plan-columns')
            .then((data) => {
                values = data;
                for (const table of tables()) if (table.querySelector('thead .col-extra')) syncBlocks(table, true);
                if (sorted || needsValues()) applySort();
            })
            .catch((error) => {
                loading = null;
                showToast(error.message, 5000);
            });
    }
    function change(next) {
        shown = next;
        write(KEY, shown);
        for (const part of Object.keys(sorts))
            if (known.has(sorts[part]?.by) && !shown.includes(sorts[part].by)) sorts[part] = null;
        write(SORT, sorts);
        paintWidths();
        for (const table of tables()) window.addColumnTools(table);
        if (shown.some((name) => !known.get(name).hours)) load();
        watchHours();
        applySort();
        window.fitPlanTables?.();
    }

    // ============ SORTING ============
    function keyOf(th) {
        const has = (...names) => names.some((name) => th.classList.contains(name));
        if (has('col-engagement', 'col-engagement-single')) return ['block', 'engagement'];
        if (has('col-person', 'col-person-single')) return ['row', 'person'];
        if (has('col-title', 'col-title-single')) return ['row', 'title'];
        const name = shown.find((x) => has('col-x-' + x));
        return name ? [known.get(name).of === 'engagement' ? 'block' : 'row', name] : null;
    }
    function makeSortable(th) {
        if (!keyOf(th)) return;
        let label = th.querySelector('.col-sort');
        if (!label) {
            label = document.createElement('span');
            label.className = 'col-sort';
            label.tabIndex = 0;
            label.setAttribute('role', 'button');
            label.title = 'Sırala: artan, azalan, varsayılan';
            label.append(...[...th.childNodes].filter((node) => node.nodeType === 3));
            label.textContent = label.textContent.trim();
            th.prepend(label);
        }
        const [part, by] = keyOf(th),
            dir = sorts[part]?.by === by ? sorts[part].dir : 0;
        if (dir) th.setAttribute('aria-sort', dir > 0 ? 'ascending' : 'descending');
        else th.removeAttribute('aria-sort');
    }
    const needsValues = () => Object.values(sorts).some((sort) => known.has(sort?.by) && !known.get(sort.by).hours);
    const rank = new Map(titles.map((title, i) => [title, i]));
    // Empty values come last in both directions; equal ones keep their usual order.
    function comparer(sort) {
        if (!sort) return null;
        const text = {
            engagement: (row) => row.querySelector('.engagement-info')?.dataset.name || '',
            person: (row) => row.dataset.planPerson || row.dataset.teamName || '',
            title: (row) => row.dataset.planTitle || row.dataset.teamTitle || '',
        }[sort.by];
        if (known.get(sort.by)?.hours) {
            // Added up once per row: a sort compares each of them many times.
            const totals = new Map(),
                total = (row) => totals.get(row) ?? totals.set(row, hoursOf(sort.by, row)).get(row);
            return (a, b) => sort.dir * (total(a) - total(b));
        }
        const value = text || ((row) => valueOf(sort.by, row));
        return (a, b) => {
            const x = value(a),
                y = value(b);
            if (!x || !y) return (x ? 0 : 1) - (y ? 0 : 1);
            if (sort.by === 'title' && x !== y && (rank.has(x) || rank.has(y)))
                return sort.dir * ((rank.get(x) ?? titles.length) - (rank.get(y) ?? titles.length));
            return sort.dir * collator.compare(x, y);
        };
    }
    function applySort() {
        const any = Boolean(sorts.block || sorts.row);
        if (any || sorted) {
            sorted = any;
            window.orderPlanRows?.(comparer(sorts.block), comparer(sorts.row));
            window.orderTeamRows?.(comparer(sorts.row));
            window.orderScaleRows?.();
        }
        for (const th of document.querySelectorAll('.gantt-table thead .sticky-col')) makeSortable(th);
    }
    function sortBy(th) {
        const [part, by] = keyOf(th),
            now = sorts[part];
        closeCellPopup();
        closeAssign();
        // Of hours the most are usually wanted first.
        const first = known.get(by)?.hours ? -1 : 1;
        sorts[part] = now?.by !== by ? { by, dir: first } : now.dir === first ? { by, dir: -first } : null;
        write(SORT, sorts);
        if (needsValues() && !values) load();
        else applySort();
    }
    document.addEventListener('click', (event) => {
        const label = event.target.closest?.('.col-sort');
        if (label) sortBy(label.closest('th'));
    });
    document.addEventListener('keydown', (event) => {
        if (!event.target.matches?.('.col-sort') || !['Enter', ' '].includes(event.key)) return;
        event.preventDefault();
        sortBy(event.target.closest('th'));
    });

    // ============ HOURS FOLLOW THE PLAN ============
    // The order stays as it is while someone is typing; the next click on the heading sorts anew.
    let watcher = null,
        pending = 0;
    function watchHours() {
        const wanted = shown.some((name) => known.get(name).hours);
        if (!wanted || watcher) {
            if (!wanted) watcher = watcher?.disconnect() || null;
            return;
        }
        const filter = ['data-hours', 'data-scale-hours', 'data-scale-cap'];
        watcher = new MutationObserver(() => {
            pending ||= setTimeout(() => {
                pending = 0;
                for (const cell of document.querySelectorAll('td.col-hours')) {
                    const name = shown.find((key) => cell.classList.contains('col-x-' + key)),
                        fresh = name && makeCell(name, cell.parentElement);
                    if (!fresh || fresh.textContent === cell.textContent) continue;
                    fresh.rowSpan = cell.rowSpan;
                    cell.replaceWith(fresh);
                }
            }, 120);
        });
        for (const table of document.querySelectorAll(page === 'team' ? '#av-table' : '.gantt-table:has([data-plan-id])'))
            watcher.observe(table, { attributes: true, subtree: true, attributeFilter: filter });
    }

    // ============ THE WINDOW BEHIND + ============
    const node = (tag, cls, text) => {
        const el = document.createElement(tag);
        if (cls) el.className = cls;
        if (text) el.textContent = text;
        return el;
    };
    function fill(host, redraw) {
        const pick = (next) => {
            change(next);
            redraw();
        };
        host.replaceChildren();
        if (shown.length) {
            host.append(node('p', 'column-group', 'Eklenenler'));
            const list = host.appendChild(node('div', 'column-list'));
            for (const name of shown) {
                const line = list.appendChild(node('div', 'column-line')),
                    remove = node('button', 'btn btn-outline btn-sm', 'Kaldır');
                remove.type = 'button';
                remove.dataset.columnRemove = name;
                remove.setAttribute('aria-label', known.get(name).label + ' sütununu kaldır');
                remove.addEventListener('click', () => pick(shown.filter((other) => other !== name)));
                line.append(node('span', '', known.get(name).label), remove);
            }
        }
        for (const [of, heading] of [
            ['person', 'Kişi bilgisi ekle'],
            ['engagement', 'Engagement bilgisi ekle'],
        ]) {
            const free = fields.filter((field) => field.of === of && !shown.includes(field.name));
            if (!free.length) continue;
            host.append(node('p', 'column-group', heading));
            const list = host.appendChild(node('div', 'column-choices'));
            for (const field of free) {
                const add = list.appendChild(node('button', 'btn btn-outline btn-sm', '+ ' + field.label));
                add.type = 'button';
                add.dataset.columnAdd = field.name;
                add.disabled = shown.length >= MOST;
                if (field.hint) add.title = field.hint;
                add.addEventListener('click', () => pick([...shown, field.name]));
            }
        }
        if (shown.length >= MOST)
            host.append(node('p', '', `En fazla ${MOST} sütun eklenebilir. Yenisi için birini kaldır.`));
    }
    window.planColumns = {
        decorate,
        syncBlocks,
        fill,
        names: fields.map((field) => field.name),
        // The order has to be applied again after rows were loaded anew.
        refresh(rows = []) {
            for (const row of rows) decorateRow(row);
            for (const table of new Set(rows.map((row) => row.closest('table')))) syncBlocks(table);
            if (sorts.block || sorts.row) applySort();
        },
    };
    paintWidths();
    // Before the other scripts copy the tables, so that the copies have the columns too.
    for (const table of tables()) decorate(table);
    if (shown.some((name) => !known.get(name).hours) || needsValues()) load();
    watchHours();
})();
