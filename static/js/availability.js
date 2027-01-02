// Split in hundredths so the saved daily figures sum to the weekly booking.
function splitBookingHours(cents, limits) {
    return Number.isSafeInteger(cents) && cents >= 0 && limits.length ? splitOverWorkdays(cents, limits) : null;
}

function splitBookingSequentially(cents, limits) {
    if (
        !Number.isSafeInteger(cents) ||
        cents < 0 ||
        !limits.length ||
        limits.some((limit) => !Number.isSafeInteger(limit) || limit < 0) ||
        cents > limits.reduce((sum, limit) => sum + limit, 0)
    )
        return null;
    return limits.map((limit) => {
        const part = Math.min(cents, limit);
        cents -= part;
        return part;
    });
}

// Booking details arrive as compact data; a detail form is built only when it is opened.
const availabilityDetails = (() => {
    let data = null;
    const read = (doc) => JSON.parse(doc.getElementById('av-detail-data')?.textContent || '{}');
    const current = () => (data ||= read(document));
    const escapes = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
    const esc = (value) => String(value).replace(/[&<>"']/g, (c) => escapes[c]);
    const nameOf = (eid) => current().jobs[eid];
    function jobs(key) {
        return (current().cells?.[key]?.[2] || []).map(([eid, hours, type, note, split, daily]) => ({
            id: String(eid),
            name: nameOf(eid),
            hours: Number(hours),
            type,
            note,
            split: split === 1,
            daily: daily.map(Number),
        }));
    }
    function form(pid, week, capacities, [eid, hours, type, note, split, daily, left]) {
        return `
  <form class="daily-form av-daily-form" data-pid="${pid}" data-eid="${eid}" data-week="${week.week}" data-weekly-hours="${hours}" data-booking-type="${type}" data-booking-note="${esc(note)}" data-block-start="${split}" data-day-capacities='${capacities}' onsubmit="saveDaily(event)">
    <div><strong data-job-name>${esc(nameOf(eid))}</strong>${type !== 'final' ? ` <span class="booking-kind-label">${esc(data.types[type])}</span>` : ''} · ${Number(hours)} sa haftalık · ${left} sa dağıtılmamış</div>
    ${note ? `<p class="av-booking-note">${esc(note)}</p>` : ''}
    <div class="av-inputs">${week.days.map((day, i) => `<label>${day} <input type="number" min="0" max="24" step="0.01" value="${daily[i]}" ${IS_ADMIN ? '' : 'readonly'} required></label>`).join('')}</div>
    ${
        IS_ADMIN
            ? `
    <div class="cell-popup-actions">
      <button type="submit" class="btn btn-primary btn-sm">Dağılımı kaydet</button>
      <button type="button" class="btn btn-outline btn-sm" data-split="even">Eşit dağıt</button>
      <button type="button" class="btn btn-outline btn-sm" data-split="sequential" title="Pazartesiden başlayarak günlük kapasite kadar doldur">Sırayla dağıt</button>
      <button type="button" class="btn btn-outline btn-sm booking-delete" data-delete-booking data-hold="Booking silinir; hemen ardından geri alabilirsin." data-hold-ms="650"><i class="fas fa-trash-alt" aria-hidden="true"></i> Sil</button>
    </div>
    <span role="status"></span>
    `
            : ''
    }
  </form>
  `;
    }
    function template(key) {
        const cell = current().cells?.[key];
        if (!cell) return null;
        const [pid, index] = key.split('-'),
            week = data.weeks[index],
            el = document.createElement('template');
        el.innerHTML = `
  <p><strong>${esc(data.people[pid])}</strong> · ${esc(week.label)} · ${cell[0]} sa booking · ${cell[1]} sa dağıtılmamış</p>
  ${cell[2].map((job) => form(pid, week, data.caps?.[key] ? JSON.stringify(data.caps[key]) : week.capacities, job)).join('')}
`;
        return el;
    }
    function syncPeople(doc, ids) {
        const next = read(doc),
            cells = current().cells,
            known = new Set(ids);
        for (const key of Object.keys(cells)) if (known.has(key.split('-')[0])) delete cells[key];
        Object.assign(cells, next.cells);
        Object.assign(data.jobs, next.jobs);
    }
    return {
        jobs,
        template,
        syncPeople,
        sync(doc) {
            data = read(doc);
        },
    };
})();

document.addEventListener('DOMContentLoaded', () => {
    const table = document.getElementById('av-table');
    if (!table) return;
    const buttons = [...table.querySelectorAll('.grid-week-toggle')];
    const popup = document.getElementById('av-popup');
    const close = document.getElementById('av-popup-close');
    const content = document.getElementById('av-detail-content');
    let activeDetail = null,
        anchor = null,
        anchorCell = null;
    function currentAnchor() {
        if (anchor?.isConnected) return anchor;
        if (!anchorCell?.isConnected) return null;
        const candidates = [...anchorCell.querySelectorAll('[data-detail]')];
        return (
            candidates.find(
                (btn) => btn.dataset.detail === activeDetail && btn.dataset.label === anchor?.dataset.label,
            ) ||
            candidates.find((btn) => btn.dataset.detail === activeDetail) ||
            null
        );
    }
    function closeDetail(restoreFocus = false) {
        if (!activeDetail) return;
        const target = currentAnchor();
        popup.style.display = 'none';
        const box = anchorCell?.closest('.gantt-table-container');
        activeDetail = null;
        anchor = null;
        anchorCell = null;
        box?.dispatchEvent(new Event('refresh-daily-viewport'));
        if (restoreFocus) target?.focus({ preventScroll: true });
    }
    function repositionDetail() {
        if (!activeDetail) return;
        const target = currentAnchor();
        if (target) positionCellPopup(popup, target);
        else closeDetail();
    }
    window.availabilityDetailAnchor = () => anchorCell;
    close.addEventListener('click', () => closeDetail(true));
    document.addEventListener('pointerdown', (event) => {
        if (
            activeDetail &&
            !event.target.closest(
                '#av-popup, .confirm-dialog, #av-table [data-detail], #team-detail-scroll [data-detail]',
            )
        )
            closeDetail();
    });
    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape' && activeDetail) closeDetail(true);
    });
    window.addEventListener('resize', repositionDetail);
    if (typeof ResizeObserver !== 'undefined') new ResizeObserver(repositionDetail).observe(popup);
    window.addEventListener(
        'scroll',
        (event) => {
            if (!popup.contains(event.target instanceof Node ? event.target : null)) repositionDetail();
        },
        { capture: true, passive: true },
    );
    const filters = byId('team-filters'),
        fromDate = byId('team-from'),
        toDate = byId('team-to');
    const nameFilter = byId('team-name'),
        unitFilter = byId('team-unit'),
        titleFilter = byId('team-title');
    const over = byId('team-over'),
        unallocated = byId('team-unallocated');
    const pinLabels = {
        name: 'Kişi',
        unit: unitFilter.closest('label').firstChild.textContent.trim(),
        title: 'Unvan',
        dates: 'Tarih aralığı',
        over: 'Yalnızca aşım',
        unallocated: 'Dağıtılmamış saat',
    };
    const pinStorage = 'planner.team.filterPins';
    const pinHost = byId('team-pins'),
        pinTrigger = byId('team-pin-toggle'),
        pinOptions = byId('team-pin-options');
    let pins = [],
        teamChoices = {};
    function syncQuickFilters() {
        for (const el of pinHost.querySelectorAll('[data-filter-mirror]')) {
            const real = byId(el.dataset.filterMirror);
            if (el.tagName === 'BUTTON') el.setAttribute('aria-pressed', real.getAttribute('aria-pressed'));
            else if (el.value !== real.value) el.value = real.value;
            el.syncPlanMulti?.();
            if (real === toDate)
                el.setAttribute(
                    'aria-invalid',
                    String(Boolean(fromDate.value && toDate.value && fromDate.value > toDate.value)),
                );
        }
        nameFilter.syncPlanMulti?.();
        titleFilter.syncPlanMulti?.();
        const count = [
            planSelection(nameFilter).length,
            unitFilter.value,
            planSelection(titleFilter).length,
            fromDate.value || toDate.value,
            over.getAttribute('aria-pressed') === 'true',
            unallocated.getAttribute('aria-pressed') === 'true',
        ].filter(Boolean).length;
        const badge = byId('team-filter-count');
        badge.hidden = !count;
        badge.textContent = count;
        byId('team-filter-toggle').setAttribute('aria-label', count ? `Filtreler (${count} aktif)` : 'Filtreler');
    }
    function setupQuickFilters() {
        const filterPopup = byId('team-filter-popup');
        const filterPopover = bindPlanPopover(byId('team-filter-toggle'), filterPopup);
        // Opening a multi-select grows the popup; keep the new list within the viewport.
        filterPopup.addEventListener(
            'toggle',
            (event) => {
                if (event.target.matches('details[data-multi-widget]')) filterPopover.adjust();
            },
            true,
        );
        const picker = bindPlanPopover(pinTrigger, byId('team-pin-popup'));
        try {
            const saved = JSON.parse(localStorage.getItem(pinStorage));
            if (Array.isArray(saved)) pins = [...new Set(saved.filter((k) => Object.hasOwn(pinLabels, k)))].slice(0, 3);
        } catch (_) {}
        function append(tag, parent, cls, text) {
            const el = document.createElement(tag);
            if (cls) el.className = cls;
            if (text) el.textContent = text;
            parent.append(el);
            return el;
        }
        function keepPins() {
            try {
                localStorage.setItem(pinStorage, JSON.stringify(pins));
            } catch (_) {}
        }
        function renderPins() {
            pinHost.replaceChildren();
            pinOptions.replaceChildren();
            for (const key of pins) {
                const wrap = append('div', pinHost, 'team-pin');
                const clone = byId('team-filter-popup').querySelector(`[data-filter-group="${key}"]`).cloneNode(true);
                clone.querySelector('[data-multi-widget]')?.remove();
                for (const field of clone.querySelectorAll('input,select,button')) {
                    const real = byId(field.id);
                    field.dataset.filterMirror = field.id;
                    field.removeAttribute('id');
                    if (teamChoices[real.id]) {
                        field.value = real.value;
                        mountPlanMulti(field, teamChoices[real.id], pinLabels[key]);
                    }
                    if (field.tagName === 'BUTTON') field.addEventListener('click', () => real.click());
                    else
                        for (const type of ['input', 'change'])
                            field.addEventListener(type, () => {
                                real.value = field.value;
                                applyTeamFilters();
                            });
                }
                wrap.append(clone);
                const remove = append('button', wrap, 'btn btn-outline btn-sm team-pin-remove', '×');
                remove.type = 'button';
                remove.setAttribute('aria-label', pinLabels[key] + ' kısayolunu kaldır');
                remove.addEventListener('click', () => {
                    pins = pins.filter((k) => k !== key);
                    keepPins();
                    renderPins();
                    pinTrigger.focus({ preventScroll: true });
                });
            }
            for (const [key, label] of Object.entries(pinLabels))
                if (!pins.includes(key)) {
                    const button = append('button', pinOptions, 'planner-pick-option', label);
                    button.type = 'button';
                    button.addEventListener('click', () => {
                        if (pins.length >= 3 || pins.includes(key)) return;
                        picker.close();
                        pins.push(key);
                        keepPins();
                        renderPins();
                        pinHost.lastElementChild?.querySelector('input,select,button')?.focus({ preventScroll: true });
                    });
                }
            pinTrigger.disabled = pins.length >= 3;
            pinTrigger.title = pinTrigger.disabled ? 'En fazla üç hızlı filtre sabitlenebilir' : 'Hızlı filtre ekle';
            syncQuickFilters();
        }
        byId('team-filter-reset').addEventListener('click', () => {
            for (const field of [nameFilter, unitFilter, titleFilter, fromDate, toDate]) field.value = '';
            for (const field of [over, unallocated]) field.setAttribute('aria-pressed', 'false');
            applyTeamFilters();
        });
        renderPins();
    }
    const rows = [...table.querySelectorAll('[data-team-name]')];
    const scrollbox = table.closest('.gantt-table-container');
    const carried = planFilters.take(); // Newer than a dashboard link that is still in the address.
    const queryParams = new URLSearchParams(carried ? '' : location.search),
        focusWeek = queryParams.get('focus_week');
    const focusHeader = buttons.map((b) => b.closest('th')).find((h) => h.dataset.week === focusWeek);
    let focusedPerson =
        focusHeader && rows.some((row) => row.dataset.teamPersonId === queryParams.get('focus_person'))
            ? queryParams.get('focus_person')
            : null;
    const focusedRow = rows.find((row) => row.dataset.teamPersonId === focusedPerson);
    if (focusedRow) {
        nameFilter.value = JSON.stringify([focusedRow.dataset.teamPersonId]);
        fromDate.value = focusWeek;
        toDate.value = focusHeader.dataset.weekEnd;
        const status = queryParams.get('focus_status');
        if (status === 'over') over.setAttribute('aria-pressed', 'true');
        if (status === 'unallocated') unallocated.setAttribute('aria-pressed', 'true');
    }
    const textFilters = { name: nameFilter, unit: unitFilter, title: titleFilter, from: fromDate, to: toDate },
        toggleFilters = { over, unallocated };
    if (carried) {
        for (const [key, field] of Object.entries(textFilters))
            if (typeof carried[key] === 'string') field.value = carried[key];
        for (const [key, button] of Object.entries(toggleFilters))
            button.setAttribute('aria-pressed', String(carried[key] === true));
    }
    planFilters.track(() => ({
        ...Object.fromEntries(Object.entries(textFilters).map(([key, field]) => [key, field.value])),
        ...Object.fromEntries(
            Object.entries(toggleFilters).map(([key, button]) => [key, button.getAttribute('aria-pressed') === 'true']),
        ),
    }));
    function applyTeamFilters() {
        focusedPerson = null;
        syncQuickFilters();
        const pickedPeople = planSelection(nameFilter),
            pickedTitles = planSelection(titleFilter);
        const invalid = fromDate.value && toDate.value && fromDate.value > toDate.value;
        byId('team-range-msg').textContent = invalid ? 'Bitiş, başlangıçtan önce olamaz.' : '';
        toDate.setAttribute('aria-invalid', String(Boolean(invalid)));
        if (invalid) return;
        const selected = buttons
            .map((btn) => btn.closest('th'))
            .map((head, i) => {
                const inRange =
                    (!fromDate.value || head.dataset.weekEnd >= fromDate.value) &&
                    (!toDate.value || head.dataset.week <= toDate.value);
                head.classList.toggle('team-selected-week', inRange && Boolean(fromDate.value || toDate.value));
                return inRange ? i : -1;
            })
            .filter((i) => i >= 0);
        const checkOver = over.getAttribute('aria-pressed') === 'true';
        const checkUnallocated = unallocated.getAttribute('aria-pressed') === 'true';
        let count = 0;
        for (const row of rows) {
            const cells = row.querySelectorAll('.gantt-cell');
            const show =
                (!pickedPeople.length || pickedPeople.includes(row.dataset.teamPersonId)) &&
                (!unitFilter.value || JSON.parse(row.dataset.teamUnits).includes(unitFilter.value)) &&
                (!pickedTitles.length || pickedTitles.includes(row.dataset.teamTitle)) &&
                (!checkOver || selected.some((i) => cells[i].dataset.avOver === '1')) &&
                (!checkUnallocated || selected.some((i) => Number(cells[i].dataset.avUnallocated) > 0));
            row.hidden = !show;
            if (show) count++;
        }
        syncPlanChunks(table);
        byId('team-no-results').hidden = count !== 0;
        byId('team-count').textContent = count + ' / ' + rows.length + ' kişi';
        if (anchorCell?.closest('tr')?.hidden) closeDetail();
        window.refreshJoblyVisibility?.();
        window.refreshHourlyDetailVisibility?.();
        const visiblePeople = new Set(rows.filter((row) => !row.hidden).map((row) => row.dataset.teamPersonId));
        for (const row of document.querySelectorAll('[data-util-person]'))
            row.hidden = !visiblePeople.has(row.dataset.utilPerson);
        byId('team-util-empty').hidden = visiblePeople.size > 0;
    }
    for (const input of [nameFilter, unitFilter, titleFilter]) input.addEventListener('change', applyTeamFilters);
    for (const input of [fromDate, toDate]) input.addEventListener('change', applyTeamFilters);
    for (const toggle of [over, unallocated])
        toggle.addEventListener('click', () => {
            toggle.setAttribute('aria-pressed', String(toggle.getAttribute('aria-pressed') !== 'true'));
            applyTeamFilters();
        });
    teamChoices = {
        'team-name': planOptions(rows.map((r) => [r.dataset.teamPersonId, r.dataset.teamName])),
        'team-title': planOptions(rows.map((r) => [r.dataset.teamTitle, r.dataset.teamTitle])),
    };
    mountPlanMulti(nameFilter, teamChoices['team-name'], 'Kişi');
    mountPlanMulti(titleFilter, teamChoices['team-title'], 'Unvan');
    setupQuickFilters();
    applyTeamFilters();
    // Sorting by a heading (plan_columns.js). Without a comparer the usual order comes back.
    window.orderTeamRows = (compare) => {
        const order = compare ? [...rows].sort(compare) : rows,
            util = new Map([...document.querySelectorAll('[data-util-person]')].map((r) => [r.dataset.utilPerson, r]));
        // Counted first: moving a row changes how many its old group has.
        const chunks = [...table.tBodies]
            .filter((body) => Object.hasOwn(body.dataset, 'planChunk'))
            .map((body) => [body, body.rows.length]);
        let at = 0;
        for (const [body, count] of chunks) {
            body.append(...order.slice(at, at + count));
            at += count;
        }
        const end = byId('team-util-empty');
        for (const row of order) if (util.has(row.dataset.teamPersonId)) end.before(util.get(row.dataset.teamPersonId));
        document.dispatchEvent(new Event('team-order'));
        applyTeamFilters();
    };
    window.planColumns?.refresh();
    if (focusedRow)
        requestAnimationFrame(() => {
            const sticky = [...table.querySelectorAll('.month-row .sticky-col')].reduce((n, c) => n + c.offsetWidth, 0);
            scrollbox.scrollLeft +=
                focusHeader.getBoundingClientRect().left - scrollbox.getBoundingClientRect().left - sticky;
            focusHeader.classList.add('plan-focus');
            setTimeout(() => focusHeader.classList.remove('plan-focus'), 900);
        });
    for (const place of [table, byId('team-detail-scroll')])
        place.addEventListener('click', (e) => {
            const btn = e.target.closest('[data-detail]');
            const tpl = btn && availabilityDetails.template(btn.dataset.detail);
            if (!tpl) return;
            if (activeDetail === btn.dataset.detail && currentAnchor() === btn) {
                closeDetail(true);
                return;
            }
            activeDetail = btn.dataset.detail;
            anchor = btn;
            anchorCell = btn.closest('td');
            content.replaceChildren(tpl.content.cloneNode(true));
            popup.scrollTop = 0;
            positionCellPopup(popup, btn);
            close.focus({ preventScroll: true });
        });
    content.addEventListener('click', async (event) => {
        const trash = event.target.closest('[data-delete-booking]');
        if (trash && !trash.disabled) {
            const { pid, eid, week, weeklyHours, bookingType, bookingNote } = trash.closest('form').dataset;
            trash.disabled = true;
            runBookingAction('delete', [
                {
                    person_id: Number(pid),
                    engagement_id: Number(eid),
                    week_start: week,
                    expected: { hours: Number(weeklyHours), booking_type: bookingType, note: bookingNote || null },
                },
            ])
                .then(() => close.click())
                .catch((err) => {
                    trash.disabled = false;
                    showToast(err.message, 5000);
                });
            return;
        }
        const split = event.target.closest('[data-split]');
        if (!split || split.disabled) return;
        const form = split.closest('form');
        const inputs = [...form.querySelectorAll('.av-inputs input')];
        const status = form.querySelector('[role=status]');
        const cents = Math.round(Number(form.dataset.weeklyHours) * 100);
        const sequential = split.dataset.split === 'sequential';
        let limits = JSON.parse(form.dataset.dayCapacities).map((cap, i) =>
            Math.min(Math.round(cap * 100), Math.round(Number(inputs[i].max) * 100)),
        );
        if (sequential) {
            split.disabled = true;
            try {
                limits = await freeDayCents(form.dataset.pid, form.dataset.eid, form.dataset.week);
            } catch (err) {
                status.textContent = err.message;
                return;
            } finally {
                split.disabled = false;
            }
            if (!form.isConnected) return;
        }
        const portions = sequential ? splitBookingSequentially(cents, limits) : splitBookingHours(cents, limits);
        if (!portions || portions.some((part, i) => part > Math.round(Number(inputs[i].max) * 100))) {
            status.textContent = sequential
                ? overbookedText
                : 'Haftalık saat, günlük sınır aşılmadan eşit bölünemiyor.';
            repositionDetail();
            return;
        }
        inputs.forEach((input, i) => {
            input.value = (portions[i] / 100).toFixed(2).replace(/\.00$/, '');
        });
        status.textContent = 'Kaydedilmedi.';
        repositionDetail();
    });
    window.syncAvailabilityDetails = (fresh) => {
        applyTeamFilters();
        availabilityDetails.sync(fresh);
        const util = byId('team-utilization'),
            freshUtil = fresh.getElementById('team-utilization');
        if (util && freshUtil) util.replaceChildren(...freshUtil.childNodes);
        applyTeamFilters();
        refreshOpenDetail();
        window.invalidateJobly?.();
        window.refreshHourlyDetail?.();
    };
    // Loads and redraws only these people. Returns false when the whole table has to be refreshed instead.
    window.syncTeamPeople = async (personIds) => {
        const ids = [...new Set((personIds || []).map(String))],
            scale = document.querySelector('[data-grid-scale]').value;
        if (!ids.length || ids.length > 50 || scale === 'month' || scale === 'year') return false;
        const live = ids.map((id) => rows.find((row) => row.dataset.teamPersonId === id));
        if (live.includes(undefined)) return false;
        const url = new URL(location.href);
        url.searchParams.set('people', ids.join(','));
        const fresh = await fetchCurrentPage(url);
        const next = ids.map((id) => fresh.querySelector(`#av-table [data-team-person-id="${id}"]`));
        if (next.includes(null)) return false;
        const cellsOf = (list) => list.flatMap((row) => [...row.querySelectorAll('.gantt-cell')]);
        if (!syncGridCells(table, cellsOf(live), cellsOf(next))) return false;
        availabilityDetails.syncPeople(fresh, ids);
        for (const id of ids) {
            const util = document.querySelector(`[data-util-person="${id}"]`),
                freshUtil = fresh.querySelector(`[data-util-person="${id}"]`);
            if (util && freshUtil) util.replaceChildren(...freshUtil.childNodes);
        }
        window.refreshFreeTotals?.();
        window.restoreGridCopyHighlight?.();
        window.refreshJoblyPeople?.(ids);
        applyTeamFilters();
        refreshOpenDetail();
        window.refreshHourlyDetail?.();
        return true;
    };
    function refreshOpenDetail() {
        const active = activeDetail && availabilityDetails.template(activeDetail);
        if (active) content.firstElementChild.textContent = active.content.firstElementChild.textContent;
        if (active) {
            const nextForms = [...active.content.querySelectorAll('.av-daily-form')];
            content.querySelectorAll('.av-daily-form').forEach((form) => {
                const match = nextForms.find((next) => next.dataset.eid === form.dataset.eid);
                if (match) {
                    form.firstElementChild.textContent = match.firstElementChild.textContent;
                    form.dataset.weeklyHours = match.dataset.weeklyHours;
                }
            });
        }
    }
});

function consecutiveBookingTotals(weeks) {
    const totals = new Map();
    for (let i = 0; i < weeks.length;) {
        if (!weeks[i]) {
            i++;
            continue;
        }
        const id = weeks[i].id;
        let end = i + 1;
        while (weeks[end]?.id === id && weeks[end].type === weeks[i].type && !weeks[end].split) end++;
        let cents = 0;
        for (let j = i; j < end; j++) cents += Math.round(weeks[j].hours * 100);
        for (let j = i; j < end; j++) totals.set(j, cents / 100);
        i = end;
    }
    return totals;
}

document.addEventListener('DOMContentLoaded', () => {
    const mode = byId('team-view-mode'),
        grid = byId('av-table');
    if (!mode || !grid) return;
    const host = byId('team-jobly-scroll'),
        section = byId('team-jobly');
    const people = [...grid.querySelectorAll('[data-team-name]')];
    document.addEventListener('team-order', () => {
        people.splice(0, people.length, ...grid.querySelectorAll('[data-team-name]'));
        window.invalidateJobly();
    });
    const weeks = [...grid.querySelectorAll('.week-header-row [data-week]')].map((th) => th.dataset.week);
    const short = gridDay;
    const monthStart = weeks.map((w, i) => i > 0 && w.slice(0, 7) !== weeks[i - 1].slice(0, 7));
    let rendered = false,
        stale = false,
        bodies = [];
    const group = byId('jobly-group-overlaps');
    bindPlanPopover(byId('team-settings'), byId('team-settings-popup'));
    try {
        group.checked = localStorage.getItem('planner.jobly.groupOverlaps') !== 'false';
    } catch (_) {}
    group.addEventListener('change', () => {
        try {
            localStorage.setItem('planner.jobly.groupOverlaps', String(group.checked));
        } catch (_) {}
        window.invalidateJobly();
    });
    const add = (parent, tag, css, text) => {
        const el = document.createElement(tag);
        if (css) el.className = css;
        if (text !== undefined) el.textContent = text;
        parent.append(el);
        return el;
    };
    function render() {
        const left = host.scrollLeft,
            top = host.scrollTop;
        byId('jobly-display-note').textContent =
            (group.checked ? 'Çakışan işler tek kutuda.' : 'İşler kişi altında ayrı şeritlerde.') +
            ' Üzerine gelince haftalık saat ve blok toplamı görünür.' +
            (IS_ADMIN ? ' Sürükleyerek taşı veya kenarından boyutlandır. Bölmek için sağ tıkla.' : '');
        const table = document.createElement('table');
        table.className = 'jobly-grid plan-chunks';
        table.style.setProperty('--jobly-week-count', weeks.length);
        const cols = add(table, 'colgroup');
        add(cols, 'col', 'jobly-person-col');
        for (const _ of weeks) add(cols, 'col', 'jobly-week-col');
        const thead = add(table, 'thead');
        const monthHeader = add(thead, 'tr', 'jobly-month-row');
        const personHeader = add(monthHeader, 'th', 'jobly-person', 'Kişi');
        personHeader.scope = 'col';
        personHeader.rowSpan = 2;
        const monthName = new Intl.DateTimeFormat('tr-TR', { month: 'long', year: 'numeric', timeZone: 'UTC' });
        for (let i = 0; i < weeks.length;) {
            const month = weeks[i].slice(0, 7);
            let end = i + 1;
            while (end < weeks.length && weeks[end].startsWith(month)) end++;
            const th = add(monthHeader, 'th', 'jobly-month', monthName.format(new Date(month + '-01T00:00:00Z')));
            th.scope = 'colgroup';
            th.colSpan = end - i;
            i = end;
        }
        const header = add(thead, 'tr');
        weeks.forEach((w, i) => {
            const th = add(header, 'th', 'jobly-week', short(w));
            th.classList.toggle('jobly-month-start', monthStart[i]);
            th.scope = 'col';
            th.dataset.week = w;
            th.title = w;
            if (w === byId('team-filters').dataset.currentWeek) {
                th.classList.add('planner-current-week');
                th.setAttribute('aria-current', 'date');
                th.title += ' · Bu hafta';
            }
        });
        bodies = people.map((row, personIndex) => {
            const body = personBody(row, personIndex);
            table.append(body);
            return body;
        });
        const empty = add(add(add(table, 'tbody'), 'tr'), 'td', 'jobly-no-results', 'Filtrelere uygun kişi yok.');
        empty.colSpan = weeks.length + 1;
        host.replaceChildren(table);
        rendered = true;
        stale = false;
        reserveJoblyHeights(table);
        window.addColumnTools?.(table);
        window.refreshJoblyVisibility();
        host.scrollLeft = left;
        host.scrollTop = top;
    }
    function personBody(row, personIndex) {
        const body = document.createElement('tbody');
        body.dataset.planChunk = '';
        const tr = add(body, 'tr', 'team-person-start');
        tr.dataset.personIndex = personIndex;
        tr.dataset.tbPerson = row.dataset.teamPersonId;
        const person = add(tr, 'th', 'jobly-person');
        person.scope = 'row';
        const link = row.querySelector('.person-link');
        if (link) person.append(link.cloneNode(true));
        else add(person, 'span', '', row.dataset.teamName);
        add(person, 'small', '', row.dataset.teamTitle);
        const byJob = new Map();
        const slots = [...row.querySelectorAll('.gantt-cell')].map((cell, i) => {
            const jobs = [];
            for (const job of availabilityDetails.jobs(cell.dataset.avKey)) {
                const id = job.id;
                if (!(job.hours > 0)) continue;
                jobs.push(job);
                if (!byJob.has(id)) byJob.set(id, Array(weeks.length).fill(null));
                byJob.get(id)[i] = job;
            }
            return jobs.sort((a, b) => a.name.localeCompare(b.name, 'tr') || Number(a.id) - Number(b.id));
        });
        const totals = new Map([...byJob].map(([id, items]) => [id, consecutiveBookingTotals(items)]));
        function describe(job, i) {
            return `${job.name}${job.type === 'ghost' ? ' · Ghost' : ''} · ${weeks[i]} başlayan hafta: ${formatHours(job.hours)} sa · Blok toplamı: ${formatHours(totals.get(job.id).get(i))} sa`;
        }
        function fillSlot(band, label, text = '') {
            const slot = add(band, 'span', 'jobly-slot', text);
            slot.tabIndex = 0;
            slot.title = label;
            slot.setAttribute('aria-label', label);
            return slot;
        }
        const bandColor = (job) =>
            'jobly-color-' +
            (Number(job.id) % 5) +
            (job.type === 'ghost' ? ' jobly-ghost' : job.type === 'stock' ? ' jobly-stock' : '');
        const linked = (a, b) => Boolean(a && b && a.id === b.id && a.type === b.type && !b.split);
        function jobCell(line, i, occupied) {
            const td = add(line, 'td', occupied ? 'jobly-booked' : 'jobly-empty');
            td.dataset.tbWeek = weeks[i];
            td.classList.toggle('jobly-current-slot', weeks[i] === byId('team-filters').dataset.currentWeek);
            if (IS_ADMIN && !occupied) {
                td.tabIndex = 0;
                td.setAttribute('aria-label', weeks[i] + ' · Boş hafta, booking işlemleri');
            }
            return td;
        }
        function hit(band, job, i, text = '') {
            const slot = fillSlot(band, describe(job, i), text);
            slot.dataset.tbJob = job.id;
            if (IS_ADMIN && !text) {
                const list = byJob.get(job.id);
                if (!linked(list[i - 1], job)) {
                    const grip = add(slot, 'span', 'jobly-grip jobly-grip-start');
                    grip.dataset.tbDrag = 'start';
                    grip.title = 'Başlangıcı değiştir';
                }
                if (!linked(job, list[i + 1])) {
                    const grip = add(slot, 'span', 'jobly-grip jobly-grip-end');
                    grip.dataset.tbDrag = 'end';
                    grip.title = 'Bitişi değiştir';
                }
            }
            return slot;
        }
        if (!group.checked && byJob.size > 1) {
            const jobs = [...byJob.values()].sort((a, b) =>
                a.find(Boolean).name.localeCompare(b.find(Boolean).name, 'tr'),
            );
            person.rowSpan = jobs.length;
            for (const [lane, items] of jobs.entries()) {
                const line = lane === 0 ? tr : add(body, 'tr');
                line.dataset.personIndex = personIndex;
                line.dataset.tbPerson = row.dataset.teamPersonId;
                items.forEach((job, i) => {
                    const td = jobCell(line, i, job);
                    if (job) td.dataset.exportText = job.name;
                    td.classList.toggle('jobly-month-start', monthStart[i]);
                    if (!job) return;
                    td.classList.toggle('jobly-joins-prev', linked(items[i - 1], job));
                    td.classList.toggle('jobly-joins-next', linked(job, items[i + 1]));
                    const band = add(td, 'div', 'jobly-band ' + bandColor(job));
                    if (!linked(items[i - 1], job)) add(band, 'span', 'jobly-name', job.name);
                    hit(band, job, i);
                });
            }
            return body;
        }
        slots.forEach((jobs, i) => {
            const td = jobCell(tr, i, jobs.length);
            if (jobs.length) td.dataset.exportText = jobs.map((job) => job.name).join(' · ');
            td.classList.toggle('jobly-month-start', monthStart[i]);
            if (!jobs.length) return;
            if (jobs.length === 1) {
                const job = jobs[0];
                const before = slots[i - 1]?.length === 1 && linked(slots[i - 1][0], job),
                    after = slots[i + 1]?.length === 1 && linked(job, slots[i + 1][0]);
                td.classList.toggle('jobly-joins-prev', before);
                td.classList.toggle('jobly-joins-next', after);
                const band = add(td, 'div', 'jobly-band ' + bandColor(job));
                if (!before) add(band, 'span', 'jobly-name', job.name);
                hit(band, job, i);
                return;
            }
            const overlap = add(td, 'div', 'jobly-band jobly-shared');
            const visible = jobs.length > 3 ? jobs.slice(0, 2) : jobs;
            visible.forEach((job, j) => {
                if (j) add(overlap, 'span', 'jobly-separator', '·').setAttribute('aria-hidden', 'true');
                hit(overlap, job, i, job.name).classList.add('jobly-shared-name', ...bandColor(job).split(' '));
            });
            if (visible.length < jobs.length) {
                const rest = jobs.slice(visible.length);
                fillSlot(overlap, rest.map((job) => describe(job, i)).join(' | '), '+' + rest.length).classList.add(
                    'jobly-more',
                );
            }
        });
        return body;
    }
    // Redraws only these people and leaves the rest of the table as it is.
    window.refreshJoblyPeople = (ids) => {
        if (!rendered || stale) return;
        for (const id of ids) {
            const index = people.findIndex((row) => row.dataset.teamPersonId === id),
                old = bodies[index];
            if (!old) continue;
            const next = personBody(people[index], index),
                count = next.rows.length;
            const same = [old, ...bodies].find(
                (body) => body.rows.length === count && body.style.getPropertyValue('--plan-row-height'),
            );
            next.style.setProperty('--plan-rows', count);
            old.replaceWith(next);
            bodies[index] = next;
            const height = same
                ? same.style.getPropertyValue('--plan-row-height')
                : next.getBoundingClientRect().height / count + 'px';
            if (parseFloat(height)) next.style.setProperty('--plan-row-height', height);
        }
    };
    // Lane rows follow their content, so measure one person per lane count to size the chunks not shown yet.
    function reserveJoblyHeights(table) {
        const heights = new Map(),
            chunks = [...table.tBodies].filter((chunk) => Object.hasOwn(chunk.dataset, 'planChunk'));
        for (const chunk of chunks.slice(1).concat(chunks.slice(0, 1))) {
            const count = chunk.rows.length;
            if (heights.has(count)) continue;
            const height = [...chunk.rows].reduce((sum, row) => sum + row.getBoundingClientRect().height, 0);
            if (height) heights.set(count, height / count);
        }
        for (const chunk of chunks) {
            const count = chunk.rows.length;
            chunk.style.setProperty('--plan-rows', count);
            if (heights.has(count)) chunk.style.setProperty('--plan-row-height', heights.get(count) + 'px');
        }
    }
    window.refreshJoblyVisibility = () => {
        if (!rendered) return;
        let visible = false;
        for (const row of host.querySelectorAll('[data-person-index]')) {
            row.hidden = row.parentElement.hidden = people[Number(row.dataset.personIndex)].hidden;
            if (!row.hidden) visible = true;
        }
        host.querySelector('.jobly-no-results').parentElement.hidden = visible;
    };
    window.invalidateJobly = () => {
        stale = true;
        if (mode.value === 'jobly') render();
    };
    window.jumpJoblyWeek = (week) => {
        const head = [...host.querySelectorAll('th[data-week]')].find((el) => el.dataset.week === week);
        const sticky = host.querySelector('thead .jobly-person');
        if (!head || !sticky) return;
        host.scrollLeft += head.getBoundingClientRect().left - sticky.getBoundingClientRect().right;
        head.classList.add('plan-focus');
        setTimeout(() => head.classList.remove('plan-focus'), 900);
    };
    const feedback = byId('jobly-hour-detail');
    function showHours(event) {
        const slot = event.target.closest('.jobly-slot');
        if (slot) feedback.textContent = slot.getAttribute('aria-label');
    }
    host.addEventListener('mouseover', showHours);
    host.addEventListener('focusin', showHours);
    mode.value = 'hourly';
    function applyTeamMode() {
        const jobly = mode.value === 'jobly';
        const util = mode.value === 'utilization';
        const detail = mode.value === 'detail';
        setPlannerReadonly(((jobly || detail) && !IS_ADMIN) || util);
        byId('team-hourly-grid').hidden = jobly || util || detail;
        byId('team-hourly-note').hidden = jobly || util || detail;
        section.hidden = !jobly;
        byId('team-hourly-detail').hidden = !detail;
        if (detail) window.refreshHourlyDetail?.();
        byId('team-utilization').hidden = !util;
        document.body.classList.toggle('team-utilization-mode', util);
        if (jobly || util) byId('av-popup-close').click();
        if (jobly && (!rendered || stale)) render();
    }
    mode.addEventListener('change', () => {
        teamFormatPreferences.remember(mode.value);
        applyTeamMode();
    });
    function restoreRememberedMode() {
        const stored = teamFormatPreferences.read();
        const option = [...mode.options].find((item) => item.value === stored && !item.disabled);
        mode.value = option?.value || 'hourly';
        applyTeamMode();
    }
    // Wait until Hourly Detail has registered its renderer; the one-time undo restore wins.
    setTimeout(() => {
        let previous = null;
        try {
            previous = JSON.parse(sessionStorage.getItem('planner.typeFilterTeamView'));
            sessionStorage.removeItem('planner.typeFilterTeamView');
        } catch (_) {}
        if (
            previous?.path === location.pathname + location.search &&
            [...mode.options].some((option) => option.value === previous.value && !option.disabled)
        ) {
            mode.value = previous.value;
            applyTeamMode();
            return;
        }
        if (
            !new URLSearchParams(location.search).has('focus_week') &&
            !window.teamFormatRestoredAfterUndo &&
            teamFormatPreferences.enabled()
        )
            restoreRememberedMode();
    }, 0);
    window.addEventListener('pageshow', (event) => {
        if (event.persisted) restoreRememberedMode();
    });
});
