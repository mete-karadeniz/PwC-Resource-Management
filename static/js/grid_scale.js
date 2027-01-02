// Only the time columns change. Keep the editable weekly grid and its existing interaction code intact.
(() => {
    const labelMonths = [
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
    const add = (parent, tag, cls, text = '') => {
        const node = document.createElement(tag);
        if (cls) node.className = cls;
        if (text) node.textContent = text;
        parent.append(node);
        return node;
    };
    const sumHours = (values) => Math.round(values.reduce((a, b) => a + Number(b || 0), 0) * 100) / 100;
    const severity = (hours, cap) => (hours > cap ? 'red' : hours > 0 && hours >= cap * 0.85 ? 'yellow' : 'green');
    function groupWeeks(weeks, scale) {
        const groups = [];
        weeks.forEach((week, i) => {
            const key = week.slice(0, scale === 'year' ? 4 : 7);
            if (groups.at(-1)?.key !== key) groups.push({ key, start: i, end: i + 1 });
            else groups.at(-1).end = i + 1;
        });
        return groups;
    }
    function buildGrid(source, scale) {
        const heads = [...source.querySelectorAll('.week-header-row [data-week]')];
        if (!heads.length) return null;
        const weeks = heads.map((h) => h.dataset.week);
        const isTeam = source.id === 'av-table';
        const groups = groupWeeks(weeks, scale);
        const table = document.createElement('table');
        table.className = 'gantt-table grid-scale-projection ' + (isTeam ? 'availability-gantt' : '');
        table.dataset.readOnly = '';
        table.setAttribute('aria-label', { year: 'Yıllık', month: 'Aylık' }[scale] + ' plan');
        const header = add(add(table, 'thead'), 'tr', 'month-row');
        for (const col of source.querySelectorAll('.month-row .sticky-col')) {
            const copy = col.cloneNode(true);
            copy.rowSpan = 1;
            header.append(copy);
        }
        for (const g of groups) {
            let label = g.key;
            if (scale === 'month') label = labelMonths[Number(g.key.slice(5, 7)) - 1] + ' ' + g.key.slice(0, 4);
            const th = add(header, 'th', 'month-cell', label);
            th.dataset.scaleWeek = weeks[g.start];
            th.dataset.scaleLast = weeks[g.end - 1];
            const now = document.querySelector('[data-grid-scale]').dataset.currentWeek;
            if (weeks.slice(g.start, g.end).includes(now)) {
                th.classList.add('planner-current-week');
                th.setAttribute('aria-current', 'date');
                th.title = 'Bu haftayı içerir';
            }
        }
        const body = add(table, 'tbody');
        const sourceRows = [...source.querySelectorAll('tbody tr.gantt-row')];
        const pairs = [];
        for (const original of sourceRows) {
            const tr = add(
                body,
                'tr',
                original.classList.contains('plan-block-start') ? 'gantt-row plan-block-start' : 'gantt-row',
            );
            pairs.push([original, tr]);
            if (original.dataset.planId) tr.dataset.scaleEngagement = original.dataset.planId;
            tr.scaleSource = original;
            for (const col of original.querySelectorAll(':scope > .sticky-col')) {
                const copy = col.cloneNode(true);
                // A summary has no write controls; original IDs stay unique.
                copy.querySelectorAll('button,[id]').forEach((node) => {
                    if (node.matches('.row-status')) return;
                    if (node.tagName === 'BUTTON') node.remove();
                    else node.removeAttribute('id');
                });
                tr.append(copy);
            }
            const slots = [...original.querySelectorAll(':scope > .gantt-cell')];
            for (const g of groups) {
                const cells = slots.slice(g.start, g.end);
                const cell = add(tr, 'td', 'gantt-cell');
                const h = sumHours(cells.map((c) => c.dataset.hours ?? c.dataset.scaleHours));
                if (!h) continue;
                const cap = sumHours(cells.map((c) => c.dataset.scaleCap));
                const color = isTeam
                    ? severity(h, cap)
                    : cells.some((c) => c.classList.contains('cell-red'))
                      ? 'red'
                      : cells.some((c) => c.classList.contains('cell-yellow'))
                        ? 'yellow'
                        : 'green';
                cell.classList.add('booked', 'cell-' + color);
                cell.textContent = formatHours(h);
                cell.title =
                    `${formatHours(h)} sa · ${cells.length} hafta` +
                    (isTeam ? ` · Kapasite ${formatHours(cap)} sa` : '');
                markBookingMissing(
                    cell,
                    sumHours(cells.map((c) => c.dataset.bookingMissing || c.dataset.avUnallocated)),
                );
            }
        }
        if (!sourceRows.length)
            add(add(body, 'tr'), 'td', 'grid-scale-empty', 'Bu plan için booking yok.').colSpan =
                header.children.length;
        const box = source.closest('.gantt-table-container');
        const projected = add(box.parentElement, 'div', 'gantt-table-container grid-scale-scroll');
        projected.tabIndex = 0;
        projected.append(table);
        box.classList.add('grid-scale-original');
        function visibility() {
            for (const [old, row] of pairs) {
                row.hidden = old.hidden;
                row.classList.toggle('plan-block-start', old.classList.contains('plan-block-start'));
                if (!old.dataset.planId) continue;
                const previous = row.querySelector(':scope > .engagement-cell'),
                    actual = old.querySelector(':scope > .engagement-cell');
                previous?.remove();
                const status = old.querySelector(':scope > .col-status');
                row.querySelector(':scope > .col-status')?.remove();
                if (actual) {
                    const clone = actual.cloneNode(true);
                    clone.querySelectorAll('button,[id]').forEach((e) => {
                        if (e.tagName === 'BUTTON') e.remove();
                        else e.removeAttribute('id');
                    });
                    row.prepend(clone);
                    if (status) clone.after(status.cloneNode(true));
                }
            }
            window.planColumns?.syncBlocks(table);
        }
        const observer = new MutationObserver(visibility);
        for (const [row] of pairs) observer.observe(row, { attributes: true, attributeFilter: ['hidden'] });
        const earlier = window.syncPlanScaleRows;
        window.syncPlanScaleRows = () => {
            earlier?.();
            visibility();
        };
        const earlierOrder = window.orderScaleRows;
        window.orderScaleRows = () => {
            earlierOrder?.();
            const copies = new Map(pairs);
            body.append(...[...source.querySelectorAll('tbody tr.gantt-row')].map((row) => copies.get(row)).filter(Boolean));
            visibility();
        };
        visibility();
        return { table, projected };
    }
    document.addEventListener('DOMContentLoaded', () => {
        const select = document.querySelector('[data-grid-scale]');
        if (!select) return;
        const initial = select.value;
        for (const head of document.querySelectorAll('.week-header-row th[data-week]')) {
            if (head.dataset.week !== select.dataset.currentWeek) continue;
            head.classList.add('planner-current-week');
            head.setAttribute('aria-current', 'date');
            head.title = head.title ? head.title + ' · Bu hafta' : 'Bu hafta';
        }
        const wrap = select.closest('.grid-scale-wrap');
        const setPending = (pending) => {
            wrap.classList.toggle('is-loading', pending);
            select.disabled = pending;
            wrap.querySelector('[data-scale-status]').textContent = pending ? 'Plan görünümü yükleniyor…' : '';
        };
        window.addEventListener('pageshow', (e) => {
            if (e.persisted) {
                select.value = initial;
                setPending(false);
                document.body.classList.remove('scale-preparing');
            }
        });
        select.addEventListener('change', () => {
            const next = select.value;
            if (
                afterDays(() => {
                    select.value = next;
                    select.dispatchEvent(new Event('change'));
                })
            )
                return;
            if (saving || assignSaving) {
                select.value = initial;
                showToast('Önce açık booking değişikliklerini bitir.');
                return;
            }
            const url = new URL(location.href);
            if (next === 'week') url.searchParams.delete('scale');
            else url.searchParams.set('scale', next);
            url.searchParams.delete('period');
            url.searchParams.delete('on');
            const format = byId('team-view-mode');
            if (format)
                try {
                    sessionStorage.setItem(
                        'planner.typeFilterTeamView',
                        JSON.stringify({ path: url.pathname + url.search, value: format.value }),
                    );
                } catch (_) {}
            setPending(true);
            planFilters.carry();
            document.body.style.setProperty(
                '--scale-label',
                `'${select.selectedOptions[0].textContent} görünüm hazırlanıyor…'`,
            );
            document.body.classList.add('scale-preparing');
            requestAnimationFrame(() => requestAnimationFrame(() => location.assign(url.href)));
        });
        if (initial === 'week') return;
        // This runs after the original filter listeners were registered; do not let them jump to a hidden grid.
        const jobly = byId('team-view-mode');
        if (jobly) jobly.querySelector('option[value=jobly]').disabled = true;
        if (initial === 'day' || initial === 'free') return;
        const grids = [...document.querySelectorAll('.gantt-table')]
            .filter((t) => !t.classList.contains('engagement-total-grid'))
            .map((t) => buildGrid(t, initial))
            .filter(Boolean);
        document.body.classList.add('grid-scale-summary-mode');
    });
})();
