// ============ THEME ============
function getTheme() {
    return document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light';
}
function setTheme(t) {
    document.documentElement.dataset.theme = t;
    try {
        localStorage.setItem('theme', t);
    } catch (_) {}
}
(function () {
    document.documentElement.setAttribute('data-theme', getTheme());
})();
document.addEventListener('DOMContentLoaded', function () {
    setTheme(getTheme());
});

// ============ SIDEBAR ============
function toggleSidebar() {
    var sb = document.getElementById('sidebar');
    if (!sb) return;
    if (window.innerWidth <= 768) sb.classList.toggle('mobile-open');
    else {
        const closed = sb.classList.toggle('collapsed');
        try {
            localStorage.setItem('planner.sidebar', closed ? 'collapsed' : 'open');
        } catch (_) {}
    }
}
document.addEventListener('click', function (e) {
    var sb = document.getElementById('sidebar');
    if (
        sb &&
        window.innerWidth <= 768 &&
        sb.classList.contains('mobile-open') &&
        !sb.contains(e.target) &&
        !e.target.closest('.mobile-menu-btn')
    )
        sb.classList.remove('mobile-open');
});

// The pill glides to the other side at once; the page follows as soon as it is loaded.
document.addEventListener('DOMContentLoaded', () => {
    const nav = byId('side-switch');
    if (!nav) return;
    const side = nav.dataset.side;
    nav.addEventListener('click', (event) => {
        const link = event.target.closest('a');
        if (!link || event.button || event.ctrlKey || event.metaKey || event.shiftKey || dailyDirty.size) return;
        if (link.hasAttribute('aria-current') && !nav.dataset.moving) {
            event.preventDefault();
            return;
        }
        nav.dataset.moving = 'true';
        nav.dataset.side = link === nav.firstElementChild ? 'plan' : 'hub';
    });
    window.addEventListener('pageshow', (event) => {
        if (event.persisted) {
            delete nav.dataset.moving;
            nav.dataset.side = side;
        }
    });
});

// ============ FILTER ============
function filterManageList(q, listId) {
    var list = document.getElementById(listId);
    if (!list) return;
    q = q.toLowerCase().trim();
    var items = list.querySelectorAll('.manage-item');
    for (var i = 0; i < items.length; i++) {
        items[i].style.display = items[i].textContent.toLowerCase().indexOf(q) >= 0 ? '' : 'none';
    }
}

// ============ TOAST ============
// Notifications pile up like cards, newest in front; pointing at the pile fans it out and pauses its timers.
const toastStack = (() => {
    const items = [],
        LIMIT = 5;
    let host = null,
        open = false;
    function layout() {
        let above = 0;
        items.forEach((item, i) => {
            item.node.dataset.depth = Math.min(i, 3);
            item.node.style.setProperty('--i', i);
            item.node.style.setProperty('--above', above + 'px');
            item.node.style.zIndex = 50 - i;
            above += item.size + 10;
        });
        if (!host) return;
        host.style.setProperty('--front', (items[0]?.size || 0) + 'px');
        host.style.height = items.length
            ? (open ? above : items[0].size + Math.min(items.length - 1, 2) * 13) + 'px'
            : 0;
    }
    function start(item) {
        item.since = performance.now();
        item.timer = setTimeout(() => remove(item), item.left);
    }
    function pause(item) {
        clearTimeout(item.timer);
        item.left = Math.max(900, item.left - (performance.now() - item.since));
    }
    function fan(value) {
        if (open === value) return;
        open = value;
        host.classList.toggle('open', open);
        items.forEach(open ? pause : start);
        layout();
    }
    function remove(item) {
        const index = items.indexOf(item);
        if (index < 0) return;
        clearTimeout(item.timer);
        items.splice(index, 1);
        item.node.classList.add('toast-leave');
        setTimeout(() => item.node.remove(), 260);
        if (!items.length) {
            open = false;
            host.classList.remove('open');
        }
        layout();
    }
    function add(node, duration) {
        if (!host) {
            host = document.createElement('div');
            host.className = 'toast-stack';
            host.setAttribute('role', 'region');
            host.setAttribute('aria-label', 'Bildirimler');
            host.setAttribute('aria-live', 'polite');
            host.addEventListener('pointerenter', () => fan(true));
            host.addEventListener('pointerleave', () => {
                if (!host.contains(document.activeElement)) fan(false);
            });
            host.addEventListener('focusin', () => fan(true));
            host.addEventListener('focusout', (event) => {
                if (!host.contains(event.relatedTarget) && !host.matches(':hover')) fan(false);
            });
            document.body.append(host);
        }
        const item = { node, left: duration };
        node.classList.add('toast', 'toast-enter');
        node.dataset.depth = 0;
        host.prepend(node);
        item.size = node.offsetHeight;
        items.unshift(item);
        while (items.length > LIMIT) remove(items.at(-1));
        layout();
        node.offsetWidth;
        node.classList.remove('toast-enter');
        if (!open) start(item);
        else item.since = performance.now();
        return {
            remove: () => remove(item),
            expire(ms) {
                if (!items.includes(item)) return;
                if (!open) pause(item);
                item.left = ms;
                if (!open) start(item);
                layout();
            },
        };
    }
    return { add };
})();
function showToast(msg, dur) {
    const node = document.createElement('div');
    node.textContent = msg;
    return toastStack.add(node, dur || 2600);
}

let selectedCells = [],
    dragging = false,
    workload = [],
    previewToken = 0,
    saving = false;
const byId = (id) => document.getElementById(id);
const hourFormat = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 2 });
const formatHours = (h) => hourFormat.format(Number(h));

// A day in the headings of the grids, as chosen in the personal settings; grid_day() in access.py writes the same.
const SHORT_MONTHS = ['Oca', 'Şub', 'Mar', 'Nis', 'May', 'Haz', 'Tem', 'Ağu', 'Eyl', 'Eki', 'Kas', 'Ara'];
const gridDay = (day) =>
    document.documentElement.dataset.dates === 'mon'
        ? SHORT_MONTHS[Number(day.slice(5, 7)) - 1] + ' ' + day.slice(8, 10)
        : day.slice(8, 10) + '/' + day.slice(5, 7);
// Inside a Hub group that works like the plan, the pages and their data live under /g/<group>.
const appRoot = document.documentElement.dataset.root || '';
// A page left open keeps running its old scripts after an update; say so once.
let updateNoticed = false;
function noticeUpdate(response) {
    const now = response.headers.get('X-App-Version');
    if (updateNoticed || !now || now === document.documentElement.dataset.version) return;
    updateNoticed = true;
    setTimeout(() => showToast('Uygulama güncellendi. İşin bitince sayfayı yenile (F5).', 9000), 1500);
}
async function api(path, payload) {
    const response = await fetch(
        path.startsWith('/api/') ? appRoot + path : path,
        payload === undefined
            ? { cache: 'no-store' }
            : {
                  method: 'POST',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify(payload),
              },
    );
    noticeUpdate(response);
    const data = await response.json().catch(() => ({}));
    if (!response.ok || !data.success)
        throw Object.assign(new Error(data.error || 'İşlem tamamlanamadı. Tekrar deneyin.'), {
            stale: data.stale === true,
            over: data.over,
        });
    return data;
}
function clearSelection() {
    for (const cell of selectedCells) cell.classList.remove('cell-selected');
    selectedCells = [];
}
function addToSelection(cell) {
    if (!selectedCells.includes(cell)) {
        selectedCells.push(cell);
        cell.classList.add('cell-selected');
    }
}
function restoreGridScroll() {
    const containers = Array.from(document.querySelectorAll('.gantt-table-container'));
    const key = 'grid-scroll:' + location.pathname + location.search;
    try {
        const saved = JSON.parse(sessionStorage.getItem(key));
        sessionStorage.removeItem(key);
        if (saved)
            requestAnimationFrame(() => {
                containers.forEach((el, i) => {
                    el.scrollLeft = saved.left[i] || 0;
                    el.scrollTop = saved.vertical?.[i] || 0;
                });
                window.scrollTo(0, saved.top);
                if (saved.engagement) {
                    const anchor = [...document.querySelectorAll('.assign-trigger')].find(
                        (el) => el.dataset.engagement === saved.engagement && el.getClientRects().length,
                    );
                    const box = anchor?.closest('.gantt-table-container');
                    if (box) {
                        const rect = box.getBoundingClientRect();
                        const y = Math.min(rect.bottom - 24, Math.max(rect.top + 68, saved.anchorY));
                        box.scrollTop += anchor.getBoundingClientRect().top - y;
                    }
                }
            });
    } catch (_) {}
}
// The page is ready: the outline fades into it and the waiting card goes with it.
function revealPage() {
    document.body.classList.remove('scale-preparing');
    document.documentElement.classList.remove('view-pending');
    document.querySelector('.view-wait')?.remove();
    for (const outline of document.querySelectorAll('.page-skeleton:not(.sk-leaving)')) {
        if (Number(getComputedStyle(outline).opacity) < 0.5) {
            outline.remove();
            continue;
        }
        outline.classList.add('sk-leaving');
        setTimeout(() => outline.remove(), 220);
    }
}
function refreshGrid(anchor = null) {
    try {
        sessionStorage.setItem(
            'grid-scroll:' + location.pathname + location.search,
            JSON.stringify({
                left: Array.from(document.querySelectorAll('.gantt-table-container'), (el) => el.scrollLeft),
                vertical: Array.from(document.querySelectorAll('.gantt-table-container'), (el) => el.scrollTop),
                top: window.scrollY,
                engagement: anchor?.dataset.engagement,
                anchorY: anchor?.getBoundingClientRect().top,
            }),
        );
    } catch (_) {}
    planFilters.carry();
    window.showPageWait?.('Güncelleniyor…', pageSkeleton.kind(location.pathname));
    location.reload();
}
async function fetchCurrentPage(url = location.href) {
    const response = await fetch(url, { cache: 'no-store' });
    if (!response.ok || response.redirected) throw new Error('Tablo güncellenemedi. Sayfayı yenile.');
    return new DOMParser().parseFromString(await response.text(), 'text/html');
}
function flashChanged(nodes, name = 'cell-changed') {
    // Enough to catch the eye after an edit; a whole-plan change does not need to light up.
    if (!nodes.length || nodes.length > 200) return;
    nodes.forEach((node) => node.classList.add(name));
    setTimeout(() => nodes.forEach((node) => node.classList.remove(name)), 1600);
}
// Applies a saved change without reloading: only engagement blocks whose people changed are replaced.
// Returns false when the current view cannot be patched safely, and the caller then reloads the page.
async function updatePlanInPlace() {
    const field = document.querySelector('[data-grid-scale]'),
        team = byId('av-table');
    if (!field || field.value === 'month' || field.value === 'year') return false;
    if (!team && (field.value === 'day' || [...dailyExpanded.values()].some((weeks) => weeks.size))) return false;
    const incoming = await fetchCurrentPage(),
        swaps = [];
    const live = [...document.querySelectorAll('.gantt-table:not(.engagement-total-grid):not(.hourly-detail-view)')],
        fresh = [...incoming.querySelectorAll('.gantt-table')];
    if (live.length !== fresh.length) return false;
    const people = (body) =>
        [...body.querySelectorAll('tr')].map(
            (row) => row.querySelector('[data-person-id]')?.dataset.personId || row.dataset.teamPersonId || '-',
        );
    for (const [i, table] of live.entries()) {
        const before = [...table.tBodies],
            after = [...fresh[i].tBodies];
        if (before.length !== after.length) return false;
        for (const [k, body] of before.entries()) {
            if (people(body).join() === people(after[k]).join()) continue;
            const id = body.querySelector('[data-plan-id]')?.dataset.planId;
            if (
                !Object.hasOwn(body.dataset, 'planChunk') ||
                !id ||
                id !== after[k].querySelector('[data-plan-id]')?.dataset.planId ||
                field.value !== 'week'
            )
                return false;
            swaps.push([body, after[k], table]);
        }
    }
    const added = swapBlocks(swaps, people);
    await syncRenderedGrids(incoming); // Not inside the optional call below: it would be skipped on engagement pages.
    window.syncAvailabilityDetails?.(incoming);
    flashChanged(added, 'row-added');
    return true;
}
// Puts freshly loaded engagement blocks in the place of the old ones and returns the rows of people who are new there.
function swapBlocks(swaps, people) {
    const added = [];
    const pairs = swaps.map(([body, source, table]) => {
        const known = new Set(people(body)),
            next = document.importNode(source, true);
        body.replaceWith(next);
        gridColumnCache.delete(table);
        if (IS_ADMIN) makeCellsFocusable(next);
        for (const row of next.rows) {
            const pid = row.querySelector('[data-person-id]')?.dataset.personId;
            if (pid && !known.has(pid)) added.push(row);
        }
        return [body, next];
    });
    if (pairs.length) window.replacePlanRows?.(pairs);
    return added;
}
// The same for a change of which the engagements and people are known: only their rows are loaded, not the whole plan.
// Returns false when that is not enough, and the caller then takes updatePlanInPlace().
async function updatePlanBlocks({ engagements, people: changed }) {
    if (
        byId('av-table') ||
        document.querySelector('[data-grid-scale]')?.value !== 'week' ||
        !document.querySelector('[data-plan-chunk] [data-plan-id]') ||
        [...dailyExpanded.values()].some((weeks) => weeks.size)
    )
        return false;
    const jobs = new Set(engagements.map(String)),
        jobOf = (body) => body.querySelector('[data-plan-id]')?.dataset.planId,
        personOf = (row) => row.querySelector('[data-person-id]')?.dataset.personId,
        blocks = (table) => [...table.tBodies].filter((body) => jobs.has(jobOf(body)));
    const live = [...document.querySelectorAll('.gantt-table:not(.engagement-total-grid):not(.hourly-detail-view)')];
    const ids = new Set(changed.map(String));
    for (const table of live)
        for (const body of blocks(table)) for (const row of body.rows) if (personOf(row)) ids.add(personOf(row));
    if (!ids.size || ids.size > 50) return false;
    const url = new URL(location.href);
    url.searchParams.set('people', [...ids].join(','));
    const incoming = await fetchCurrentPage(url),
        fresh = [...incoming.querySelectorAll('.gantt-table')];
    if (live.length !== fresh.length) return false;
    const swaps = [],
        pairs = [];
    for (const [i, table] of live.entries()) {
        const before = blocks(table),
            after = blocks(fresh[i]);
        if (before.map(jobOf).join() !== after.map(jobOf).join()) return false;
        before.forEach((body, k) => swaps.push([body, after[k], table]));
        // The other work of these people keeps its rows; only colours and free hours change there.
        const key = (row) => row.dataset.planId + ':' + personOf(row);
        const others = (root) =>
            [...root.querySelectorAll('tbody tr[data-plan-id]')].filter(
                (row) => !jobs.has(row.dataset.planId) && ids.has(personOf(row)),
            );
        const mine = new Map(others(table).map((row) => [key(row), row])),
            next = others(fresh[i]);
        if (next.length !== mine.size || next.some((row) => !mine.has(key(row)))) return false;
        const cells = (root, rows) => [
            ...root.querySelectorAll('.totals-row .week-total-cell'),
            ...rows.flatMap((row) => [...row.querySelectorAll('.gantt-cell')]),
        ];
        const from = cells(
                table,
                next.map((row) => mine.get(key(row))),
            ),
            to = cells(fresh[i], next);
        if (from.length !== to.length) return false;
        pairs.push([table, from, to]);
    }
    if (!swaps.length) return false;
    const added = swapBlocks(swaps, (body) => [...body.rows].map((row) => personOf(row) || '-'));
    for (const pair of pairs) if (!syncGridCells(...pair)) return false;
    window.restoreGridCopyHighlight?.();
    window.refreshEngagementTotals?.(incoming);
    flashChanged(added, 'row-added');
    return true;
}
// A button that shows it is working: a turning ring before its text, until the returned function is called.
function busyButton(button, text) {
    const face = [...button.childNodes],
        ring = document.createElement('i');
    ring.className = 'export-ring';
    ring.setAttribute('aria-hidden', 'true');
    button.replaceChildren(ring, ' ' + text);
    button.setAttribute('aria-busy', 'true');
    button.disabled = true;
    return () => {
        button.replaceChildren(...face);
        button.removeAttribute('aria-busy');
    };
}
async function refreshAfterChange(message, anchor = null, change = null) {
    let done = false;
    try {
        done = document.querySelector('[data-grid-scale]')
            ? (change && (await updatePlanBlocks(change).catch(() => false))) || (await updatePlanInPlace())
            : await swapContent('.content-area');
    } catch (_) {}
    if (done) {
        showToast(message);
        return true;
    }
    rememberExpandedDays();
    refreshGrid(anchor);
    return false;
}
// For pages without a plan grid. Their handlers are on the document, so new markup keeps working.
async function swapContent(selector) {
    const incoming = await fetchCurrentPage(),
        live = document.querySelector(selector),
        next = incoming.querySelector(selector);
    if (!live || !next) return false;
    const open = [...live.querySelectorAll('details')].map((node) => node.open);
    live.replaceChildren(...next.childNodes);
    live.querySelectorAll('details').forEach((node, i) => {
        if (open[i]) node.open = true;
    });
    const menu = document.querySelector('.sidebar-nav'),
        freshMenu = incoming.querySelector('.sidebar-nav');
    if (menu && freshMenu) menu.replaceChildren(...freshMenu.childNodes);
    return true;
}
async function syncRenderedGrids(incoming = null) {
    incoming ||= await fetchCurrentPage();
    const fresh = [...incoming.querySelectorAll('.gantt-table')];
    const tables = [...document.querySelectorAll('.gantt-table:not(.engagement-total-grid):not(.hourly-detail-view)')];
    if (fresh.length !== tables.length) throw new Error('Tablo yapısı değişti. Sayfayı yenile.');
    tables.forEach((table, t) => {
        const selector = 'tbody .gantt-cell, .totals-row .week-total-cell';
        const liveCells = [...table.querySelectorAll(selector)],
            newCells = [...fresh[t].querySelectorAll(selector)];
        syncGridCells(table, liveCells, newCells);
    });
    window.refreshFreeTotals?.();
    window.restoreGridCopyHighlight?.();
    window.refreshEngagementTotals?.(incoming);
    return incoming;
}
// Updates existing cells from freshly loaded ones. Returns false if they are not the same cells.
function syncGridCells(table, liveCells, newCells) {
    if (
        liveCells.length !== newCells.length ||
        liveCells.some((cell, i) =>
            ['personId', 'engagementId', 'week'].some((key) => cell.dataset[key] !== newCells[i].dataset[key]),
        )
    )
        return false;
    const views = dailyExpanded.get(table),
        expanded = new Map();
    if (views)
        for (const [week, view] of views) for (const item of view.items) expanded.set(item.cell, { week, view, item });
    const changed = [];
    const container = table.closest('.gantt-table-container'),
        left = container.scrollLeft,
        top = container.scrollTop;
    liveCells.forEach((cell, i) => {
        const next = newCells[i],
            entry = expanded.get(cell);
        for (const [key, value] of Object.entries(next.dataset)) cell.dataset[key] = value;
        if (!next.hasAttribute('data-av-key')) delete cell.dataset.avKey;
        cell.title = next.title;
        if (cell.hasAttribute('aria-label') && cell.dataset.personId)
            cell.setAttribute(
                'aria-label',
                cell.dataset.week +
                    ' — ' +
                    cell.dataset.hours +
                    ' saat' +
                    (Number(cell.dataset.bookingMissing) > 0
                        ? ' · ' + formatHours(cell.dataset.bookingMissing) + ' saat henüz günlere dağıtılmadı'
                        : ''),
            );
        if (entry) {
            entry.item.className = next.className;
            cell.classList.toggle('booking-unallocated', next.classList.contains('booking-unallocated'));
            entry.item.children = [...next.childNodes];
            if (cell.classList.contains('week-expanded-total'))
                cell.replaceChildren(...entry.item.children.map((node) => node.cloneNode(true)));
            else if (cell.hasAttribute('data-av-daily') && !cell.classList.contains('grid-day-pending'))
                cell.replaceChildren(viewDayCell(cell, entry.week, entry.view.data));
            else if (cell.dataset.personId) {
                const key = dayKey(cell.dataset.personId, cell.dataset.engagementId, entry.week);
                const record = entry.view.data.rows?.[cell.dataset.personId + ':' + cell.dataset.engagementId];
                if (record) refreshDailyRow(table, entry.week, key, dailyDirty.get(key)?.daily || record.daily);
            }
        } else {
            if (cell.textContent.trim() !== next.textContent.trim() && cell.matches('.gantt-cell')) changed.push(cell);
            cell.className = next.className;
            cell.replaceChildren(...next.childNodes);
        }
    });
    container.scrollLeft = left;
    container.scrollTop = top;
    flashChanged(changed);
    return true;
}
// Engagement Planı and unit pages: loads only these people's rows plus the week totals.
// Returns false when rows were added or removed, or in summary scales; the whole table is then refreshed.
async function syncPlanPeople(personIds) {
    const ids = [...new Set((personIds || []).map(String))],
        scale = document.querySelector('[data-grid-scale]')?.value;
    if (
        !document.querySelector('[data-plan-chunk] [data-plan-id]') ||
        !ids.length ||
        ids.length > 50 ||
        !['week', 'day', 'free'].includes(scale)
    )
        return false;
    const url = new URL(location.href);
    url.searchParams.set('people', ids.join(','));
    const incoming = await fetchCurrentPage(url);
    const live = [...document.querySelectorAll('.gantt-table:not(.engagement-total-grid):not(.hourly-detail-view)')],
        fresh = [...incoming.querySelectorAll('.gantt-table')];
    if (live.length !== fresh.length) return false;
    const wanted = new Set(ids),
        key = (row) => row.dataset.planId + ':' + row.querySelector('[data-person-id]')?.dataset.personId,
        pairs = [];
    for (const [i, table] of live.entries()) {
        const mine = new Map(
            [...table.querySelectorAll('tbody tr[data-plan-id]')]
                .filter((row) => wanted.has(row.querySelector('[data-person-id]')?.dataset.personId))
                .map((row) => [key(row), row]),
        );
        const next = [...fresh[i].querySelectorAll('tbody tr[data-plan-id]')].filter((row) =>
            row.querySelector('[data-person-id]'),
        );
        if (next.length !== mine.size || next.some((row) => !mine.has(key(row)))) return false;
        const cells = (head, rows) => [
            ...head.querySelectorAll('.totals-row .week-total-cell'),
            ...rows.flatMap((row) => [...row.querySelectorAll('.gantt-cell')]),
        ];
        pairs.push([
            table,
            cells(
                table,
                next.map((row) => mine.get(key(row))),
            ),
            cells(fresh[i], next),
        ]);
    }
    if (pairs.some(([, a, b]) => a.length !== b.length)) return false;
    for (const pair of pairs) if (!syncGridCells(...pair)) return false;
    window.refreshFreeTotals?.();
    window.restoreGridCopyHighlight?.();
    window.refreshEngagementTotals?.(incoming);
    return true;
}
const syncPeople = (personIds) =>
    window.syncTeamPeople ? window.syncTeamPeople(personIds) : syncPlanPeople(personIds);
// After a save only the changed people are loaded again; the whole table is the fallback.
async function syncAfterSave(personIds) {
    if (await syncPeople(personIds)) return;
    const fresh = await syncRenderedGrids();
    window.syncAvailabilityDetails?.(fresh);
}
function openCellEdit(cell) {
    if (!IS_ADMIN || saving || cell.closest('[data-read-only]') || cell.classList.contains('grid-expanded-cell'))
        return;
    if (selectedCells.includes(cell) && byId('cell-popup').style.display === 'block') return;
    clearSelection();
    addToSelection(cell);
    openMultiCellEdit();
}
const bookingTypeNames = { final: 'Final', ghost: 'Ghost', stock: 'Stok sayımı' };
let editorNoteChanged = false;
function bookingDefaultType() {
    try {
        const value = sessionStorage.getItem('planner.bookingType');
        if (Object.hasOwn(bookingTypeNames, value)) return value;
    } catch (_) {}
    return 'final';
}
function cellBookingMeta(cell) {
    return { booking_type: cell.dataset.bookingType || 'final', note: cell.dataset.bookingNote || null };
}
function setupBookingMetadata(records) {
    const type = byId('cell-booking-type'),
        note = byId('cell-booking-note');
    const types = new Set(records.map((r) => r.booking_type)),
        notes = new Set(records.map((r) => r.note || ''));
    type.value = types.size > 1 ? 'keep' : records[0].booking_type;
    note.value = notes.size === 1 ? records[0].note || '' : '';
    note.placeholder = notes.size > 1 ? 'Birden fazla not · yazmazsan korunur' : 'Kısa not ekle…';
    editorNoteChanged = false;
}
function bookingViewScope() {
    const kinds = window.planVisibleBookingTypes?.();
    return kinds && kinds.length < 3 ? { visible_types: kinds } : {};
}
function bookingMetaEdits() {
    const type = byId('cell-booking-type').value;
    return {
        ...(type !== 'keep' ? { booking_type: type } : {}),
        ...(editorNoteChanged ? { note: byId('cell-booking-note').value } : {}),
    };
}
document.addEventListener('DOMContentLoaded', () => {
    byId('cell-booking-note')?.addEventListener('input', () => {
        editorNoteChanged = true;
    });
    byId('cell-booking-type')?.addEventListener('change', (event) => {
        try {
            if (event.target.value !== 'keep') sessionStorage.setItem('planner.bookingType', event.target.value);
        } catch (_) {}
    });
});
async function openMultiCellEdit() {
    if (!selectedCells.length || saving) return;
    editingDay = null;
    setBookingEditorMode(false);
    const first = selectedCells[0],
        input = byId('cell-hours');
    const token = ++previewToken;
    workload = [];
    input.value = input.dataset.initial = first.dataset.hours || '0';
    syncBookingTools(true);
    setupBookingMetadata(
        selectedCells.map((cell) =>
            Number(cell.dataset.hours) > 0 ? cellBookingMeta(cell) : { booking_type: bookingDefaultType(), note: null },
        ),
    );
    byId('cell-popup-title').textContent = selectedCells.length + ' hafta seçili';
    byId('booking-workload').textContent = 'Diğer booking’ler yükleniyor…';
    byId('cell-save').disabled = byId('cell-clear').disabled = true;
    showBookingEditor(selectedCells[selectedCells.length - 1]);
    const params = new URLSearchParams({
        person_id: first.dataset.personId,
        engagement_id: first.dataset.engagementId,
    });
    for (const cell of selectedCells) params.append('week', cell.dataset.week);
    try {
        if (bookingViewScope().visible_types) params.set('types', bookingViewScope().visible_types.join(','));
        const data = await api('/api/booking/workload?' + params.toString());
        if (token !== previewToken) return;
        if (data.weeks.some((row) => row.hidden)) {
            byId('booking-workload').textContent =
                'Seçimde filtreyle gizlenmiş bir booking var. Tipini görünür yapıp tekrar dene.';
            repositionBookingEditor();
            return;
        }
        workload = data.weeks;
        byId('cell-popup-title').textContent = data.person + ' · ' + data.engagement;
        byId('cell-save').disabled = byId('cell-clear').disabled = false;
        syncBookingTools(false);
        renderWorkload();
    } catch (err) {
        if (token === previewToken) {
            byId('booking-workload').textContent = err.message;
            repositionBookingEditor();
        }
    }
}
function renderWorkload() {
    if (!workload.length) return;
    const target = byId('booking-workload'),
        input = byId('cell-hours');
    const scrollTop = target.scrollTop;
    target.replaceChildren();
    for (const row of workload) {
        const box = document.createElement('div'),
            title = document.createElement('strong'),
            detail = document.createElement('div');
        const total = Math.round((row.total + Number(input.value)) * 100) / 100;
        const gap = Math.round((row.capacity - total) * 100) / 100;
        box.className =
            gap < 0 ? 'load-red' : row.capacity > 0 && total >= row.capacity * 0.85 ? 'load-yellow' : 'load-green';
        title.textContent =
            row.label +
            ': ' +
            formatHours(total) +
            ' / ' +
            formatHours(row.capacity) +
            ' sa · ' +
            formatHours(Math.abs(gap)) +
            (gap < 0 ? ' sa aşım' : ' sa boş');
        detail.textContent =
            'Mevcut bu iş: ' +
            formatHours(row.own) +
            ' sa. Diğer işler: ' +
            (row.others.map((b) => b.name + ' (' + formatHours(b.hours) + ' sa)').join(', ') || 'yok');
        box.append(title, detail);
        if (row.off) {
            const off = document.createElement('p');
            off.className = 'load-off';
            off.textContent = row.off;
            box.append(off);
        }
        if (row.unallocated > 0) {
            const note = document.createElement('p');
            note.textContent =
                'Bu hafta ' +
                formatHours(row.unallocated) +
                ' sa henüz günlere dağıtılmadı; görünen günlük boşluk kesin değil.';
            box.append(note);
        }
        target.append(box);
    }
    target.scrollTop = scrollTop;
    repositionBookingEditor();
}
function closeCellPopup() {
    if (saving) return;
    const oldGrid = editingDay?.closest('.gantt-table-container');
    previewToken++;
    workload = [];
    editingDay = null;
    byId('cell-popup').style.display = 'none';
    clearSelection();
    oldGrid?.dispatchEvent(new Event('refresh-daily-viewport'));
}
async function saveCellEdit() {
    const field = byId('cell-hours');
    if (saving || !workload.length) return;
    if (editingDay) {
        if (!field.value || !field.checkValidity()) {
            field.reportValidity();
            return;
        }
        const tile = editingDay;
        applyDay(tile, Number(field.value), bookingMetaEdits());
        closeCellPopup();
        tile.focus({ preventScroll: true });
        return;
    }
    if (!selectedCells.length) return;
    if (afterDays(saveCellEdit)) return;
    if (!field.value || !field.checkValidity()) {
        field.reportValidity();
        return;
    }
    saving = true;
    byId('cell-save').disabled = byId('cell-clear').disabled = true;
    try {
        const result = await api('/api/booking/bulk', {
            bookings: selectedCells.map((cell) => ({
                person_id: Number(cell.dataset.personId),
                engagement_id: Number(cell.dataset.engagementId),
                week_start: cell.dataset.week,
                hours: Number(field.value),
                expected: { hours: Number(cell.dataset.hours || 0), ...cellBookingMeta(cell) },
                ...bookingMetaEdits(),
                ...bookingViewScope(),
            })),
        });
        try {
            await syncAfterSave(selectedCells.map((cell) => cell.dataset.personId));
        } catch (_) {
            showToast('Kaydedildi. Güncel tablo için sayfayı yenile.', 5000);
        }
        showBookingUndo(result.undo_token);
        saving = false;
        closeCellPopup();
    } catch (err) {
        showToast(err.message, err.stale ? 9000 : 5000);
        if (err.stale) await showLatestBookings();
    } finally {
        saving = false;
        byId('cell-save').disabled = byId('cell-clear').disabled = false;
    }
}
// Someone else changed the booking first: show the current plan instead of the outdated editor.
async function showLatestBookings() {
    try {
        const fresh = await syncRenderedGrids();
        window.syncAvailabilityDetails?.(fresh);
    } catch (_) {
        showToast('Tablo güncellenemedi. Sayfayı yenile.', 9000);
    }
    saving = false;
    closeCellPopup();
}
function clearCell() {
    byId('cell-hours').value = '0';
    saveCellEdit();
}
const bookedCells = () => selectedCells.filter((cell) => Number(cell.dataset.hours) > 0);
// Weekly editor only: shown when the selection holds a booking. Days have their own buttons.
function syncBookingTools(busy) {
    const tools = byId('cell-booking-tools'),
        count = editingDay ? 0 : bookedCells().length;
    tools.hidden = !count;
    for (const button of tools.querySelectorAll('button')) button.disabled = busy;
    byId('cell-delete-label').textContent = count > 1 ? `${count} haftayı sil` : 'Sil';
}
// Deletes bookings or spreads them over the days, then refreshes only what changed. rows: [{person_id, engagement_id,
// week_start, ...}]
async function runBookingAction(action, rows) {
    const result = await api('/api/booking/action', {
        action,
        bookings: rows.map((row) => ({ ...row, ...bookingViewScope() })),
    });
    try {
        await syncAfterSave(rows.map((row) => row.person_id));
    } catch (_) {
        showToast('Kaydedildi. Güncel tablo için sayfayı yenile.', 5000);
    }
    const text =
        action === 'delete'
            ? result.done > 1
                ? `${result.done} haftalık booking silindi.`
                : 'Booking silindi.'
            : result.done > 1
              ? `${result.done} hafta günlere dağıtıldı.`
              : 'Saatler günlere dağıtıldı.';
    if (result.undo_token) showBookingUndo(result.undo_token, text);
    else showToast('Saatler zaten bu şekilde dağıtılmış.');
    if (result.skipped.length)
        showToast(
            action === 'sequential'
                ? `Overbooking olan hafta atlandı: ${result.skipped.join(', ')}. Bu haftaların dağılımını elle ayarlaman önerilir.`
                : `Dağıtılamayan hafta atlandı: ${result.skipped.join(', ')}`,
            9000,
        );
}
async function runCellAction(action) {
    const field = byId('cell-hours'),
        cells = bookedCells();
    if (saving || !workload.length || !cells.length || afterDays(() => runCellAction(action))) return;
    const spread = action !== 'delete',
        changed = spread && field.value !== field.dataset.initial;
    if (changed && (!field.value || !field.checkValidity())) {
        field.reportValidity();
        return;
    }
    saving = true;
    byId('cell-save').disabled = true;
    syncBookingTools(true);
    try {
        // An edited hour, type or note is saved together with the days.
        await runBookingAction(
            action,
            cells.map((cell) => ({
                person_id: Number(cell.dataset.personId),
                engagement_id: Number(cell.dataset.engagementId),
                week_start: cell.dataset.week,
                expected: { hours: Number(cell.dataset.hours), ...cellBookingMeta(cell) },
                ...(changed ? { hours: Number(field.value) } : {}),
                ...(spread ? bookingMetaEdits() : {}),
            })),
        );
        saving = false;
        closeCellPopup();
    } catch (err) {
        showToast(err.message, err.stale ? 9000 : 5000);
        if (err.stale) await showLatestBookings();
    } finally {
        saving = false;
        byId('cell-save').disabled = false;
        syncBookingTools(false);
    }
}
document.addEventListener('DOMContentLoaded', () =>
    byId('cell-booking-tools')?.addEventListener('click', (event) => {
        const button = event.target.closest('[data-booking-action]');
        if (button) runCellAction(button.dataset.bookingAction);
    }),
);
const selectedAssignees = new Set();
let assignAnchor = null,
    assignToken = 0,
    assignData = null,
    assignSaving = false;
function closeAssign(restoreFocus = false) {
    if (!assignAnchor || assignSaving) return;
    const anchor = assignAnchor;
    assignToken++;
    assignAnchor = null;
    assignData = null;
    byId('assign-popup').style.display = 'none';
    anchor.setAttribute('aria-expanded', 'false');
    if (restoreFocus) anchor.focus({ preventScroll: true });
}
async function openAssign(button) {
    if (assignSaving || saving) return;
    if (afterDays(() => openAssign(button))) return;
    if (assignAnchor === button) {
        closeAssign(true);
        return;
    }
    closeAssign();
    closeCellPopup();
    const popup = byId('assign-popup'),
        form = byId('assign-form');
    assignAnchor = button;
    button.setAttribute('aria-expanded', 'true');
    const token = ++assignToken;
    form.reset();
    byId('assign-name').textContent = button.dataset.name;
    selectedAssignees.clear();
    byId('assign-person').replaceChildren();
    byId('assign-status').textContent = 'Kişiler yükleniyor…';
    byId('assign-submit').disabled = true;
    positionCellPopup(popup, button);
    byId('assign-filter').focus({ preventScroll: true });
    try {
        const data = await api('/api/engagement/' + button.dataset.engagement + '/people-options');
        if (token !== assignToken) return;
        assignData = data;
        filterAssign();
    } catch (err) {
        if (token === assignToken) byId('assign-status').textContent = err.message;
    }
}
function filterAssign() {
    if (!assignData || assignSaving) return;
    const showAll = byId('assign-all').checked,
        list = byId('assign-person');
    const q = byId('assign-filter').value.trim().toLocaleLowerCase('tr-TR');
    const { people, units } = assignData;
    const options = people.filter(
        (p) =>
            (showAll || p.units.some((unit) => units.includes(unit))) &&
            (p.name + ' ' + p.title).toLocaleLowerCase('tr-TR').includes(q),
    );
    list.replaceChildren();
    for (const p of options) {
        const label = document.createElement('label'),
            check = document.createElement('input');
        label.className = 'planner-pick-option';
        check.type = 'checkbox';
        check.value = p.id;
        check.checked = selectedAssignees.has(p.id);
        label.append(
            check,
            document.createTextNode(
                `${p.name} — ${p.title}${showAll && p.units.length ? ' · ' + p.units.join(', ') : ''}`,
            ),
        );
        list.append(label);
    }
    if (!options.length)
        list.textContent = q
            ? 'Aramana uygun kişi yok.'
            : showAll
              ? 'Eklenebilecek aktif kişi yok.'
              : 'Burada eklenebilecek kişi yok.';
    syncAssignSelection();
    positionCellPopup(byId('assign-popup'), assignAnchor);
}
function syncAssignSelection() {
    const count = selectedAssignees.size,
        button = byId('assign-submit');
    button.disabled = assignSaving || !count || count > 100;
    byId('assign-status').textContent =
        count > 100 ? 'En fazla 100 kişi seçebilirsin.' : count ? count + ' kişi seçildi' : 'Henüz kişi seçilmedi.';
}

// Days may not hold more than the booking of their week, unless the week is raised on purpose. rows: [{name, weekly,
// total}]
function askWeekRaise(rows) {
    const [first] = rows,
        one = rows.length === 1;
    return askConfirm(
        one
            ? `${first.name ? first.name + ': ' : ''}Günlere yazılan toplam ${formatHours(first.total)} saat, ama bu haftanın booking’i ${formatHours(first.weekly)} saat. Haftalık booking ${formatHours(first.total)} saate çıkarılsın mı?`
            : `${rows.length} haftada günlere yazılan toplam, o haftanın booking saatini aşıyor. Bu haftaların booking’i günlerin toplamına çıkarılsın mı?`,
        { ok: one ? `${formatHours(first.total)} saate çıkar` : 'Hepsini artır' },
    );
}
async function saveDaily(event) {
    event.preventDefault();
    const form = event.currentTarget,
        button = form.querySelector('button[type=submit]'),
        status = form.querySelector('[role=status]');
    if (!button || button.disabled) return;
    const inputs = [...form.querySelectorAll('.av-inputs input')];
    const controls = [button, ...inputs, ...form.querySelectorAll('[data-split]')];
    const hours = inputs.map((input) => Number(input.value)),
        total = daySum(hours),
        weekly = Number(form.dataset.weeklyHours),
        raise = total > weekly;
    if (raise && !(await askWeekRaise([{ name: form.querySelector('[data-job-name]')?.textContent, weekly, total }]))) {
        status.textContent = `Kaydedilmedi: günlerin toplamı ${formatHours(weekly)} saati aşamaz.`;
        return;
    }
    controls.forEach((control) => {
        control.disabled = true;
    });
    status.textContent = 'Kaydediliyor…';
    try {
        const result = await api('/api/booking/daily', {
            person_id: Number(form.dataset.pid),
            engagement_id: Number(form.dataset.eid),
            week_start: form.dataset.week,
            hours,
            raise_weekly: raise,
            expected: {
                weekly: Number(form.dataset.weeklyHours),
                daily: inputs.map((input) => Number(input.defaultValue)),
            },
        });
        status.textContent = 'Kaydedildi.';
        if (raise) form.dataset.weeklyHours = String(total);
        inputs.forEach((input, i) => {
            input.defaultValue = String(hours[i]);
        });
        showBookingUndo(result.undo_token);
        try {
            await syncAfterSave([form.dataset.pid]);
        } catch (_) {
            showToast('Kaydedildi. Güncel tablo için sayfayı yenile.', 5000);
        }
    } catch (err) {
        status.textContent = err.message;
        if (err.stale) {
            showToast(err.message, 9000);
            byId('av-popup-close').click();
            await showLatestBookings();
        }
    } finally {
        controls.forEach((control) => {
            control.disabled = false;
        });
    }
}
async function saveWeeklyLimits(event) {
    event.preventDefault();
    const form = event.currentTarget,
        status = form.querySelector('[role=status]'),
        button = form.querySelector('button');
    status.textContent = '';
    button.disabled = true;
    try {
        await api('/api/weekly-limits', {
            limits: Array.from(form.querySelectorAll('input'), (input) => Number(input.value)),
        });
        form.dispatchEvent(new Event('month-saved'));
        showToast('Haftalık kapasite kaydedildi.');
    } catch (err) {
        status.textContent = err.message;
        button.disabled = false;
    }
}
const editableWeekly = '.gantt-cell[data-person-id]:not(.grid-expanded-cell)';
function makeCellsFocusable(root) {
    for (const cell of root.querySelectorAll(editableWeekly)) {
        cell.tabIndex = 0;
        cell.setAttribute('role', 'button');
        cell.setAttribute(
            'aria-label',
            cell.dataset.week +
                ' — ' +
                cell.dataset.hours +
                ' saat' +
                (Number(cell.dataset.bookingMissing) > 0
                    ? ' · ' + formatHours(cell.dataset.bookingMissing) + ' saat henüz günlere dağıtılmadı'
                    : ''),
        );
    }
}
document.addEventListener('DOMContentLoaded', () => {
    if (IS_ADMIN) {
        for (const table of document.querySelectorAll('.gantt-table:not([data-read-only])')) {
            makeCellsFocusable(table);
            table.addEventListener('mousedown', (e) => {
                const cell = e.target.closest(editableWeekly);
                if (!cell || e.button !== 0 || saving) return;
                e.preventDefault();
                clearSelection();
                addToSelection(cell);
                dragging = true;
            });
            table.addEventListener('mouseover', (e) => {
                if (!dragging) return;
                const cell = e.target.closest(editableWeekly),
                    first = selectedCells[0];
                if (
                    cell &&
                    first &&
                    first.closest('table') === table &&
                    cell.dataset.personId === first.dataset.personId &&
                    cell.dataset.engagementId === first.dataset.engagementId
                )
                    addToSelection(cell);
            });
            table.addEventListener('keydown', (e) => {
                if (e.target.matches(editableWeekly) && (e.key === 'Enter' || e.key === ' ')) {
                    e.preventDefault();
                    e.stopPropagation();
                    openCellEdit(e.target);
                }
            });
        }
    }
    document.addEventListener('mouseup', () => {
        if (dragging) {
            dragging = false;
            openMultiCellEdit();
        }
    });
    document.addEventListener('mousedown', (e) => {
        if (!e.target.closest('#cell-popup, .gantt-cell')) closeCellPopup();
    });
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') closeCellPopup();
        if (e.key === 'Enter' && e.target === byId('cell-hours')) {
            e.preventDefault();
            saveCellEdit();
        }
    });
    byId('assign-filter')?.addEventListener('input', filterAssign);
    byId('assign-all')?.addEventListener('change', filterAssign);
    byId('assign-person')?.addEventListener('change', (event) => {
        if (!event.target.matches('input[type=checkbox]')) return;
        const pid = Number(event.target.value);
        if (event.target.checked) selectedAssignees.add(pid);
        else selectedAssignees.delete(pid);
        syncAssignSelection();
    });
    document.addEventListener('pointerdown', (e) => {
        if (!e.target.closest('#assign-popup, .assign-trigger')) closeAssign();
    });
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && assignAnchor) closeAssign(true);
    });
    const repositionAssign = () => {
        if (assignAnchor) positionCellPopup(byId('assign-popup'), assignAnchor);
    };
    window.addEventListener('resize', repositionAssign);
    window.addEventListener('scroll', repositionAssign, { capture: true, passive: true });
    byId('assign-form')?.addEventListener('submit', async (event) => {
        event.preventDefault();
        const submit = byId('assign-submit'),
            status = byId('assign-status');
        if (!assignAnchor || !assignData || !selectedAssignees.size || selectedAssignees.size > 100 || assignSaving)
            return;
        const eid = assignAnchor.dataset.engagement;
        const controls = [...event.currentTarget.querySelectorAll('input')];
        controls.forEach((input) => {
            input.disabled = true;
        });
        assignSaving = true;
        submit.disabled = true;
        status.textContent = 'Ekleniyor…';
        try {
            await api('/api/engagement/' + eid + '/add-person', { person_ids: [...selectedAssignees] });
            const count = selectedAssignees.size,
                anchor = assignAnchor,
                change = { engagements: [eid], people: [...selectedAssignees] };
            assignSaving = false;
            closeAssign();
            await refreshAfterChange(count === 1 ? 'Kişi eklendi.' : count + ' kişi eklendi.', anchor, change);
        } catch (err) {
            status.textContent = err.message;
        } finally {
            assignSaving = false;
            controls.forEach((input) => {
                input.disabled = false;
            });
            submit.disabled = !selectedAssignees.size;
        }
    });
});

// Inline daily grid. Opening/closing only changes the view; writes require explicit save.
const dailyDirty = new Map(),
    dailyExpanded = new Map(),
    openingWeeks = new Set();
let dailyPainting = null,
    dailySaving = false,
    editingDay = null;
const dayNames = ['Pzt', 'Sal', 'Çar', 'Per', 'Cum'];
const dayKey = (pid, eid, week) => pid + ':' + eid + ':' + week;
const daySum = (hours) => Math.round(hours.reduce((a, b) => a + b, 0) * 100) / 100;
function dailyStatus(text) {
    const status = byId('grid-day-status');
    if (status) status.textContent = text;
    if (text && !['Kaydedildi.', 'Kaydediliyor…'].includes(text) && !text.endsWith('satır kaydedilmeyi bekliyor.'))
        showToast(text, 4500);
}
// Hours typed or painted on days are saved by themselves, like weekly hours; "Geri al" in the message takes the last
// save back.
let dayTimer = 0,
    daySave = null;
// Weeks that were empty and got their hours from the days: there the days are the booking, so growing needs no
// question.
const weeksFromDays = new Set();
const daysPending = () => dailyDirty.size > 0 || dailySaving;
function queueDaySave() {
    clearTimeout(dayTimer);
    if (!dailyPainting && dailyDirty.size) dayTimer = setTimeout(saveDays, 120);
}
function saveDays() {
    clearTimeout(dayTimer);
    return (daySave ||= (async () => {
        dailySaving = true;
        dailyStatus('Kaydediliyor…');
        const people = new Set();
        let token = null,
            refused = false;
        try {
            // Typing goes on during a save, so what changed meanwhile is sent in the next round.
            while (dailyDirty.size) {
                const large = [...dailyDirty].filter(
                    ([key, row]) =>
                        row.original.weekly && !weeksFromDays.has(key) && daySum(row.daily) > row.original.weekly,
                );
                if (
                    large.length &&
                    !(await askWeekRaise(
                        large.map(([, row]) => ({ weekly: row.original.weekly, total: daySum(row.daily) })),
                    ))
                ) {
                    for (const [key, row] of large) {
                        dailyDirty.delete(key);
                        for (const table of dailyExpanded.keys())
                            refreshDailyRow(table, row.week_start, key, row.original.daily);
                    }
                    dailyStatus('Kaydedilmedi: günlerin toplamı haftalık booking’i aşamaz.');
                    if (!dailyDirty.size) {
                        refused = true;
                        break;
                    }
                }
                const sent = [...dailyDirty].slice(0, 100);
                for (const [key, row] of sent) if (!row.original.weekly) weeksFromDays.add(key);
                const result = await api('/api/booking/grid-days', {
                    rows: sent.map(([, row]) => ({ ...row, ...bookingViewScope() })),
                });
                token = result.undo_token;
                for (const saved of result.saved) {
                    const key = dayKey(saved.person_id, saved.engagement_id, saved.week_start),
                        before = sent.find(([k]) => k === key)[1],
                        now = dailyDirty.get(key),
                        record = { weekly: saved.weekly, daily: saved.daily };
                    people.add(saved.person_id);
                    if (
                        now === before ||
                        !now ||
                        (now.daily.every((h, k) => h === saved.daily[k]) &&
                            now.booking_type === saved.booking_type &&
                            now.note === saved.note)
                    )
                        dailyDirty.delete(key);
                    else
                        Object.assign(now, {
                            original: record,
                            original_meta: { booking_type: saved.booking_type, note: saved.note },
                        });
                    for (const [table, weeks] of dailyExpanded) {
                        const view = weeks.get(saved.week_start);
                        if (!view?.data.rows) continue;
                        view.data.rows[saved.person_id + ':' + saved.engagement_id] = record;
                        refreshDailyRow(table, saved.week_start, key, dailyDirty.get(key)?.daily || saved.daily);
                    }
                }
            }
            if (!refused) dailyStatus('Kaydedildi.');
        } catch (err) {
            for (const [key, row] of dailyDirty)
                for (const table of dailyExpanded.keys()) {
                    const daily = row.original.daily;
                    dailyDirty.delete(key);
                    refreshDailyRow(table, row.week_start, key, daily);
                }
            dailyDirty.clear();
            dailyStatus('Kaydedilmedi.');
            showToast(err.message, 9000);
        } finally {
            dailySaving = false;
        }
        if (people.size) {
            if (token) showBookingUndo(token, 'Günlük saatler kaydedildi.');
            try {
                await syncAfterSave([...people]);
            } catch (_) {
                showToast('Kaydedildi. Güncel tablo için sayfayı yenile.', 5000);
            }
        }
    })().finally(() => {
        daySave = null;
        queueDaySave();
    }));
}
// For steps that need every hour saved first: true means "wait", and the step runs again by itself.
function afterDays(again) {
    if (!daysPending() && !daySave) return false;
    saveDays().then(() => {
        if (!daysPending()) again();
    });
    return true;
}
document.addEventListener(
    'click',
    (event) => {
        const link = daysPending() && event.target.closest?.('a[href]');
        if (!link || event.button || event.ctrlKey || event.metaKey || event.shiftKey || link.target) return;
        event.preventDefault();
        event.stopImmediatePropagation();
        saveDays().then(() => link.click());
    },
    true,
);
function refreshDailyRow(table, week, key, values) {
    const view = dailyExpanded.get(table)?.get(week);
    const cell = view?.rows.get(key);
    if (!cell) return;
    const meta = dailyDirty.get(key) || cellBookingMeta(cell);
    cell.querySelectorAll('.day-cell[data-index]').forEach((tile, i) => renderDayTile(tile, values[i], meta));
}
function updateDay(cell, i, value, edits = {}, allDays = null) {
    if (saving || !Number.isFinite(value) || value < 0 || value > 24) return;
    const { personId, engagementId, week } = cell.dataset;
    const key = dayKey(personId, engagementId, week);
    const rows = dailyExpanded.get(cell.closest('table')).get(week).data.rows;
    const original = rows[personId + ':' + engagementId] || { weekly: 0, daily: [0, 0, 0, 0, 0] };
    const pending = dailyDirty.get(key),
        original_meta = pending?.original_meta || cellBookingMeta(cell);
    const current = pending?.daily.slice() || original.daily.slice();
    const booking_type =
        edits.booking_type ??
        pending?.booking_type ??
        (original.weekly ? original_meta.booking_type : bookingDefaultType());
    const note = Object.hasOwn(edits, 'note') ? edits.note.trim() || null : pending ? pending.note : original_meta.note;
    if (allDays) current.splice(0, 5, ...allDays);
    else current[i] = Math.round(value * 100) / 100;
    if (
        current.every((h, k) => h === original.daily[k]) &&
        (!original.weekly || (booking_type === original_meta.booking_type && note === original_meta.note)) &&
        !dailySaving
    )
        dailyDirty.delete(key);
    else
        dailyDirty.set(key, {
            person_id: Number(personId),
            engagement_id: Number(engagementId),
            week_start: week,
            daily: current,
            original,
            original_meta,
            booking_type,
            note,
        });
    for (const table of dailyExpanded.keys()) {
        refreshDailyRow(table, week, key, current);
    }
    queueDaySave();
}
function renderDayTile(tile, value, meta = null) {
    const off = tile.dataset.off || '';
    tile.classList.toggle('day-away', Boolean(off));
    tile.dataset.hours = String(value);
    tile.textContent = value ? formatHours(value) : '';
    tile.classList.toggle('day-has-hours', value > 0);
    tile.classList.toggle('day-green', value > 0);
    const kind = meta?.booking_type || 'final';
    for (const type of Object.keys(bookingTypeNames))
        tile.classList.toggle('booking-type-' + type, Boolean(value && type === kind));
    tile.classList.toggle('booking-has-note', Boolean(value && meta?.note));
    const typeLabel = value && kind !== 'final' ? ' · ' + bookingTypeNames[kind] : '';
    const noteLabel = value && meta?.note ? ' · Booking notu var' : '';
    tile.setAttribute(
        'aria-label',
        tile.dataset.label + ': ' + formatHours(value) + ' saat' + typeLabel + noteLabel + (off ? ' · ' + off : ''),
    );
    if (meta || off)
        tile.title = [off, formatHours(value) + ' saat' + typeLabel + noteLabel].filter(Boolean).join(' · ');
}
function applyDay(tile, value, meta) {
    updateDay(tile.closest('.grid-expanded-cell'), Number(tile.dataset.index), value, meta);
}
function paintDay(tile) {
    const standard = byId('grid-standard-hours');
    if (!standard.value || !standard.checkValidity()) {
        standard.reportValidity();
        return;
    }
    applyDay(tile, Number(standard.value));
}
const overbookedText =
    'Burada overbooking var: saatler, kişinin o haftaki diğer işleriyle birlikte günlük kapasiteye sığmıyor. Dağılımı elle ayarlaman önerilir.';
// Hundredths per day that the other work of this person leaves free, with day changes that are not saved yet.
async function freeDayCents(personId, engagementId, week) {
    const { free } = await api(
        '/api/booking/day-workload?' +
            new URLSearchParams({ person_id: personId, engagement_id: engagementId, week_start: week, day: 0 }),
    );
    for (const row of dailyDirty.values())
        if (row.person_id === Number(personId) && row.week_start === week && row.engagement_id !== Number(engagementId))
            free.forEach((hours, i) => {
                free[i] = hours + row.original.daily[i] - row.daily[i];
            });
    return free.map((hours) => Math.max(0, Math.min(2400, Math.round(hours * 100))));
}
// Equal shares in hundredths; holidays and days of leave stay empty unless there is no other day.
function splitOverWorkdays(cents, limits) {
    const work = limits.flatMap((limit, i) => (limit > 0 ? [i] : [])),
        used = work.length ? work : limits.map((_, i) => i),
        parts = limits.map(() => 0);
    used.forEach((day, n) => {
        parts[day] = Math.floor(cents / used.length) + (n < cents % used.length ? 1 : 0);
    });
    return parts;
}
// What an opened week says about one day: the holiday, or the leave of this person.
const dayOff = (cell, data, i) =>
    [data.off?.[i], cell.dataset.away && JSON.parse(cell.dataset.away)[i]].filter(Boolean).join(' · ');
function splitGridWeeklyHours(cents, limits, sequential) {
    if (!Number.isSafeInteger(cents) || cents <= 0 || limits.length !== 5) return null;
    if (!sequential) return splitOverWorkdays(cents, limits);
    if (limits.some((h) => !Number.isSafeInteger(h) || h < 0) || limits.reduce((a, b) => a + b, 0) < cents) return null;
    return limits.map((limit) => {
        const hours = Math.min(cents, limit);
        cents -= hours;
        return hours;
    });
}
document.addEventListener('DOMContentLoaded', () => {
    byId('grid-split-actions')?.addEventListener('click', async (event) => {
        const button = event.target.closest('[data-grid-split]'),
            tile = editingDay;
        if (!button || !tile || saving) return;
        const cell = tile.closest('.grid-expanded-cell'),
            { personId, engagementId, week } = cell.dataset;
        const view = dailyExpanded.get(cell.closest('table'))?.get(week);
        const original = view?.data.rows?.[personId + ':' + engagementId];
        if (!original?.weekly) {
            showToast('Önce bu haftanın booking saatini gir.');
            return;
        }
        const sequential = button.dataset.gridSplit === 'sequential';
        let limits = (view.data.own?.[personId] || view.data.capacities).map((h) =>
            Math.min(2400, Math.round(h * 100)),
        );
        if (sequential) {
            try {
                limits = await freeDayCents(personId, engagementId, week);
            } catch (err) {
                showToast(err.message, 5000);
                return;
            }
            if (editingDay !== tile || saving) return;
        }
        const split = splitGridWeeklyHours(Math.round(original.weekly * 100), limits, sequential);
        if (!split || split.some((h) => h > 2400)) {
            showToast(
                sequential ? overbookedText : 'Saatler günlük giriş limitini aşıyor. Dağılım değiştirilmedi.',
                7000,
            );
            return;
        }
        // Spread only after validating every day, preserving staged type and note.
        updateDay(
            cell,
            0,
            split[0] / 100,
            bookingMetaEdits(),
            split.map((h) => h / 100),
        );
        closeCellPopup();
        tile.focus({ preventScroll: true });
    });
});
function setBookingEditorMode(daily) {
    const splits = byId('grid-split-actions');
    if (splits) splits.hidden = !daily;
    byId('cell-clear').hidden = !daily;
    if (daily) byId('cell-booking-tools').hidden = true;
    byId('cell-hours').max = daily ? '24' : '168';
    byId('cell-hours-label').textContent = daily ? 'Günlük booking saati' : 'Haftalık booking saati';
    byId('cell-save').textContent = 'Kaydet';
}
function positionCellPopup(popup, anchor) {
    const rect = anchor.getBoundingClientRect(),
        margin = 8;
    popup.style.display = 'block';
    const { width, height } = popup.getBoundingClientRect();
    const scale = popup.offsetWidth ? width / popup.offsetWidth : 1;
    const right = rect.right + margin,
        left = rect.left - width - margin;
    const x = right + width <= innerWidth - margin ? right : left >= margin ? left : rect.left;
    popup.style.left = Math.max(margin, Math.min(x, innerWidth - width - margin)) / scale + 'px';
    popup.style.top = Math.max(margin, Math.min(rect.top, innerHeight - height - margin)) / scale + 'px';
}
function repositionBookingEditor() {
    const anchor = editingDay || selectedCells[selectedCells.length - 1];
    if (anchor?.isConnected && byId('cell-popup').style.display === 'block') {
        positionCellPopup(byId('cell-popup'), anchor);
    }
}
function showBookingEditor(anchor) {
    closeAssign();
    positionCellPopup(byId('cell-popup'), anchor);
    byId('cell-hours').focus({ preventScroll: true });
    byId('cell-hours').select();
}
async function openDayEditor(tile) {
    if (saving) return;
    closeCellPopup();
    editingDay = tile;
    setBookingEditorMode(true);
    const token = ++previewToken;
    const cell = tile.closest('.grid-expanded-cell');
    const { personId, engagementId, week } = cell.dataset;
    const day = Number(tile.dataset.index),
        ownId = Number(engagementId);
    byId('cell-popup-title').textContent = tile.dataset.label;
    byId('cell-hours').value = tile.dataset.hours;
    const staged = dailyDirty.get(dayKey(personId, engagementId, week));
    setupBookingMetadata([
        staged ||
            (Number(cell.dataset.hours) > 0
                ? cellBookingMeta(cell)
                : { booking_type: bookingDefaultType(), note: null }),
    ]);
    byId('booking-workload').textContent = 'O günün booking’leri yükleniyor…';
    byId('cell-save').disabled = byId('cell-clear').disabled = true;
    showBookingEditor(tile);
    const params = new URLSearchParams({ person_id: personId, engagement_id: engagementId, week_start: week, day });
    const pending = [...dailyDirty.values()].filter(
        (row) => row.person_id === Number(personId) && row.week_start === week,
    );
    pending.forEach((row) => params.append('pending', row.engagement_id));
    try {
        if (bookingViewScope().visible_types) params.set('types', bookingViewScope().visible_types.join(','));
        const data = await api('/api/booking/day-workload?' + params.toString());
        if (token !== previewToken) return;
        if (data.hidden) {
            byId('booking-workload').textContent = 'Bu hücrede filtreyle gizlenmiş bir booking var.';
            repositionBookingEditor();
            return;
        }
        const entries = new Map(data.entries.map((row) => [row.id, row]));
        for (const row of pending) {
            const before = daySum(row.original.daily),
                after = daySum(row.daily);
            const unallocated = Math.max(
                0,
                Math.round((row.original.weekly - before - Math.max(0, after - before)) * 100) / 100,
            );
            const name =
                entries.get(row.engagement_id)?.name || data.pending_names[row.engagement_id] || 'Diğer engagement';
            entries.set(row.engagement_id, { name, hours: row.daily[day], unallocated });
        }
        const others = [...entries].filter(([id, row]) => id !== ownId && row.hours > 0).map(([, row]) => row);
        workload = [
            {
                label: tile.dataset.label,
                capacity: data.capacity,
                off: data.off,
                own: Number(tile.dataset.hours),
                others,
                total: daySum(others.map((row) => row.hours)),
                unallocated: daySum([...entries.values()].map((row) => row.unallocated)),
            },
        ];
        byId('cell-popup-title').textContent = data.person + ' · ' + data.engagement;
        byId('cell-save').disabled = byId('cell-clear').disabled = false;
        renderWorkload();
    } catch (err) {
        if (token === previewToken) {
            byId('booking-workload').textContent = err.message;
            repositionBookingEditor();
        }
    }
}
function markBookingMissing(cell, value) {
    const h = Number(value || 0);
    cell.classList.toggle('booking-unallocated', h > 0.005);
    if (h > 0.005) {
        const label = formatHours(h) + ' saat henüz günlere dağıtılmadı';
        if (!cell.title.includes(label)) cell.title = [cell.title, label].filter(Boolean).join(' · ');
        if (!cell.hasAttribute('aria-label')) cell.setAttribute('aria-label', label);
    }
}
function viewDayCell(cell, week, data) {
    const wrapper = document.createElement('div');
    wrapper.className = 'day-cells-container';
    if (cell.hasAttribute('data-av-daily')) {
        const hours = JSON.parse(cell.dataset.avDaily),
            colors = JSON.parse(cell.dataset.avColors);
        const unallocated = Number(cell.dataset.avUnallocated);
        const detail = cell.dataset.avKey;
        markBookingMissing(cell, unallocated);
        for (let i = 0; i < 5; i++) {
            // Any day of a booked week opens its bookings, also one without hours: that is where they get divided.
            const tile = document.createElement(detail ? 'button' : 'div');
            tile.className = 'day-cell';
            tile.dataset.label = dayNames[i] + ' ' + data.days[i];
            tile.dataset.off = dayOff(cell, data, i);
            renderDayTile(tile, hours[i]);
            if (hours[i]) {
                tile.classList.remove('day-green');
                tile.classList.add('day-' + colors[i]);
            }
            if (unallocated > 0) tile.title = formatHours(unallocated) + ' saat henüz günlere dağıtılmadı';
            if (tile.tagName === 'BUTTON') {
                tile.type = 'button';
                tile.dataset.detail = detail;
                if (!hours[i]) tile.setAttribute('aria-label', tile.dataset.label + ' · saat yok, booking detayını aç');
            } else tile.classList.add('grid-day-read');
            wrapper.append(tile);
        }
        return wrapper;
    }
    const { personId, engagementId } = cell.dataset;
    const key = dayKey(personId, engagementId, week);
    const original = data.rows[personId + ':' + engagementId] || { weekly: 0, daily: [0, 0, 0, 0, 0] };
    const values = dailyDirty.get(key)?.daily || original.daily;
    const unallocated = Math.round((original.weekly - daySum(original.daily)) * 100) / 100;
    if (cell.hasAttribute('data-booking-missing')) markBookingMissing(cell, unallocated);
    if (unallocated > 0) wrapper.title = formatHours(unallocated) + ' sa henüz günlere dağıtılmadı.';
    for (let i = 0; i < 5; i++) {
        const editable = Boolean(personId && IS_ADMIN && !cell.closest('[data-read-only]'));
        const tile = document.createElement(editable ? 'button' : 'div');
        tile.className = 'day-cell';
        tile.dataset.index = i;
        tile.dataset.label = dayNames[i] + ' ' + data.days[i];
        tile.dataset.off = dayOff(cell, data, i);
        renderDayTile(tile, values[i], dailyDirty.get(key) || cellBookingMeta(cell));
        if (editable) {
            tile.type = 'button';
            tile.classList.add('grid-editable-day');
        } else tile.classList.add('grid-day-read');
        wrapper.append(tile);
    }
    return wrapper;
}
// Large plans are split into <tbody> chunks that the browser lays out only near the viewport (see .plan-chunks).
// All rows stay in the document, so filters, copy, export and find-in-page keep working on the whole plan.
function syncPlanChunks(table) {
    for (const chunk of table.tBodies) {
        if (!Object.hasOwn(chunk.dataset, 'planChunk')) continue;
        const count = [...chunk.rows].filter((row) => !row.hidden).length;
        chunk.hidden = !count;
        chunk.style.setProperty('--plan-rows', count);
    }
}
// Opened day tiles make rows slightly taller; keep the reserved height of off-screen chunks in step.
function syncPlanRowHeight(table) {
    const open = [...(dailyExpanded.get(table)?.values() || [])].some((view) => !view.lazy);
    table.classList.toggle('plan-days-open', open && table.classList.contains('plan-chunks'));
}
document.addEventListener(
    'contentvisibilityautostatechange',
    (event) => {
        const chunk = event.target;
        if (!chunk.matches?.('[data-plan-chunk]')) return;
        // Browsers remember the height a chunk last had on screen, which filters and opened weeks make outdated.
        chunk.style.height = event.skipped ? 'var(--plan-chunk-height)' : '';
        if (event.skipped || chunk.closest('.daily-viewport-grid') || !chunk.querySelector('.day-cells-container'))
            return;
        // Animations pause in skipped chunks. Finish them, so the week-opening effect never replays while scrolling.
        for (const animation of chunk.getAnimations({ subtree: true }))
            if (['expandIn', 'day-cells-in'].includes(animation.animationName)) animation.finish();
    },
    true,
);
// Chunks size their columns independently. Repeat any width the header had to stretch, e.g. for a one-week month label.
let planChunkTables = 0;
const planChunkAligners = new WeakMap();
function alignPlanChunks(table) {
    const id = String(++planChunkTables),
        style = document.createElement('style');
    table.dataset.planChunks = id;
    document.head.append(style);
    const heads = [...table.tHead.querySelectorAll('.week-header-row .week-cell')];
    const align = () => {
        if (!table.getClientRects().length) return;
        const cellWidth = parseFloat(getComputedStyle(table).getPropertyValue('--cell-width'));
        const rules = heads
            .flatMap((head, i) => {
                const width = parseFloat(getComputedStyle(head).width);
                return isNaN(width) ||
                    Math.abs(width - (head.classList.contains('week-expanded-parent') ? 280 : cellWidth)) < 0.1
                    ? []
                    : [
                          `[data-plan-chunks="${id}"] > tbody > tr > .gantt-cell:nth-last-child(${heads.length - i} of .gantt-cell){width:${width}px;min-width:${width}px!important;max-width:${width}px}`,
                      ];
            })
            .join('');
        if (style.textContent !== rules) style.textContent = rules;
    };
    align();
    planChunkAligners.set(table, align);
    const observer = new ResizeObserver(() => {
        if (table.isConnected) align();
        else {
            observer.disconnect();
            style.remove();
        }
    });
    observer.observe(table.tHead);
    heads.forEach((head) => observer.observe(head));
}
document.addEventListener('DOMContentLoaded', () =>
    document.querySelectorAll('.gantt-table.plan-chunks').forEach(alignPlanChunks),
);
const gridColumnCache = new WeakMap();
function gridColumns(table) {
    if (gridColumnCache.has(table)) return gridColumnCache.get(table);
    const heads = [...table.querySelectorAll('.week-header-row .week-cell')];
    const months = [...table.querySelectorAll('.month-row .month-cell')];
    const keys = [...new Set(heads.map((h) => h.dataset.week.slice(0, 7)))];
    const totals = [...table.querySelectorAll('.totals-row .week-total-cell')];
    const result = new Map(
        heads.map((h, i) => [
            h,
            { month: months[keys.indexOf(h.dataset.week.slice(0, 7))], total: totals[i], cells: [] },
        ]),
    );
    for (const row of table.querySelectorAll('tbody tr.gantt-row')) {
        row.querySelectorAll('.gantt-cell').forEach((cell, i) => {
            if (heads[i]) result.get(heads[i]).cells.push(cell);
        });
    }
    gridColumnCache.set(table, result);
    return result;
}
const lazyGridObservers = new WeakMap();
function lazyGridObserver(table) {
    if (lazyGridObservers.has(table)) return lazyGridObservers.get(table);
    const root = table.closest('.gantt-table-container');
    const visibleColumns = new Set(),
        visibleRows = new Set(),
        mounted = new Set();
    let frame = 0;
    function refresh() {
        frame = 0;
        const wanted = new Map();
        const views = dailyExpanded.get(table);
        for (const head of visibleColumns) {
            const week = head.dataset.week,
                view = views?.get(week);
            if (!view?.lazy) continue;
            for (const row of visibleRows) {
                const cell = view.lazyCells.get(row);
                if (cell) wanted.set(cell, { week, view });
            }
        }
        const focused = document.activeElement;
        for (const cell of mounted) {
            if (wanted.has(cell)) continue;
            const view = views?.get(cell.dataset.lazyWeek);
            if (!view?.lazy || !cell.classList.contains('grid-expanded-cell')) {
                mounted.delete(cell);
                continue;
            }
            const activePopup = editingDay?.closest('td') === cell || window.availabilityDetailAnchor?.() === cell;
            if (activePopup || cell.contains(focused) || (dailyPainting && cell.matches(':hover'))) continue;
            cell.replaceChildren();
            cell.classList.add('grid-day-pending');
            mounted.delete(cell);
        }
        for (const [cell, { week, view }] of wanted) {
            if (!cell.classList.contains('grid-day-pending')) continue;
            cell.replaceChildren(viewDayCell(cell, week, view.data));
            cell.classList.remove('grid-day-pending');
            mounted.add(cell);
        }
    }
    function schedule() {
        if (!frame) frame = requestAnimationFrame(refresh);
    }
    const columns = new IntersectionObserver(
        (entries) => {
            for (const { target, isIntersecting } of entries) {
                if (isIntersecting) visibleColumns.add(target);
                else visibleColumns.delete(target);
            }
            schedule();
        },
        { root, rootMargin: '0px 320px' },
    );
    const rows = new IntersectionObserver(
        (entries) => {
            for (const { target, isIntersecting } of entries) {
                const row = target.closest('tr');
                if (isIntersecting) visibleRows.add(row);
                else visibleRows.delete(row);
            }
            schedule();
        },
        { root, rootMargin: '96px 0px' },
    );
    for (const row of table.querySelectorAll('tbody tr.gantt-row')) {
        // The sticky identifying cell remains visible even while the weeks scroll horizontally.
        // Not the engagement cell: that one moves to another row when people are filtered or sorted.
        const anchor = row.querySelector(':scope > :is(.col-person, .col-person-single)') || row.querySelector(':scope > .sticky-col');
        if (anchor) rows.observe(anchor);
    }
    root.addEventListener('focusout', schedule);
    root.addEventListener('refresh-daily-viewport', schedule);
    const controller = {
        observe(head) {
            columns.observe(head);
        },
        unobserve(head) {
            columns.unobserve(head);
            visibleColumns.delete(head);
            schedule();
        },
    };
    lazyGridObservers.set(table, controller);
    return controller;
}
async function toggleGridWeek(button, preloaded = null, lazy = false) {
    const head = button.closest('th'),
        table = head.closest('table'),
        week = head.dataset.week;
    if (!week || saving || openingWeeks.has(button)) return;
    if (daysPending() || daySave) {
        await saveDays();
        if (saving || !button.isConnected) return;
    }
    closeCellPopup();
    if (!dailyExpanded.has(table)) dailyExpanded.set(table, new Map());
    const tableWeeks = dailyExpanded.get(table),
        existing = tableWeeks.get(week);
    if (existing) {
        if (existing.lazy) lazyGridObservers.get(table)?.unobserve(head);
        for (const item of existing.items) {
            item.cell.replaceChildren(...item.children);
            item.cell.colSpan = item.span;
            item.cell.className = item.className;
            if (item.tab !== null) item.cell.setAttribute('tabindex', item.tab);
            if (item.role !== null) item.cell.setAttribute('role', item.role);
        }
        existing.month.colSpan -= 4;
        head.colSpan = 1;
        head.classList.remove('week-expanded-parent');
        button.replaceChildren(...existing.closedHeading);
        button.setAttribute('aria-expanded', 'false');
        tableWeeks.delete(week);
        syncPlanRowHeight(table);
        window.refreshFreeHeader?.(table);
        planChunkAligners.get(table)?.();
        window.restoreGridCopyHighlight?.();
        return;
    }
    openingWeeks.add(button);
    button.disabled = true;
    try {
        const data =
            preloaded ??
            (head.dataset.days
                ? {
                      days: JSON.parse(head.dataset.days),
                      capacities: JSON.parse(head.dataset.capacities),
                      off: JSON.parse(head.dataset.off),
                  }
                : await api(
                      '/api/booking/grid-days?' +
                          new URLSearchParams({
                              week,
                              ...(new URLSearchParams(location.search).has('types') &&
                              document.querySelector('[data-plan-type-switches]')
                                  ? { display: '1', types: new URLSearchParams(location.search).get('types') }
                                  : {}),
                          }),
                  ));
        const column = gridColumns(table).get(head);
        if (!column?.month) throw new Error('Hafta sütunu bulunamadı.');
        const { month, total } = column;
        const view = {
            data,
            month,
            items: [],
            rows: new Map(),
            closedHeading: [...button.childNodes],
            lazy,
            lazyCells: lazy ? new Map() : null,
        };
        tableWeeks.set(week, view);
        const cells = total ? [...column.cells, total] : column.cells;
        for (const cell of cells) {
            view.items.push({
                cell,
                span: cell.colSpan,
                className: cell.className,
                children: [...cell.childNodes],
                tab: cell.getAttribute('tabindex'),
                role: cell.getAttribute('role'),
            });
            cell.colSpan = 5;
            if (cell === total) cell.classList.add('week-expanded-total');
            else
                cell.className =
                    'gantt-cell grid-expanded-cell expanded-week-cell' +
                    (Number(cell.dataset.bookingMissing || cell.dataset.avUnallocated) > 0
                        ? ' booking-unallocated'
                        : '');
            cell.removeAttribute('tabindex');
            cell.removeAttribute('role');
            if (cell !== total) {
                if (lazy) {
                    cell.replaceChildren();
                    cell.classList.add('grid-day-pending');
                    cell.dataset.lazyWeek = week;
                    view.lazyCells.set(cell.closest('tr'), cell);
                } else cell.replaceChildren(viewDayCell(cell, week, data));
                if (cell.dataset.personId)
                    view.rows.set(dayKey(cell.dataset.personId, cell.dataset.engagementId, week), cell);
            }
        }
        const labels = document.createElement('span');
        labels.className = 'day-header-row';
        dayNames.forEach((name, i) => {
            const item = document.createElement('span');
            item.className = 'day-header-item';
            const day = document.createElement('span');
            day.className = 'day-name';
            day.textContent = name;
            const date = document.createElement('span');
            date.className = 'day-date';
            date.textContent = data.days[i];
            item.title =
                formatHours(data.capacities[i]) + ' saat kapasite' + (data.off?.[i] ? ' · ' + data.off[i] : '');
            item.classList.toggle('day-holiday', Boolean(data.off?.[i]));
            item.append(day, date);
            labels.append(item);
        });
        month.colSpan += 4;
        head.colSpan = 5;
        head.classList.add('week-expanded-parent');
        button.replaceChildren(labels);
        button.setAttribute('aria-expanded', 'true');
        syncPlanRowHeight(table);
        window.refreshFreeHeader?.(table);
        if (lazy) lazyGridObserver(table).observe(head);
        window.restoreGridCopyHighlight?.();
    } catch (err) {
        dailyStatus(err.message);
    } finally {
        button.disabled = false;
        openingWeeks.delete(button);
    }
}
function rememberExpandedDays() {
    const buttons = [...document.querySelectorAll('.grid-week-toggle')];
    try {
        sessionStorage.setItem(
            'grid-days:' + location.pathname + location.search,
            JSON.stringify(buttons.flatMap((b, i) => (b.getAttribute('aria-expanded') === 'true' ? [i] : []))),
        );
    } catch (_) {}
}
async function restoreExpandedDays() {
    const key = 'grid-days:' + location.pathname + location.search;
    try {
        const ids = JSON.parse(sessionStorage.getItem(key)) || [];
        sessionStorage.removeItem(key);
        const buttons = [...document.querySelectorAll('.grid-week-toggle')];
        const payload = byId('grid-daily-data');
        if (payload) {
            for (const table of document.querySelectorAll('.gantt-table')) table.classList.add('daily-viewport-grid');
            const data = JSON.parse(payload.textContent);
            // Each engagement table needs its own mutable daily view state.
            for (const button of buttons) {
                const week = button.closest('th').dataset.week;
                const snapshot = data[week];
                if (snapshot && button.getAttribute('aria-expanded') !== 'true') {
                    await toggleGridWeek(
                        button,
                        { ...snapshot, rows: { ...snapshot.rows } },
                        typeof IntersectionObserver !== 'undefined',
                    );
                }
            }
            return;
        }
        await Promise.all(ids.filter((i) => buttons[i]).map((i) => toggleGridWeek(buttons[i])));
    } catch (_) {}
}
document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('.grid-week-toggle').forEach((button) => {
        button.closest('th').addEventListener('click', () => toggleGridWeek(button));
    });
    document.addEventListener('mousedown', (e) => {
        const tile = e.target.closest('.grid-editable-day');
        if (!tile || e.button !== 0 || saving || !byId('grid-standard')?.checked) return;
        e.preventDefault();
        dailyPainting = tile.closest('tr');
        paintDay(tile);
    });
    document.addEventListener('mouseover', (e) => {
        if (!dailyPainting || !(e.buttons & 1)) return;
        const tile = e.target.closest('.grid-editable-day');
        if (tile && dailyPainting === tile.closest('tr')) paintDay(tile);
    });
    document.addEventListener('click', (e) => {
        const tile = e.target.closest('.grid-editable-day');
        if (!tile) return;
        if (byId('grid-standard')?.checked) paintDay(tile);
        else openDayEditor(tile);
    });
    window.addEventListener('mouseup', () => {
        dailyPainting = null;
        queueDaySave();
    });
    window.addEventListener('blur', () => {
        dailyPainting = null;
        queueDaySave();
    });
    byId('grid-standard')?.addEventListener('change', (event) => {
        dailyPainting = null;
        byId('grid-standard-hours').disabled = !event.target.checked;
    });
    window.addEventListener('beforeunload', (e) => {
        if (dailyDirty.size) {
            e.preventDefault();
            e.returnValue = '';
        }
    });
    // The page arrives as the weekly grid. Show the chosen scale only once every script has finished building it.
    const reveal = () => {
        if (!window.pageFetchesTable) revealPage();
    };
    restoreExpandedDays().finally(() => {
        restoreGridScroll();
        setTimeout(() => {
            requestAnimationFrame(() => requestAnimationFrame(reveal));
            setTimeout(reveal, 400);
        });
    });
});
