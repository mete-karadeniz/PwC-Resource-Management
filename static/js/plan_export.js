document.addEventListener('DOMContentLoaded', () => {
    const trigger = byId('plan-export');
    if (!trigger) return;
    const visible = (el) => el.getClientRects().length > 0 && !el.closest('[hidden]');
    const dailyValues = (cell) => {
        if (cell.dataset.avDaily) return JSON.parse(cell.dataset.avDaily);
        const view = dailyExpanded.get(cell.closest('table'))?.get(cell.dataset.week);
        return view?.data.rows?.[cell.dataset.personId + ':' + cell.dataset.engagementId]?.daily || [0, 0, 0, 0, 0];
    };
    const cellText = (cell) => {
        if (cell.dataset.exportText !== undefined)
            return cell.classList.contains('col-hours') ? Number(cell.dataset.exportText) : cell.dataset.exportText;
        const clone = cell.cloneNode(true);
        clone
            .querySelectorAll(
                '[hidden],button:not(.av-detail):not(.team-detail-edit):not(.grid-week-toggle):not(.grid-week-face), .hourly-detail-toggle,.team-detail-missing',
            )
            .forEach((x) => x.remove());
        const parts = [...clone.childNodes]
            .filter((x) => x.nodeType !== 1 || !x.hidden)
            .map((x) => x.textContent.trim())
            .filter(Boolean);
        const text = parts.join(' · '),
            numeric = text.replace(',', '.');
        return cell.tagName === 'TD' && /^-?\d+(?:[.,]\d+)?$/.test(text) ? Number(numeric) : text;
    };
    // The five days of an opened week, each with its own value and look; null for every other cell.
    function daysOf(cell) {
        const heads = [...cell.querySelectorAll('.day-header-item')];
        if (heads.length)
            return heads.map((day) => ({
                value: [...day.children].map((x) => x.textContent.trim()).join(' '),
                color: '',
                role: day.classList.contains('day-holiday') ? ' off' : '',
            }));
        if (cell.classList.contains('grid-day-pending')) {
            const colors = cell.dataset.avColors ? JSON.parse(cell.dataset.avColors) : [];
            return dailyValues(cell).map((h, i) => ({
                value: h || '',
                color: h ? colors[i] || typeOf(cell) || 'green' : '',
                role: '',
            }));
        }
        const tiles = [...cell.querySelectorAll('.day-cell')];
        if (tiles.length !== 5) return null;
        return tiles.map((tile) => {
            const text = tile.textContent.trim(),
                hours = Number(text.replace(',', '.'));
            return {
                value: text === '' ? '' : Number.isFinite(hours) ? hours : text,
                color: !text
                    ? ''
                    : typeOf(tile) ||
                      ['red', 'yellow', 'green'].find((c) => tile.classList.contains('day-' + c)) ||
                      'green',
                role: tile.classList.contains('day-away') ? ' away' : '',
            };
        });
    }
    const pageTitle = () => {
        const head = document.querySelector('.page-title').cloneNode(true),
            group = head.querySelector('.group-badge')?.textContent.trim();
        head.querySelectorAll('.group-badge,#planner-readonly-mark').forEach((node) => node.remove());
        return [group, head.textContent.trim()].filter(Boolean).join(' · ');
    };
    const typeOf = (node) => ['ghost', 'stock'].find((kind) => node.classList.contains('booking-type-' + kind)) || '';
    // Words the Excel sheet uses to choose the look of a cell (excel_export.py).
    function roleOf(cell, row, header) {
        const has = (...names) => names.some((name) => cell.classList.contains(name)),
            now = has('planner-current-week') ? ' now' : '';
        if (header && row.parentElement.tagName === 'THEAD')
            return (
                (has('sticky-col', 'jobly-person')
                    ? 'idhead'
                    : has('month-cell', 'jobly-month')
                      ? 'month'
                      : row.classList.contains('totals-row')
                        ? 'total'
                        : 'week') + now
            );
        const line = row.classList.contains('team-detail-job')
                ? ' sub'
                : row.closest('.team-detail-group')
                  ? ' person'
                  : '',
            block = row.classList.contains('plan-block-start') || row.matches('.team-person-start') ? ' block' : '';
        if (has('sticky-col', 'jobly-person') || header)
            return 'id' + (has('engagement-cell') ? ' group' : '') + line + block;
        return (
            'cell' +
            (cell.querySelector('.jobly-band') ? ' job' : '') +
            (has('away-full') ? ' away' : '') +
            line +
            block
        );
    }
    function colorOf(cell) {
        const band = cell.querySelector('.jobly-band');
        if (band) {
            const node = band.matches('.jobly-shared') ? null : band;
            return !node
                ? 'jobs'
                : node.classList.contains('jobly-ghost')
                  ? 'ghost'
                  : node.classList.contains('jobly-stock')
                    ? 'stock'
                    : 'job' + ([...node.classList].find((c) => /^jobly-color-\d$/.test(c)) || '0').slice(-1);
        }
        return (
            (cell.classList.contains('booked') && typeOf(cell)) ||
            ['red', 'yellow', 'green'].find((c) => cell.classList.contains('cell-' + c)) ||
            ''
        );
    }
    function snapshot(table) {
        // The row for a new booking is a tool of the page, not a part of the plan.
        const rows = [...table.rows].filter((row) => visible(row) && !row.classList.contains('team-detail-add'));
        const occupied = rows.map(() => new Set()),
            split = new Set(),
            found = [];
        rows.forEach((row, i) => {
            let col = 0;
            for (const cell of [...row.cells].filter(visible)) {
                while (occupied[i].has(col)) col++;
                const width = cell.colSpan,
                    height = Math.min(cell.rowSpan || 1, rows.length - i),
                    previous = found[found.length - 1];
                for (let y = i; y < i + height; y++) for (let x = col; x < col + width; x++) occupied[y].add(x);
                const header = cell.tagName === 'TH' || row.parentElement.tagName === 'THEAD',
                    days = daysOf(cell);
                // A Jobly bar that goes on from the week before is one merged cell in Excel.
                const shared =
                    cell.querySelector('.jobly-shared') &&
                    previous?.cell.querySelector('.jobly-shared') &&
                    previous.cell.dataset.exportText === cell.dataset.exportText;
                if (
                    (cell.classList.contains('jobly-joins-prev') || shared) &&
                    previous?.row === i &&
                    previous.col + previous.width === col
                ) {
                    previous.width += width;
                    col += width;
                    continue;
                }
                if (days && width === 1) split.add(col);
                found.push({
                    row: i,
                    col,
                    width,
                    height,
                    days,
                    header,
                    value: days ? '' : cellText(cell),
                    color: colorOf(cell),
                    role: roleOf(cell, row, (header && row.parentElement.tagName === 'THEAD') || header),
                    cell,
                });
                col += width;
            }
        });
        // Weeks shown as days in one column of the page take five columns in Excel.
        const extra = [...split].sort((a, b) => a - b),
            place = (col) => col + 4 * extra.filter((at) => at < col).length;
        const result = rows.map(() => []);
        for (const { row, col, width, height, days, header, value, color, role, cell } of found) {
            const at = place(col),
                items = days
                    ? days.map((day, i) => [
                          split.has(col) ? at + i : place(col + i),
                          1,
                          height,
                          day.value,
                          header,
                          day.color,
                          role + day.role,
                      ])
                    : [[at, place(col + width) - at, height, value, header, color, role]];
            for (const item of items) {
                if (trigger.dataset.plan === 'availability') {
                    result[row].push(item);
                    continue;
                }
                if (item[0] > 0) {
                    item[0]++;
                    result[row].push(item);
                    continue;
                }
                if (item[1] > 1) {
                    item[1]++;
                    result[row].push(item);
                    continue;
                }
                const identity = cell.querySelector('[data-plan-engagement]');
                if (identity || Object.hasOwn(cell.dataset, 'exportClient')) {
                    item[3] = identity?.dataset.name || cell.querySelector('.eng-link')?.textContent.trim() || '';
                    result[row].push(item, [
                        1,
                        1,
                        height,
                        identity?.dataset.client || cell.dataset.exportClient || '',
                        header,
                        '',
                        role.replace(' group', ' top'),
                    ]);
                    continue;
                }
                const second = header && item[3] === 'Engagement' ? 'Müşteri Adı' : '';
                if (header && item[3] === 'Engagement') item[3] = 'Engagement Adı';
                result[row].push(item, [1, 1, height, second, header, '', role]);
            }
        }
        return result;
    }
    function selection(mode) {
        if (trigger.dataset.plan === 'availability') {
            const people = [...document.querySelectorAll('#av-table [data-team-person-id]')]
                .filter((r) => !r.hidden)
                .map((r) => Number(r.dataset.teamPersonId));
            return { people };
        }
        const rows = [...document.querySelectorAll('tr[data-plan-id]')].filter((r) => !r.hidden);
        const pairs = rows.flatMap((row) => {
            const cell = row.querySelector('[data-person-id][data-engagement-id]');
            return cell ? [[Number(cell.dataset.personId), Number(cell.dataset.engagementId)]] : [];
        });
        return { pairs };
    }
    // The button turns and a card counts the seconds until the file is there: big plans take a while.
    function showWork() {
        const icon = trigger.querySelector('i'),
            face = icon.className,
            card = document.createElement('div'),
            ring = document.createElement('i'),
            text = document.createElement('span'),
            more = document.createElement('small'),
            time = document.createElement('b');
        const rows = trigger.dataset.plan === 'availability' ? selection().people.length : selection().pairs.length,
            start = performance.now();
        icon.className = 'export-ring';
        trigger.setAttribute('aria-busy', 'true');
        trigger.title = 'Excel hazırlanıyor…';
        card.className = 'export-card';
        ring.className = 'export-ring';
        text.textContent = 'Excel hazırlanıyor…';
        more.textContent =
            rows.toLocaleString('tr-TR') +
            (trigger.dataset.plan === 'availability' ? ' kişi' : ' satır') +
            ' · Bitince kendiliğinden iner, bu sayfada kal.';
        time.setAttribute('aria-hidden', 'true');
        text.append(more);
        card.append(ring, text, time);
        const toast = toastStack.add(card, 600000);
        const clock = setInterval(() => {
            time.textContent = Math.round((performance.now() - start) / 1000) + ' sn';
        }, 1000);
        return () => {
            clearInterval(clock);
            icon.className = face;
            trigger.removeAttribute('aria-busy');
            trigger.title = 'Excel’e aktar';
            toast.remove();
        };
    }
    trigger.addEventListener('click', async () => {
        if (trigger.disabled) return;
        if (afterDays(() => trigger.click())) return;
        if (saving || assignSaving) {
            showToast('Önce açık booking değişikliklerini bitir.');
            return;
        }
        const mode = byId('team-view-mode')?.value || 'plan';
        const scale = document.querySelector('[data-grid-scale]')?.value || 'week';
        const tables = [...document.querySelectorAll('.gantt-table,.jobly-grid,.planner-util-grid')].filter(visible);
        if (!tables.length) {
            showToast('Aktarılacak tablo yok.');
            return;
        }
        trigger.disabled = true;
        const done = showWork();
        try {
            await new Promise((r) => setTimeout(r, 60)); // Reading a big table keeps the page busy, so the ring is drawn first.
            const sections = tables.map((t) => ({
                title: t.closest('.category-section')?.querySelector('.category-header h2')?.textContent.trim() || '',
                rows: snapshot(t),
            }));
            const response = await fetch(trigger.dataset.url, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    page: trigger.dataset.plan,
                    unit: trigger.dataset.unit,
                    mode,
                    scale,
                    sections,
                    view: {
                        title: pageTitle(),
                        mode: byId('team-view-mode')?.selectedOptions[0].textContent,
                        scale:
                            mode === 'utilization'
                                ? 'Aylık'
                                : document.querySelector('[data-grid-scale]')?.selectedOptions[0].textContent,
                    },
                    types: window.planVisibleBookingTypes?.(),
                    ...selection(mode),
                }),
            });
            if (!response.ok) {
                const err = await response.json().catch(() => ({}));
                throw Error(err.error || 'Excel çıktısı oluşturulamadı.');
            }
            const url = URL.createObjectURL(await response.blob()),
                link = document.createElement('a');
            link.href = url;
            link.download =
                (trigger.dataset.unit ||
                    (trigger.dataset.plan === 'availability' ? 'Ekip-Plani' : 'Engagement-Plani')) +
                '-' +
                new Date().toLocaleDateString('sv') +
                '.xlsx';
            document.body.append(link);
            link.click();
            link.remove();
            setTimeout(() => URL.revokeObjectURL(url), 5000);
            done();
            showToast('Excel hazır, indirildi.', 4000);
        } catch (error) {
            done();
            showToast(
                error instanceof TypeError
                    ? 'Excel hazırlanamadı. Bağlantını kontrol edip tekrar dene.'
                    : error.message,
                6000,
            );
        } finally {
            trigger.disabled = false;
        }
    });
});
