// Free scale: the weekly grid stays in place, and closed months or years show one summary column instead of their
// weeks. Weeks belong to the month of their Monday, like the month headings. Open weeks keep every weekly editing
// feature.
(() => {
    const KEY = 'planner.free:' + location.pathname,
        MONTHS = [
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
    const style = document.createElement('style');
    document.head.append(style);
    const known = new Set();
    let openMonths = null,
        closedYears = new Set();
    try {
        const saved = JSON.parse(localStorage.getItem(KEY));
        if (Array.isArray(saved?.months) && Array.isArray(saved?.years)) {
            openMonths = new Set(saved.months);
            closedYears = new Set(saved.years);
        }
    } catch (_) {}
    const node = (tag, cls, text) => {
        const el = document.createElement(tag);
        el.className = cls;
        if (text !== undefined) el.textContent = text;
        return el;
    };
    const round = (value) => Math.round(value * 100) / 100;
    function periods(table) {
        const heads = [...table.querySelectorAll('.week-header-row .week-cell')],
            months = new Map(),
            years = new Map();
        heads.forEach((head, i) => {
            const month = head.dataset.week.slice(0, 7),
                year = month.slice(0, 4);
            if (!months.has(month)) months.set(month, { key: month, first: i, heads: [] });
            months.get(month).heads.push(head);
            if (!years.has(year)) years.set(year, { key: year, first: i, months: [] });
            if (!years.get(year).months.includes(month)) years.get(year).months.push(month);
        });
        return { heads, months: [...months.values()], years: [...years.values()] };
    }
    const known_months = () => [...new Set([...known].flatMap((table) => table.freePeriods.months.map((m) => m.key)))];
    function paint() {
        const hidden = [],
            count = known_months();
        for (const year of new Set(count.map((m) => m.slice(0, 4)))) {
            if (closedYears.has(year)) hidden.push(`[data-week^="${year}-"]`, `[data-free^="${year}-"]`);
            else hidden.push(`[data-free="${year}"]`);
        }
        for (const month of count)
            if (!closedYears.has(month.slice(0, 4)))
                hidden.push(openMonths.has(month) ? `[data-free="${month}"]` : `[data-week^="${month}"]`);
        style.textContent = `.free-grid :is(td,th):is(${hidden.join(',')}){display:none}`;
        for (const table of known) header(table);
        try {
            localStorage.setItem(KEY, JSON.stringify({ months: [...openMonths], years: [...closedYears] }));
        } catch (_) {}
    }
    function header(table) {
        const { months, years } = table.freePeriods,
            spans = new Map();
        for (const month of months) {
            const open = openMonths.has(month.key),
                closedYear = closedYears.has(month.key.slice(0, 4));
            const span = open ? month.heads.reduce((sum, head) => sum + head.colSpan, 0) : 1;
            spans.set(month.key, span);
            month.cell.colSpan = span;
            month.cell.hidden = closedYear;
            month.cell.setAttribute('aria-expanded', String(open));
            month.cell.title = open ? 'Haftaları kapat' : 'Haftaları aç';
        }
        for (const year of years) {
            const open = !closedYears.has(year.key);
            year.cell.colSpan = open ? year.months.reduce((sum, month) => sum + spans.get(month), 0) : 1;
            year.cell.setAttribute('aria-expanded', String(open));
            year.cell.title = open ? 'Yılı kapat' : 'Ayları aç';
        }
        planChunkAligners.get(table)?.();
    }
    window.refreshFreeHeader = (table) => {
        if (known.has(table)) header(table);
    };
    function toggler(cell, action) {
        cell.classList.add('free-toggle');
        cell.tabIndex = 0;
        const run = () => {
            closeCellPopup();
            const box = cell.closest('.gantt-table-container'),
                before = cell.getBoundingClientRect().left;
            action();
            paint();
            if (cell.getClientRects().length) box.scrollLeft += cell.getBoundingClientRect().left - before;
        };
        cell.addEventListener('click', run);
        cell.addEventListener('keydown', (event) => {
            if (event.target === cell && (event.key === 'Enter' || event.key === ' ')) {
                event.preventDefault();
                run();
            }
        });
    }
    const flip = (set, key) => {
        if (!set.delete(key)) set.add(key);
    };
    const inside = (set, i) => i >= set.from && i < set.to;
    function fill(row, sets) {
        const cells = row.freeCells,
            isTeam = row.freeTeam;
        for (const set of sets) {
            const slot = row.freeSlots.get(set.key);
            let hours = 0,
                cap = 0,
                missing = 0,
                level = 0;
            for (let i = set.from; i < set.to; i++) {
                const cell = cells[i];
                if (!cell) continue;
                const data = cell.dataset;
                hours += Number(data.hours ?? data.scaleHours ?? 0);
                cap += Number(data.scaleCap || 0);
                missing += Number(data.bookingMissing || data.avUnallocated || 0);
                level = Math.max(
                    level,
                    cell.classList.contains('cell-red') ? 3 : cell.classList.contains('cell-yellow') ? 2 : 0,
                );
            }
            hours = round(hours);
            if (isTeam) level = hours > round(cap) ? 3 : cap && hours >= cap * 0.85 ? 2 : 1;
            slot.className = 'free-cell';
            slot.textContent = hours ? formatHours(hours) : '';
            slot.removeAttribute('title');
            if (!hours) continue;
            slot.classList.add('booked', level === 3 ? 'cell-red' : level === 2 ? 'cell-yellow' : 'cell-green');
            slot.title =
                `${set.label}: ${formatHours(hours)} sa` + (cap ? ` · Kapasite ${formatHours(round(cap))} sa` : '');
            if (missing > 0.005) markBookingMissing(slot, round(missing));
        }
    }
    function totals(table) {
        const row = table.querySelector('.totals-row'),
            cells = [...row.querySelectorAll('.week-total-cell')],
            capacity = table.matches('.availability-gantt');
        for (const set of table.freeSets) {
            // Weekly headings are plain numbers, or "45 sa" where the row shows capacity.
            const sum = round(
                cells.reduce(
                    (all, cell, i) =>
                        all +
                        (inside(set, i)
                            ? Number(
                                  (cell.freeValue ??= cell.textContent)
                                      .replace(/[^\d,.-]/g, '')
                                      .replace(/\.(?=\d{3})/g, capacity ? '.' : '')
                                      .replace(',', '.'),
                              ) || 0
                            : 0),
                    0,
                ),
            );
            const slot = row.querySelector(`[data-free="${set.key}"]`);
            slot.textContent = sum ? formatHours(sum) + (capacity ? ' sa' : '') : '';
            slot.classList.toggle('has-hours', !capacity && sum > 0);
        }
    }
    window.freeColumns = (table) => {
        const found = periods(table);
        if (!found.heads.length || known.has(table)) return;
        for (const old of known) if (!old.isConnected && old.freeReady) known.delete(old);
        table.freePeriods = found;
        known.add(table);
        table.classList.add('free-grid');
        if (!openMonths) {
            const now = document.querySelector('[data-grid-scale]').dataset.currentWeek.slice(0, 7);
            openMonths = new Set([found.months.find((m) => m.key >= now)?.key || found.months[0].key]);
        }
        const monthRow = table.querySelector('.month-row'),
            yearRow = node('tr', 'month-row free-year-row'),
            monthCells = [...monthRow.querySelectorAll('.month-cell')];
        table.freeSets = [];
        for (const year of found.years) {
            const last = found.months.find((m) => m.key === year.months.at(-1));
            table.freeSets.push({
                key: year.key,
                label: year.key,
                from: year.first,
                to: last.first + last.heads.length,
            });
            for (const month of found.months)
                if (year.months.includes(month.key))
                    table.freeSets.push({
                        key: month.key,
                        label: `${MONTHS[Number(month.key.slice(5)) - 1]} ${year.key}`,
                        from: month.first,
                        to: month.first + month.heads.length,
                    });
        }
        for (const cell of monthRow.querySelectorAll('.sticky-col')) {
            cell.rowSpan++;
            yearRow.append(cell);
        }
        for (const year of found.years) {
            year.cell = node('th', 'free-year', year.key);
            year.cell.scope = 'colgroup';
            toggler(year.cell, () => flip(closedYears, year.key));
            yearRow.append(year.cell);
        }
        monthRow.before(yearRow);
        found.months.forEach((month, i) => {
            month.cell = monthCells[i];
            toggler(month.cell, () => flip(openMonths, month.key));
        });
        for (const year of found.years) {
            const blank = node('th', 'free-cell free-blank');
            blank.dataset.free = year.key;
            found.months.find((m) => m.key === year.months[0]).cell.before(blank);
        }
        for (const line of [table.querySelector('.totals-row'), table.querySelector('.week-header-row')]) {
            const slots = [...line.querySelectorAll('.week-total-cell, .week-cell')];
            for (const [i, cell] of slots.entries()) cell.dataset.week ||= found.heads[i].dataset.week;
            for (const set of table.freeSets) {
                const slot = node(
                    'th',
                    'free-cell' + (line.matches('.week-header-row') ? ' free-blank' : ''),
                    line.matches('.week-header-row') ? `${set.to - set.from} hafta` : '',
                );
                slot.dataset.free = set.key;
                slots[set.from].before(slot);
            }
        }
        const team = table.matches('.availability-gantt');
        for (const row of table.querySelectorAll('tbody tr')) {
            const cells = [...row.querySelectorAll(':scope > .gantt-cell')];
            if (!cells.length) continue;
            row.freeCells = cells;
            row.freeSlots = new Map();
            row.freeTeam = team && cells[0].dataset.scaleCap !== undefined;
            for (const set of table.freeSets) {
                const slot = document.createElement('td');
                slot.dataset.free = set.key;
                row.freeSlots.set(set.key, slot);
                cells[set.from]?.before(slot);
            }
            fill(row, table.freeSets);
        }
        totals(table);
        table.freeReady = true;
        paint();
    };
    window.refreshFreeTotals = () => {
        for (const table of known) {
            if (!table.isConnected) {
                known.delete(table);
                continue;
            }
            for (const row of table.querySelectorAll('tbody tr')) if (row.freeCells) fill(row, table.freeSets);
            for (const cell of table.querySelectorAll('.totals-row .week-total-cell'))
                if (!cell.classList.contains('week-expanded-total')) delete cell.freeValue;
            totals(table);
        }
    };
    document.addEventListener('DOMContentLoaded', () => {
        for (const table of document.querySelectorAll('.gantt-table')) window.freeColumns(table);
        for (const button of document.querySelectorAll('[data-free-all]'))
            button.addEventListener('click', () => {
                closeCellPopup();
                openMonths = new Set(button.dataset.freeAll === 'open' ? known_months() : []);
                closedYears.clear();
                paint();
            });
    });
})();
