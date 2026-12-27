window.pageFetchesTable = true; // The waiting outline stays until the first table is drawn below.
// The tasks of a Hub group: the table, in the look of Engagement Planı and three layouts, the page with one's own
// tasks, and the team table with one row per person.
document.addEventListener('DOMContentLoaded', () => {
    const page = byId('ht-page');
    if (!page) return;
    const base = page.dataset.api,
        host = byId('ht'),
        myPage = 'mine' in page.dataset,
        teamPage = 'team' in page.dataset,
        store = 'hub.table:' + base + (myPage ? ':mine' : teamPage ? ':team' : ''),
        ROLE = { preparer: 'Preparer', reviewer: 'Reviewer' },
        OTHER = { preparer: 'reviewer', reviewer: 'preparer' }; // The two are never the same person.
    const view = {
        scale: 'week',
        measure: teamPage ? 'hub' : 'budget',
        open: myPage,
        due: '',
        folded: [],
        months: null,
        years: [],
    };
    try {
        Object.assign(view, JSON.parse(localStorage.getItem(store) || '{}'), myPage ? { measure: 'budget' } : {});
    } catch (_) {}
    const subPage = Number(page.dataset.sub) || 0;
    let data = null;
    const expanded = new Set();
    const remember = () => {
        try {
            localStorage.setItem(store, JSON.stringify(view));
        } catch (_) {}
    };
    const fail = (err) => showToast(err.message, 5000);
    const el = (tag, cls, text) => {
        const node = document.createElement(tag);
        if (cls) node.className = cls;
        if (text !== undefined) node.textContent = text;
        return node;
    };
    const num = (value) => (value ? formatHours(value) : ''),
        short = (day) => (day ? gridDay(day) : '');
    const fold = (text) => text.toLocaleLowerCase('tr-TR');
    const person = (id) => data.members.find((m) => m.id === id),
        taskOf = (id) => data.tasks.find((t) => t.id === Number(id));
    const roles = () => (data.fields.includes('reviewer') ? ['preparer', 'reviewer'] : ['preparer']);
    const outcome = (task) => data.statuses.find((s) => s.id === task.status)?.outcome || '';
    const canWrite = (task, role, measure) =>
        measure === 'budget' ? task.can.plan : measure === 'actual' && task.can.actual.includes(role);

    async function remove(path) {
        const response = await fetch(base + path, { method: 'DELETE' }),
            result = await response.json().catch(() => ({}));
        if (!response.ok || !result.success) throw new Error(result.error || 'İşlem tamamlanamadı. Tekrar deneyin.');
    }
    const fetchTable = () => api(base + (teamPage ? '/team' : '/table'));

    // ============ TIME ============
    // Hours arrive per day. Columns are weeks, opened weeks with five day tiles, months or years; like the plan, a week
    // belongs to the month of its Monday.
    const round = (value) => Math.round(value * 100) / 100;
    const shift = (day, n) => {
        const date = new Date(day + 'T12:00:00Z');
        date.setUTCDate(date.getUTCDate() + n);
        return date.toISOString().slice(0, 10);
    };
    const mondays = new Map(),
        mondayOf = (day) => {
            if (!mondays.has(day)) mondays.set(day, shift(day, -((new Date(day + 'T12:00:00Z').getUTCDay() + 6) % 7)));
            return mondays.get(day);
        };
    const makeWeek = (start) => ({
        start,
        end: shift(start, 6),
        days: [0, 1, 2, 3, 4].map((i) => shift(start, i)),
        month: start.slice(0, 7),
        year: start.slice(0, 4),
        now: start === mondayOf(data.today),
    });
    const perWeek = (days) => {
        const out = {};
        for (const [day, hours] of Object.entries(days)) {
            const week = mondayOf(day);
            out[week] = (out[week] || 0) + hours;
        }
        return out;
    };
    const MONTHS = [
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
        ],
        DAYS = ['Pzt', 'Sal', 'Çar', 'Per', 'Cum'];
    const monthName = (key) => MONTHS[Number(key.slice(5)) - 1] + ' ' + key.slice(0, 4);
    let weeks = [],
        columns = [],
        units = [],
        columnAt = new Map(); // units: what is typed in, so weeks and single days
    const openWeeks = new Set();
    function prepare(fresh) {
        // On the team table people take the place of engagements, and their tasks and jobs that of tasks.
        if (teamPage) {
            Object.assign(fresh, { tasks: [], load: {}, engagements: fresh.members, statuses: [], tags: [] });
            for (const p of fresh.members)
                for (const line of p.lines) {
                    line.weeks = perWeek(line.days);
                    for (const [week, h] of Object.entries(line.loose)) line.weeks[week] = (line.weeks[week] || 0) + h;
                }
        }
        for (const task of fresh.tasks) {
            task.raw = JSON.stringify(task);
            for (const role of ['preparer', 'reviewer']) {
                const hours = task.hours[role];
                hours.weeks = {};
                for (const key of ['budget', 'actual']) {
                    hours.weeks[key] = perWeek(hours[key]);
                    for (const [week, h] of Object.entries(hours.loose[key]))
                        hours.weeks[key][week] = (hours.weeks[key][week] || 0) + h;
                }
            }
        }
        fresh.loadWeeks = Object.fromEntries(Object.entries(fresh.load).map(([id, days]) => [id, perWeek(days)]));
        data = fresh;
        weeks = data.weeks.map(makeWeek);
        // People who only fill in their own time start with actual hours; the choice made later is remembered.
        if (!view.chosen && !myPage && !teamPage)
            view.measure =
                data.fields.includes('actual') && !data.engagements.some((e) => e.plan) ? 'actual' : 'budget';
        if (!view.months) view.months = [(weeks.find((w) => w.now) || weeks[0]).month];
    }
    const column = (kind, start, list) => {
        const key = kind[0] + start,
            end = kind === 'day' ? start : list.at(-1).end;
        return {
            kind,
            key,
            start,
            end,
            weeks: list,
            now: kind === 'day' ? start === data.today : list.some((w) => w.now),
        };
    };
    function setColumns() {
        const out = [],
            groups = (key) => {
                const found = new Map();
                for (const w of weeks) {
                    if (!found.has(w[key])) found.set(w[key], []);
                    found.get(w[key]).push(w);
                }
                return [...found];
            };
        const week = (w) => {
            if (view.scale !== 'day' && !openWeeks.has(w.start)) {
                out.push(column('week', w.start, [w]));
                return;
            }
            const open = column('open', w.start, [w]);
            open.days = w.days.map((day) => Object.assign(column('day', day, [w]), { inside: open }));
            out.push(open);
        };
        if (view.scale === 'year' || view.scale === 'month')
            groups(view.scale).forEach(([key, list]) => out.push(column(view.scale, key, list)));
        else if (view.scale === 'free')
            for (const [year, list] of groups('year')) {
                if (view.years.includes(year)) {
                    out.push(column('year', year, list));
                    continue;
                }
                for (const [month, inside] of groups('month').filter(([m]) => m.startsWith(year)))
                    view.months.includes(month) ? inside.forEach(week) : out.push(column('month', month, inside));
            }
        else weeks.forEach(week);
        const size = {
                week: view.measure === 'compare' ? 66 : 52,
                open: view.measure === 'compare' ? 340 : 280,
                month: 96,
                year: 110,
            },
            room = host.clientWidth - 2 - sideWidth(),
            sum = out.reduce((s, c) => s + size[c.kind], 0);
        let left = 0;
        out.forEach((c, i) => {
            c.i = i;
            c.width = sum < room ? Math.floor((size[c.kind] * room) / sum) : size[c.kind];
            c.left = left;
            left += c.width;
        });
        columns = out;
        units = out.flatMap((c) => c.days || [c]);
        units.forEach((u, i) => {
            u.at = i;
        });
        columnAt = new Map([...out, ...units].map((c) => [c.key, c]));
    }
    const amount = (hours, measure, c) =>
        c.kind === 'day'
            ? hours[measure][c.start] || 0
            : round(c.weeks.reduce((s, w) => s + (hours.weeks[measure][w.start] || 0), 0));
    const allOf = (hours, key) => round(Object.values(hours.weeks[key]).reduce((a, b) => a + b, 0));
    // The same rules as capacity.py: the hours of the system or of the person, less holidays and leave.
    const dayLimit = (day, id) => {
        const rules = data.capacity,
            away = rules.leave[id],
            month = Number(day.slice(5, 7)) - 1,
            base = ((rules.own[id]?.[month] ?? rules.limits[month]) / 5) * (1 - (rules.off[day]?.[1] || 0));
        return !away || !(day in away) ? base : away[day] === null ? 0 : Math.max(0, base - away[day]);
    };
    const limitOf = (days, id) => round(days.reduce((s, day) => s + dayLimit(day, id), 0)),
        daysOf = (c) => (c.kind === 'day' ? [c.start] : c.weeks.flatMap((w) => w.days)),
        capacityOf = (c, id) => limitOf(daysOf(c), id);
    const holidayOn = (day) => {
        const off = data.capacity.off[day];
        return off ? off[0] + (off[1] < 1 ? ' (yarım gün)' : '') : '';
    };
    const leaveOn = (id, day) => {
        const away = data.capacity.leave[id];
        return away && day in away ? 'İzin' + (away[day] === null ? '' : ` · ${formatHours(away[day])} sa`) : '';
    };
    // Marks holidays and leave in a cell or day tile, as in the plan.
    function markOff(cell, c, id) {
        if (c.kind === 'day') {
            const text = [holidayOn(c.start), leaveOn(id, c.start)].filter(Boolean).join(' · ');
            if (text) {
                cell.classList.add('day-away');
                cell.title = text;
            }
            return;
        }
        if (c.kind !== 'week') return;
        const count = daysOf(c).filter((day) => leaveOn(id, day)).length,
            left = count && capacityOf(c, id);
        if (!count) return;
        cell.classList.add(left ? 'away-part' : 'away-full');
        cell.title = [
            cell.title,
            left ? `${count} gün izin · ${formatHours(left)} sa çalışabilir` : 'Bütün hafta izinli',
        ]
            .filter(Boolean)
            .join(' · ');
    }
    const loadOf = (id, c) =>
        c.kind === 'day'
            ? data.load[id]?.[c.start] || 0
            : round(c.weeks.reduce((s, w) => s + (data.loadWeeks[id]?.[w.start] || 0), 0));

    // ============ DRAWING ============
    const shape = () =>
        JSON.stringify([
            columns.map((c) => c.key),
            columns[0]?.width,
            data.layout,
            data.fields,
            view.measure,
            view.folded,
            [...expanded],
            data.engagements.map((e) => [e.id, e.plan, e.subs]),
            data.statuses,
            data.tags,
            data.subs,
            shown().map(([e, tasks]) => [
                e.id,
                tasks.map((t) => [t.id, t.name, t.preparer, t.reviewer, t.priority, t.tags, t.can]),
            ]),
        ]);
    let drawn = '';
    function shown() {
        const { engagement, task, narrow, member } = filterTests();
        if (teamPage)
            return data.members.filter(member).map((p) => [p, p.lines.filter((line) => line.source === view.measure)]);
        return data.engagements
            .filter((e) => (!subPage || e.subs.includes(subPage)) && engagement(e))
            .map((e) => {
                const tasks = data.tasks.filter(
                    (t) =>
                        t.engagement === e.id &&
                        task(t) &&
                        !(view.open && outcome(t)) &&
                        (!myPage || (mineOf(t).length && (!view.due || dueOf(t) === view.due))),
                );
                return [e, tasks];
            })
            .filter(([e, tasks]) => tasks.length || (!narrow && !myPage));
    }
    // ---- the filters of the plan: a popup with every field, and up to three of them pinned beside it
    const filterFields = new Map(
            [...byId('eng-filter-popup').querySelectorAll('[data-eng-filter]')].map((node) => [
                node.dataset.engFilter,
                node,
            ]),
        ),
        filterInput = (node) => node.querySelector('input');
    const filterChoices = Object.fromEntries(
            [...filterFields.keys()].filter((key) => key !== 'client').map((key) => [key, []]),
        ),
        chosen = (key) => (filterFields.has(key) ? planSelection(filterInput(filterFields.get(key))) : []);
    const filterCount = () =>
        [...filterFields].filter(([key, node]) =>
            key === 'client' ? filterInput(node).value.trim() : chosen(key).length,
        ).length;
    function filterTests() {
        const picks = Object.fromEntries([...filterFields.keys()].map((key) => [key, chosen(key)])),
            client = fold(filterFields.has('client') ? filterInput(filterFields.get('client')).value.trim() : ''),
            any = (key, values) => !picks[key]?.length || values.some((value) => picks[key].includes(String(value)));
        const people = (t) =>
            rolesOn(t)
                .map((role) => person(t[role]))
                .filter(Boolean);
        return {
            member: (p) =>
                any('person', [p.id]) &&
                any('title', [p.title]) &&
                any('sub', p.subs.length ? p.subs : ['none']) &&
                any(
                    'name',
                    p.lines.filter((line) => line.source === view.measure).map((line) => line.engagement),
                ),
            narrow: ['person', 'title', 'status', 'priority', 'tag'].some((key) => picks[key]?.length),
            engagement: (e) =>
                any('name', [e.id]) &&
                (!client || fold(e.client).includes(client)) &&
                any('sub', e.subs.length ? e.subs : ['none']),
            task: (t) =>
                any(
                    'person',
                    people(t).map((p) => p.id),
                ) &&
                any(
                    'title',
                    people(t).map((p) => p.title),
                ) &&
                any('status', [t.status || 'none']) &&
                any('priority', [t.priority || 'normal']) &&
                any('tag', t.tags),
        };
    }
    let showFilters = () => {};
    function fillFilters() {
        const used = new Set(data.tasks.flatMap((t) => [t.preparer, t.reviewer])),
            people = teamPage ? data.members : data.members.filter((m) => used.has(m.id)),
            fill = (key, items) => filterChoices[key]?.splice(0, Infinity, ...items);
        fill('name', planOptions((teamPage ? data.jobs : data.engagements).map((e) => [String(e.id), e.name])));
        fill('person', planOptions(people.map((m) => [String(m.id), m.name])));
        fill('title', planOptions(people.map((m) => [m.title, m.title])));
        fill('status', [...data.statuses.map((s) => [String(s.id), s.name]), ['none', 'Durum yok']]);
        fill('priority', [
            ['high', 'Yüksek'],
            ['normal', 'Normal'],
            ['low', 'Düşük'],
        ]);
        fill(
            'tag',
            data.tags.map((t) => [String(t.id), t.name]),
        );
        fill('sub', [...data.subs.map((s) => [String(s.id), s.name]), ['none', 'Diğer']]);
        showFilters();
    }
    function setupFilters() {
        const carried = planFilters.take();
        for (const [key, node] of carried ? filterFields : [])
            if (typeof carried[key] === 'string') filterInput(node).value = carried[key];
        planFilters.track(() =>
            Object.fromEntries([...filterFields].map(([key, node]) => [key, filterInput(node).value])),
        );
        for (const [key, choices] of Object.entries(filterChoices))
            mountPlanMulti(filterInput(filterFields.get(key)), choices, filterFields.get(key).dataset.label);
        bindPlanPopover(byId('eng-filter-toggle'), byId('eng-filter-popup'));
        const pinHost = byId('eng-filter-pins'),
            plus = byId('eng-filter-plus'),
            options = byId('eng-pin-options'),
            picking = bindPlanPopover(plus, byId('eng-pin-popup')),
            pinStore = 'planner.engagement.filterPins:' + location.pathname,
            mirrors = new Map();
        let pins = [];
        try {
            const saved = JSON.parse(localStorage.getItem(pinStore));
            if (Array.isArray(saved)) pins = [...new Set(saved.filter((key) => filterFields.has(key)))].slice(0, 3);
        } catch (_) {}
        showFilters = () => {
            for (const node of filterFields.values()) filterInput(node).syncPlanMulti?.();
            for (const [key, control] of mirrors) {
                control.value = filterInput(filterFields.get(key)).value;
                control.syncPlanMulti?.();
            }
            const count = filterCount(),
                badge = byId('eng-filter-count');
            badge.hidden = !count;
            badge.textContent = count;
        };
        const changed = () => {
            showFilters();
            draw();
        };
        const keep = () => {
            try {
                localStorage.setItem(pinStore, JSON.stringify(pins));
            } catch (_) {}
            render();
        };
        function render() {
            pinHost.replaceChildren();
            options.replaceChildren();
            mirrors.clear();
            for (const key of pins) {
                const from = filterFields.get(key),
                    node = from.cloneNode(true),
                    control = filterInput(node);
                node.querySelector('[data-multi-widget]')?.remove();
                control.value = filterInput(from).value;
                if (filterChoices[key]) mountPlanMulti(control, filterChoices[key], from.dataset.label);
                mirrors.set(key, control);
                for (const type of ['input', 'change'])
                    control.addEventListener(type, () => {
                        filterInput(from).value = control.value;
                        changed();
                    });
                const wrap = el('div', 'team-pin'),
                    drop = el('button', 'btn btn-outline btn-sm team-pin-remove', '×');
                drop.type = 'button';
                drop.setAttribute('aria-label', from.dataset.label + ' kısayolunu kaldır');
                drop.addEventListener('click', () => {
                    pins = pins.filter((k) => k !== key);
                    keep();
                    plus.focus();
                });
                wrap.append(node, drop);
                pinHost.append(wrap);
            }
            for (const [key, node] of filterFields)
                if (!pins.includes(key)) {
                    const b = el('button', 'planner-pick-option', node.dataset.label);
                    b.type = 'button';
                    b.addEventListener('click', () => {
                        if (pins.length >= 3) return;
                        picking.close();
                        pins.push(key);
                        keep();
                    });
                    options.append(b);
                }
            plus.disabled = pins.length >= 3;
        }
        for (const node of filterFields.values())
            for (const type of ['input', 'change']) filterInput(node).addEventListener(type, changed);
        byId('eng-filter-reset').addEventListener('click', () => {
            for (const node of filterFields.values()) filterInput(node).value = '';
            changed();
        });
        render();
    }
    // Like the units in the plan: one block per subhub, and one for engagements without a subhub.
    function sections() {
        const list = shown();
        if (!data.subs.length) return [{ sub: null, list }];
        const blocks = data.subs
            .filter((s) => !subPage || s.id === subPage)
            .map((sub) => ({ sub, list: list.filter(([e]) => e.subs.includes(sub.id)) }));
        if (!subPage)
            blocks.push({
                sub: { name: 'Diğer', color: '#8a8a8a', icon: 'fas fa-folder-open' },
                list: list.filter(([e]) => !e.subs.length),
                rest: true,
            });
        return blocks.filter((block) => block.list.length || (!myPage && !block.rest && !filterCount()));
    }
    // How full the person of this cell is in the Hub: the same colours as in the plan. A month or year shows its
    // fullest week.
    function colour(task, role, c) {
        if (!amount(task.hours[role], 'budget', c)) return '';
        const id = task[role];
        if (!id) return ' booked';
        if (c.kind === 'day') return ' booked cell-' + level(loadOf(id, c), capacityOf(c, id));
        const found = c.weeks
            .filter((w) => task.hours[role].weeks.budget[w.start])
            .map((w) => level(data.loadWeeks[id]?.[w.start] || 0, limitOf(w.days, id)));
        return ' booked cell-' + (['red', 'yellow'].find((l) => found.includes(l)) || 'green');
    }
    const inDates = (task, c) =>
        (task.start || task.end) &&
        (!task.start || c.end >= task.start) &&
        (!task.end || (c.kind === 'day' ? c.start : c.weeks[0].start) <= task.end);
    const cellClass = (task, c, role) =>
        c.kind === 'open'
            ? 'gantt-cell ht-cell grid-expanded-cell expanded-week-cell'
            : 'gantt-cell ht-cell' +
              (inDates(task, c) ? ' ht-inside' : '') +
              (role && view.measure !== 'compare' ? colour(task, role, c) : '');
    // The plan marks hours of a week that are not on a day yet with an open ring in the corner.
    function ring(cell, hours, measure, c) {
        const loose = ['open', 'week'].includes(c.kind) && hours.loose[measure]?.[c.weeks[0].start];
        if (!loose) return;
        cell.classList.add('booking-unallocated');
        cell.title = `${formatHours(loose)} saat henüz günlere dağıtılmadı`;
    }
    // Fills a table cell, or half of one: a number, or the five day tiles of an opened week.
    function fill(cell, task, role, c, measure, tint = true) {
        if (measure !== 'compare') ring(cell, task.hours[role], measure, c);
        if (c.kind !== 'open') {
            slot(cell, task, role, c, measure);
            if (task[role]) markOff(cell, c, task[role]);
            return cell;
        }
        cell.append(
            tiles(c, (day) => {
                const hours = task.hours[role],
                    value =
                        measure === 'compare'
                            ? amount(hours, 'budget', day) || amount(hours, 'actual', day)
                            : amount(hours, measure, day),
                    known = tint && task[role] && measure !== 'compare';
                const tile = el(
                    'div',
                    'day-cell' +
                        (value
                            ? ' day-has-hours ' +
                              (known
                                  ? 'day-' + level(loadOf(task[role], day), capacityOf(day, task[role]))
                                  : 'ht-plain')
                            : inDates(task, day)
                              ? ' ht-inside'
                              : ''),
                );
                slot(tile, task, role, day, measure);
                markOff(tile, day, task[role]);
                return tile;
            }),
        );
        return cell;
    }
    function tiles(c, make) {
        const box = el('div', 'day-cells-container');
        box.dataset.open = c.weeks[0].start;
        box.append(...c.days.map(make));
        return box;
    }
    // One cell of hours. Days and weeks can be written by who may; months and years only add up.
    function slot(cell, task, role, c, measure) {
        const hours = task.hours[role],
            budget = amount(hours, 'budget', c),
            actual = amount(hours, 'actual', c);
        cell.classList.add('ht-c');
        if (measure === 'compare') {
            cell.classList.add('ht-pairing');
            if (actual) cell.classList.add(actual > budget ? 'ht-more' : 'ht-fine');
            cell.textContent = budget || actual ? `${formatHours(actual)} / ${formatHours(budget)}` : '';
            return;
        }
        const value = measure === 'budget' ? budget : actual;
        cell.textContent = num(value);
        if (measure === 'actual' && !value && budget) cell.dataset.hint = formatHours(budget);
        if (!canWrite(task, role, measure) || !['day', 'week'].includes(c.kind)) {
            cell.dataset.closed = measure;
            return;
        }
        cell.classList.add('ht-edit');
        cell.tabIndex = -1;
        Object.assign(cell.dataset, { task: task.id, role, at: c.key, measure, v: num(value) });
    }
    const cellLabel = (cell) => {
        const task = taskOf(cell.dataset.task),
            role = cell.dataset.role;
        return `${task.name}, ${ROLE[role]} ${person(task[role])?.name || 'atanmadı'}, ${when(columnAt.get(cell.dataset.at))}, ${cell.dataset.measure === 'budget' ? 'budget' : 'actual'} saat`;
    };
    const when = (c) =>
        c.kind === 'day'
            ? `${DAYS[(new Date(c.start + 'T12:00:00Z').getUTCDay() + 6) % 7]} ${short(c.start)}`
            : short(c.start) + ' haftası';
    // The budget is one number per task; the hours of everyone on it count against it.
    const usedOf = (task) => {
        const sum = (key) => round(roles().reduce((s, role) => s + allOf(task.hours[role], key), 0));
        return { budget: sum('budget'), actual: sum('actual') };
    };
    function budgetCell(td, task) {
        const used = usedOf(task),
            now = view.measure === 'budget' ? used.budget : used.actual,
            name = view.measure === 'budget' ? 'yazılan' : 'actual';
        td.className = 'ht-side ht-total';
        const text = task.budget
                ? `${formatHours(now)} / ${formatHours(task.budget)}`
                : now
                  ? formatHours(now)
                  : task.can.plan
                    ? 'Gir'
                    : '—',
            node = el(task.can.plan ? 'button' : 'span', 'ht-budget' + (task.budget || now ? '' : ' text-muted'), text);
        if (task.budget && now > task.budget) {
            td.classList.add('cell-red');
            td.title = `Budget ${formatHours(round(now - task.budget))} sa aşıldı (${name} ${formatHours(now)}, budget ${formatHours(task.budget)})`;
        } else
            td.title = task.budget
                ? `${formatHours(round(task.budget - now))} sa kaldı (${name} ${formatHours(now)}, budget ${formatHours(task.budget)})`
                : 'Budget girilmedi';
        if (task.can.plan) {
            node.type = 'button';
            node.dataset.budget = task.id;
            node.setAttribute('aria-label', `${task.name}: budget ${text}`);
        }
        td.append(node);
        return td;
    }
    function personButton(parent, task, role, tag) {
        const who = person(task[role]),
            node = el(task.can.plan ? 'button' : 'span', 'ht-who' + (who ? '' : ' ht-nobody'));
        if (tag) node.append(el('b', '', ROLE[role][0]));
        node.append(el('span', '', who ? who.name : task.can.plan ? ROLE[role] + ' seç' : '—'));
        if (who) node.title = `${ROLE[role]}: ${who.name} · ${who.title}`;
        if (task.can.plan) {
            node.type = 'button';
            node.dataset.who = role;
            node.dataset.task = task.id;
        }
        parent.append(node);
    }
    function statusPill(task) {
        const now = data.statuses.find((s) => s.id === task.status),
            node = el(
                task.can.status ? 'button' : 'span',
                'row-status' + (now ? '' : ' row-status-none'),
                now ? now.name : task.can.status ? 'Seç' : '—',
            );
        node.style.setProperty('--c', now?.color || 'var(--border-color)');
        if (task.can.status) {
            node.type = 'button';
            node.dataset.status = task.id;
            node.setAttribute('aria-haspopup', 'menu');
            node.setAttribute('aria-label', `${task.name}: ${now ? now.name : 'status seç'}`);
        }
        return node;
    }
    function noteButton(task, text = false) {
        const last = task.notes.at(-1),
            node = el('button', 'ht-note' + (last ? ' ht-noted' : ''));
        node.type = 'button';
        node.dataset.notes = task.id;
        node.append(
            el('i', 'fas ' + (last ? 'fa-comment-dots' : 'fa-plus')),
            el('span', '', text ? (last ? last.text : 'Not ekle') : last ? String(task.notes.length) : ''),
        );
        node.title = last ? `${last.author} · ${last.when}\n${last.text}` : 'Not ekle';
        node.setAttribute('aria-label', `${task.name}: ${last ? task.notes.length + ' not' : 'not ekle'}`);
        return node;
    }
    function taskName(td, task, small) {
        const line = el('div', 'ht-title');
        if (!myPage && data.layout === 'detail') {
            const toggle = el('button', 'ht-toggle');
            toggle.type = 'button';
            toggle.dataset.expand = task.id;
            toggle.setAttribute('aria-expanded', String(expanded.has(task.id)));
            toggle.setAttribute('aria-label', task.name + ' saatleri');
            toggle.append(el('i', 'fas ' + (expanded.has(task.id) ? 'fa-chevron-down' : 'fa-chevron-right')));
            line.append(toggle);
        }
        const open = el('button', 'ht-open', task.name);
        open.type = 'button';
        open.dataset.edit = task.id;
        line.append(open);
        if (data.fields.includes('priority') && task.priority) {
            const mark = el('i', 'fas ' + (task.priority === 'high' ? 'fa-arrow-up ht-high' : 'fa-arrow-down ht-low'));
            mark.title = task.priority === 'high' ? 'Yüksek öncelik' : 'Düşük öncelik';
            line.append(mark);
        }
        if (data.fields.includes('tags'))
            for (const id of task.tags) {
                const tag = data.tags.find((t) => t.id === id);
                if (tag) {
                    const chip = el('span', 'hub-chip', tag.name);
                    chip.style.setProperty('--chip', tag.color);
                    line.append(chip);
                }
            }
        td.append(line, small);
    }
    function dates(task) {
        const late = task.end && task.end < data.today && !outcome(task),
            text =
                task.start || task.end
                    ? `${short(task.start) || '…'} – ${short(task.end) || '…'}`
                    : task.can.plan
                      ? 'Tarih seç'
                      : 'Tarih yok';
        const node = el(task.can.plan ? 'button' : 'span', 'ht-dates' + (late ? ' ht-late' : ''), text);
        if (task.can.plan) {
            node.type = 'button';
            node.dataset.when = task.id;
            node.title = 'Başlangıç ve bitişi değiştir';
        }
        if (late) node.title = 'Bitiş tarihi geçti';
        return node;
    }
    function lead(row, task, span) {
        const name = el('td', 'sticky-col ht-name'),
            status = el('td', 'ht-side col-status');
        name.rowSpan = status.rowSpan = span;
        taskName(name, task, dates(task));
        status.append(statusPill(task));
        row.append(name, status);
    }
    function closing(row, task, span) {
        const used = budgetCell(el('td'), task),
            td = el('td', 'ht-side ht-note-cell');
        used.rowSpan = td.rowSpan = span;
        td.append(noteButton(task));
        row.append(used, td);
    }
    // Very wide scales draw only the columns near the visible part; the rest is one empty cell on each side.
    let range = [0, 0];
    function across(row, tag, make) {
        const [a, b] = range,
            gap = () => row.append(el(tag, 'ht-gap-cell'));
        if (a) gap();
        for (const c of columns.slice(a, b)) row.append(make(c));
        if (b < columns.length) gap();
    }
    function taskRows(body, task) {
        const list = roles(),
            row = () => {
                const tr = el('tr', 'gantt-row ht-task' + (outcome(task) ? ' ht-closed' : ''));
                tr.dataset.row = task.id;
                body.append(tr);
                return tr;
            };
        const hours = (tr, role, measure, tint = true) =>
            across(tr, 'td', (c) => {
                return fill(el('td', cellClass(task, c, tint && role)), task, role, c, measure, tint);
            });
        if (myPage) {
            const lines = mineOf(task).flatMap((role) =>
                (data.fields.includes('actual') ? ['budget', 'actual'] : ['budget']).map((measure) => [role, measure]),
            );
            lines.forEach(([role, measure], k) => {
                const tr = row(),
                    who = el('td', 'ht-side ht-people-cell ht-my-line');
                if (!k) lead(tr, task, lines.length);
                who.append(el('b', '', ROLE[role]), el('span', '', measure === 'budget' ? 'Budget' : 'Actual'));
                tr.append(who);
                if (!k) closing(tr, task, lines.length);
                hours(tr, role, measure, measure === 'budget');
                if (measure === 'actual') tr.classList.add('ht-my-actual');
            });
            return;
        }
        if (data.layout === 'rows') {
            list.forEach((role, k) => {
                const tr = row();
                if (!k) lead(tr, task, list.length);
                personButton(tr.appendChild(el('td', 'ht-side ht-people-cell')), task, role, list.length > 1);
                if (!k) closing(tr, task, list.length);
                hours(tr, role, view.measure);
            });
            return;
        }
        const tr = row();
        lead(tr, task, 1);
        const people = tr.appendChild(el('td', 'ht-side ht-people-cell'));
        for (const role of list) personButton(people, task, role, list.length > 1);
        closing(tr, task, 1);
        if (data.layout === 'split') {
            across(tr, 'td', (c) => {
                const td = el('td', cellClass(task, c) + ' ht-split');
                for (const role of list) {
                    td.append(
                        fill(
                            el('div', view.measure === 'compare' || c.kind === 'open' ? '' : colour(task, role, c)),
                            task,
                            role,
                            c,
                            view.measure,
                        ),
                    );
                }
                return td;
            });
            return;
        }
        const summed = (c, tile) => {
            const sum = (key) => round(list.reduce((s, role) => s + amount(task.hours[role], key, c), 0)),
                full = list.map((role) => colour(task, role, c)),
                worst = ['red', 'yellow', 'green'].map((l) => ' booked cell-' + l).find((l) => full.includes(l)) || '';
            const text = sums(sum('budget'), sum('actual')),
                td = tile
                    ? el(
                          'div',
                          'day-cell' +
                              (text
                                  ? ' day-has-hours ' +
                                    (worst.includes('cell-') && view.measure !== 'compare'
                                        ? 'day-' + worst.split('cell-')[1]
                                        : 'ht-plain')
                                  : ''),
                          text,
                      )
                    : el(
                          'td',
                          cellClass(task, c) +
                              (view.measure === 'compare'
                                  ? ' ht-pairing' + (sum('actual') > sum('budget') ? ' ht-more' : '')
                                  : worst),
                          text,
                      );
            Object.assign(td.dataset, { sum: task.id, at: c.key });
            return td;
        };
        across(tr, 'td', (c) => {
            if (c.kind !== 'open') {
                const td = summed(c);
                if (view.measure !== 'compare') for (const role of list) ring(td, task.hours[role], view.measure, c);
                return td;
            }
            const td = el('td', cellClass(task, c));
            td.append(tiles(c, (day) => summed(day, true)));
            if (view.measure !== 'compare') for (const role of list) ring(td, task.hours[role], view.measure, c);
            return td;
        });
        if (!expanded.has(task.id)) return;
        for (const role of list)
            for (const measure of data.fields.includes('actual') ? ['budget', 'actual'] : ['budget']) {
                const line = row();
                line.classList.add('ht-detail');
                line.append(
                    el(
                        'td',
                        'sticky-col ht-name ht-detail-label',
                        `${ROLE[role]} · ${measure === 'budget' ? 'Budget' : 'Actual'}`,
                    ),
                );
                line.append(
                    el('td', 'ht-side col-status'),
                    el('td', 'ht-side ht-people-cell', person(task[role])?.name || '—'),
                    el('td', 'ht-side ht-total', num(allOf(task.hours[role], measure))),
                    el('td', 'ht-side ht-note-cell'),
                );
                hours(line, role, measure, measure === 'budget');
            }
    }
    // ---- the team table: one row per person, and one per task or job when opened
    const lineAt = (line, c) =>
            c.kind === 'day' ? line.days[c.start] || 0 : c.weeks.reduce((s, w) => s + (line.weeks[w.start] || 0), 0),
        linesAt = (lines, c) => round(lines.reduce((s, line) => s + lineAt(line, c), 0));
    function teamCell(lines, c, tint, id) {
        const hours = linesAt(lines, c),
            loose =
                ['open', 'week'].includes(c.kind) &&
                round(lines.reduce((s, line) => s + (line.loose[c.weeks[0].start] || 0), 0)),
            td = el('td', 'gantt-cell ht-cell');
        const worst = () => {
            const found = c.weeks.map((w) => level(linesAt(lines, { weeks: [w] }), limitOf(w.days, id)));
            return ['red', 'yellow'].find((l) => found.includes(l)) || 'green';
        };
        if (c.kind === 'open') {
            td.classList.add('grid-expanded-cell', 'expanded-week-cell');
            td.append(
                tiles(c, (day) => {
                    const h = linesAt(lines, day),
                        tile = el(
                            'div',
                            'day-cell grid-day-read' +
                                (h
                                    ? ' day-has-hours ' + (tint ? 'day-' + level(h, capacityOf(day, id)) : 'ht-plain')
                                    : ''),
                            num(h),
                        );
                    markOff(tile, day, id);
                    return tile;
                }),
            );
        } else {
            td.textContent = num(hours);
            if (hours && tint) td.classList.add('booked', 'cell-' + worst());
        }
        if (loose) td.classList.add('booking-unallocated');
        if (hours && tint) {
            const free = round(capacityOf(c, id) - hours);
            td.dataset.breakdown = id;
            td.title = `${formatHours(hours)} sa dolu · ${free < 0 ? formatHours(-free) + ' sa fazla' : formatHours(free) + ' sa boş'}${loose ? ` · ${formatHours(loose)} sa günlere dağıtılmadı` : ''}`;
        }
        if (tint) markOff(td, c, id);
        return td;
    }
    function personBody(who, lines) {
        const body = el('tbody'),
            open = expanded.has(who.id),
            all = (list) =>
                num(round(list.reduce((s, line) => s + Object.values(line.weeks).reduce((a, b) => a + b, 0), 0)));
        const row = body.insertRow(),
            name = el('td', 'sticky-col col-person-single'),
            title = name.appendChild(el('div', 'ht-title')),
            toggle = title.appendChild(el('button', 'ht-toggle ht-person-toggle'));
        row.className = 'gantt-row plan-block-start';
        toggle.type = 'button';
        toggle.dataset.expand = who.id;
        toggle.setAttribute('aria-expanded', String(open));
        toggle.append(el('i', 'fas ' + (open ? 'fa-chevron-down' : 'fa-chevron-right')), el('span', '', who.name));
        name.title = who.name;
        row.append(
            name,
            el('td', 'sticky-col col-title-single', who.title),
            el('td', 'ht-side ht-total', all(lines) || '—'),
        );
        across(row, 'td', (c) => teamCell(lines, c, true, who.id));
        if (!open) return body;
        for (const line of lines) {
            const tr = body.insertRow(),
                label = el('td', 'sticky-col col-person-single ht-line-name'),
                about = [line.role, line.job].filter(Boolean).join(' · ');
            tr.className = 'gantt-row ht-detail';
            label.colSpan = 2;
            label.append(el('div', '', line.name));
            if (about) label.append(el('small', '', about));
            label.title = [line.name, about].filter(Boolean).join('\n');
            tr.append(label, el('td', 'ht-side ht-total', all([line])));
            across(tr, 'td', (c) => teamCell([line], c, false));
        }
        if (!lines.length) {
            const tr = body.insertRow(),
                label = el(
                    'td',
                    'sticky-col col-person-single ht-line-name text-muted',
                    view.measure === 'hub' ? 'Hub’da saati yok' : 'Planda booking’i yok',
                );
            tr.className = 'gantt-row ht-detail';
            label.colSpan = 2;
            tr.append(label, el('td', 'ht-side ht-total'));
            across(tr, 'td', () => el('td', 'gantt-cell ht-cell'));
        }
        return body;
    }
    const sums = (budget, actual) =>
        view.measure === 'compare'
            ? budget || actual
                ? `${formatHours(round(actual))} / ${formatHours(round(budget))}`
                : ''
            : num(round(view.measure === 'budget' ? budget : actual));
    const living = (tasks) => tasks.filter((t) => outcome(t) !== 'cancelled');
    const totalAt = (tasks, c) => {
        const add = (key) =>
            living(tasks).reduce((s, t) => s + rolesOn(t).reduce((u, role) => u + amount(t.hours[role], key, c), 0), 0);
        return sums(add('budget'), add('actual'));
    };
    // Sums of a folded engagement, or empty cells; opened weeks keep their tiles.
    function plainCell(c, tasks) {
        const pair = view.measure === 'compare' ? ' ht-pairing' : '';
        if (c.kind !== 'open') return el('td', 'gantt-cell ht-cell' + pair, totalAt(tasks, c));
        const td = el('td', 'gantt-cell ht-cell grid-expanded-cell expanded-week-cell');
        td.append(
            tiles(c, (day) => {
                const text = totalAt(tasks, day);
                return el('div', 'day-cell grid-day-read' + (text ? ' day-has-hours ht-plain' + pair : ''), text);
            }),
        );
        return td;
    }
    // A folded engagement still says who works on it and how much: hours per person, written / budget, and actual time
    // if used.
    function summary(body, tasks) {
        const row = body.insertRow(),
            live = living(tasks),
            people = new Map(),
            count = el('td', 'sticky-col ht-name'),
            names = el('td', 'ht-side ht-people-cell ht-fold-people'),
            total = el('td', 'ht-side ht-total'),
            done = tasks.filter(outcome).length;
        row.className = 'gantt-row ht-fold';
        for (const task of live)
            for (const role of roles()) {
                const id = task[role],
                    add = (key) => allOf(task.hours[role], key);
                if (!id) continue;
                const sum = people.get(id) || [0, 0];
                people.set(id, [sum[0] + add('budget'), sum[1] + add('actual')]);
            }
        const actual = data.fields.includes('actual'),
            all = [...people]
                .map(([id, sum]) => [person(id)?.name || '—', ...sum.map(round)])
                .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], 'tr')),
            text = ([name, hours, spent]) =>
                `${name} ${formatHours(hours)} sa${actual ? ` · actual ${formatHours(spent)}` : ''}`;
        count.colSpan = 2;
        count.append(
            el('strong', '', `${tasks.length} görev`),
            el('small', '', done ? `${done} tanesi kapandı` : 'Hepsi sürüyor'),
        );
        for (const item of all.slice(0, 3)) {
            const p = el('div', 'ht-fold-person');
            p.append(el('span', '', item[0]), el('b', '', num(view.measure === 'actual' ? item[2] : item[1])));
            names.append(p);
        }
        if (all.length > 3) names.append(el('small', 'text-muted', `+${all.length - 3} kişi`));
        if (!all.length) names.append(el('span', 'text-muted', 'Kişi yok'));
        names.title = all.map(text).join('\n');
        const [used, spent] = ['budget', 'actual'].map((key) => round(live.reduce((s, t) => s + usedOf(t)[key], 0))),
            budget = round(live.reduce((s, t) => s + t.budget, 0));
        total.append(el('div', '', budget ? `${formatHours(used)} / ${formatHours(budget)}` : num(used) || '—'));
        if (actual)
            total.append(el('small', budget && spent > budget ? 'ht-more' : '', `Actual ${formatHours(spent)}`));
        if (budget && used > budget) total.classList.add('cell-red');
        total.title = `Yazılan ${formatHours(used)} sa · budget ${formatHours(budget)} sa${actual ? ` · actual ${formatHours(spent)} sa` : ''}`;
        const written = tasks.reduce((s, t) => s + t.notes.length, 0);
        row.append(count, names, total, el('td', 'ht-side ht-note-cell text-muted', written ? String(written) : ''));
        row.lastChild.title = written ? `${written} not` : '';
        across(row, 'td', (c) => plainCell(c, tasks));
    }
    function engagementBody(engagement, tasks) {
        const body = el('tbody'),
            closed = view.folded.includes(engagement.id),
            side = el('td', 'sticky-col col-engagement engagement-cell'),
            info = side.appendChild(el('div', 'engagement-info'));
        const toggle = el('button', 'ht-toggle');
        toggle.type = 'button';
        toggle.dataset.fold = engagement.id;
        toggle.setAttribute('aria-expanded', String(!closed));
        toggle.setAttribute('aria-label', engagement.name + ' görevleri');
        toggle.append(el('i', 'fas ' + (closed ? 'fa-chevron-right' : 'fa-chevron-down')));
        const title = el('div', 'ht-title');
        title.append(toggle, el('span', 'eng-link', engagement.name));
        title.lastChild.title = engagement.name;
        info.append(title);
        if (engagement.client) info.append(el('small', '', engagement.client));
        const used = round(
                living(tasks).reduce((s, t) => s + usedOf(t)[view.measure === 'budget' ? 'budget' : 'actual'], 0),
            ),
            budget = round(living(tasks).reduce((s, t) => s + t.budget, 0));
        info.append(
            el(
                'small',
                budget && used > budget ? 'ht-more' : '',
                [
                    tasks.length + ' görev',
                    budget ? `${formatHours(used)} / ${formatHours(budget)} sa` : used && formatHours(used) + ' sa',
                ]
                    .filter(Boolean)
                    .join(' · '),
            ),
        );
        info.append(
            el(
                'small',
                engagement.planners.length ? '' : 'ht-gap',
                engagement.planners.length ? 'Planner: ' + engagement.planners.join(', ') : 'Planner yok',
            ),
        );
        if (closed && tasks.length) summary(body, tasks);
        else if (closed || !tasks.length) {
            const row = body.insertRow(),
                text = el('td', 'sticky-col ht-name text-muted');
            row.className = 'gantt-row';
            text.colSpan = 5;
            text.append(el('em', '', 'Henüz görev yok'));
            row.append(text);
            across(row, 'td', (c) => plainCell(c, []));
        } else for (const task of tasks) taskRows(body, task);
        if (engagement.plan && !closed && !myPage) {
            const input = el('input', 'ht-add');
            input.placeholder = '+ Görev ekle';
            input.maxLength = 200;
            input.dataset.add = engagement.id;
            input.title = 'Adını yaz, Enter’a bas';
            input.setAttribute('aria-label', engagement.name + ' için yeni görev');
            info.append(input);
        }
        side.rowSpan = body.rows.length;
        body.rows[0].prepend(side);
        body.rows[0].classList.add('plan-block-start');
        return body;
    }
    // The same headings as the plan: months (and years in Free), totals, then weeks that open into days.
    function heading(table, tasks) {
        const head = table.createTHead(),
            free = view.scale === 'free',
            small = ['month', 'year'].includes(view.scale),
            rows = {},
            add = (name, cls) => {
                rows[name] = head.insertRow();
                rows[name].className = cls;
            };
        if (free) add('year', 'month-row free-year-row');
        add('month', 'month-row');
        add('sum', 'totals-row');
        if (!small) add('week', 'week-header-row');
        const top = head.rows[0],
            count = head.rows.length,
            [a, b] = range;
        for (const [text, cls] of teamPage
            ? [
                  ['Kişi', 'sticky-col col-person-single'],
                  ['Title', 'sticky-col col-title-single'],
                  ['Toplam', 'ht-side ht-total col-budget'],
              ]
            : [
                  ['Engagement', 'sticky-col col-engagement'],
                  ['Görev', 'sticky-col ht-name col-task'],
                  ['Status', 'ht-side col-status'],
                  [
                      myPage ? 'Rolüm' : data.fields.includes('reviewer') ? 'Kişiler' : 'Preparer',
                      'ht-side ht-people-cell col-people',
                  ],
                  ['Budget', 'ht-side ht-total col-budget'],
                  ['Not', 'ht-side ht-note-cell col-note'],
              ]) {
            const th = el('th', cls, text);
            th.rowSpan = count;
            th.scope = 'col';
            top.append(th);
        }
        const gap = (left) => {
                for (const row of head.rows) row.append(el('th', 'ht-gap-cell'));
            },
            seen = columns.slice(a, b);
        if (a) gap();
        const grouped = (key) => {
            const out = [];
            for (const c of seen) {
                const name = key(c);
                if (out.at(-1)?.name === name) out.at(-1).list.push(c);
                else out.push({ name, list: [c] });
            }
            return out;
        };
        const toggler = (th, name, key, open) => {
            th.classList.add('free-toggle');
            th.dataset[name] = key;
            th.tabIndex = 0;
            th.setAttribute('role', 'button');
            th.setAttribute('aria-expanded', String(open));
        };
        if (free)
            for (const { name, list } of grouped((c) => c.weeks[0].year)) {
                const th = el('th', 'free-year', name);
                th.colSpan = list.length;
                toggler(th, 'year', name, list[0].kind !== 'year');
                rows.year.append(th);
            }
        for (const { name, list } of grouped((c) => (c.kind === 'year' ? 'y' + c.start : c.weeks[0].month))) {
            const year = name[0] === 'y',
                th = el('th', 'month-cell', year ? (free ? '' : name.slice(1)) : monthName(name));
            th.colSpan = list.length;
            th.scope = 'colgroup';
            if (free && !year) toggler(th, 'month', name, list[0].kind !== 'month');
            if (small && list[0].now) {
                th.classList.add('planner-current-week');
                th.setAttribute('aria-current', 'date');
            }
            rows.month.append(th);
        }
        for (const c of seen) {
            const text = teamPage ? formatHours(capacityOf(c)) + ' sa' : totalAt(tasks, c);
            if (teamPage) rows.sum.title = 'Kişi başına kapasite';
            rows.sum.append(
                el(
                    'th',
                    'week-total-cell' + (c.kind === 'open' ? ' week-expanded-total' : '') + (text ? ' has-hours' : ''),
                    text,
                ),
            );
        }
        if (!small)
            for (const c of seen) {
                const week = c.weeks[0],
                    open = c.kind === 'open',
                    th = el(
                        'th',
                        'week-cell' +
                            (open ? ' week-expanded-parent' : '') +
                            (['open', 'week'].includes(c.kind) && week.now ? ' planner-current-week' : ''),
                    );
                th.scope = 'col';
                if (c.kind === 'month' || c.kind === 'year') {
                    th.className = 'free-blank';
                    th.textContent = c.weeks.length + ' hafta';
                    rows.week.append(th);
                    continue;
                }
                const still = view.scale === 'day',
                    face = el(still ? 'span' : 'button', still ? '' : 'grid-week-toggle');
                if (!still) {
                    face.type = 'button';
                    face.dataset.week = week.start;
                    face.title = 'Günleri aç veya kapat';
                    face.setAttribute('aria-expanded', String(open));
                }
                const holiday = [...new Set(daysOf(c).map(holidayOn).filter(Boolean))].join(' · ');
                if (holiday && !open) {
                    face.classList.add('has-holiday');
                    face.title = holiday;
                }
                if (!open) face.textContent = short(week.start);
                else {
                    const strip = face.appendChild(el('span', 'day-header-row'));
                    c.days.forEach((day, i) => {
                        const item = strip.appendChild(el('span', 'day-header-item'));
                        item.title = [formatHours(capacityOf(day)) + ' saat kapasite', holidayOn(day.start)]
                            .filter(Boolean)
                            .join(' · ');
                        item.classList.toggle('day-holiday', Boolean(holidayOn(day.start)));
                        item.append(el('span', 'day-name', DAYS[i]), el('span', 'day-date', short(day.start)));
                    });
                }
                if (week.now) th.setAttribute('aria-current', 'date');
                th.append(face);
                rows.week.append(th);
            }
        if (b < columns.length) gap();
    }
    const SIDE = teamPage
            ? [
                  ['--col-person-solo', 150],
                  ['--col-title-solo', 132],
                  ['--col-budget-w', 84],
              ]
            : [
                  ['--sticky-eng-w', 180],
                  ['--col-task-w', 190],
                  ['--sticky-status-w', 118],
                  ['--col-people-w', 150],
                  ['--col-budget-w', 84],
                  ['--col-note-w', 48],
              ],
        sideSize = ([name, width]) => parseFloat(document.documentElement.style.getPropertyValue(name)) || width;
    const sideWidth = () => SIDE.reduce((s, item) => s + sideSize(item), 0),
        pinned = () => host.clientWidth >= sideWidth() + 330;
    function build(list) {
        const table = el('table', `gantt-table ht-table ht-as-${data.layout}${pinned() ? ' ht-pin' : ''}`),
            cols = table.appendChild(el('colgroup')),
            [a, b] = range,
            col = (width) => cols.append(Object.assign(el('col'), { style: 'width:' + width }));
        for (const [name, width] of SIDE) col(`var(${name},${width}px)`);
        if (a) col(columns[a].left + 'px');
        columns.slice(a, b).forEach((c) => col(c.width + 'px'));
        const end = columns.at(-1).left + columns.at(-1).width;
        if (b < columns.length) col(end - columns[b].left + 'px');
        table.style.width = `calc(${SIDE.map(([name, width]) => `var(${name},${width}px)`).join(' + ')} + ${end}px)`;
        heading(
            table,
            list.flatMap(([, tasks]) => tasks),
        );
        for (const [engagement, tasks] of list)
            table.append(teamPage ? personBody(engagement, tasks) : engagementBody(engagement, tasks));
        if (!list.length) {
            const td = table.createTBody().insertRow().insertCell();
            td.colSpan = SIDE.length + b - a + (a ? 1 : 0) + (b < columns.length ? 1 : 0);
            td.className = 'text-muted ht-empty';
            td.textContent = teamPage ? 'Burada kişi yok' : 'Burada engagement yok';
        }
        window.addColumnTools?.(table);
        return table;
    }
    function block(sub, count, table) {
        const outer = el('div', 'gantt-outer'),
            box = outer.appendChild(el('div', 'gantt-table-container'));
        box.append(table);
        if (!sub) {
            outer.classList.add('ht-alone');
            return outer;
        }
        const section = el('div', 'category-section'),
            head = section.appendChild(el('div', 'category-header')),
            title = head.appendChild(el('h2'));
        head.style.borderLeft = '4px solid ' + sub.color;
        title.append(el('i', sub.icon), ' ' + sub.name);
        head.append(el('span', 'category-count', count + (teamPage ? ' kişi' : ' görev')));
        section.append(outer);
        return section;
    }

    // ============ MY TASKS ============
    const mineOf = (task) => roles().filter((role) => data.me && task[role] === data.me),
        rolesOn = (task) => (myPage ? mineOf(task) : roles());
    const DUE = [
        ['', 'Hepsi'],
        ['late', 'Geciken'],
        ['now', 'Bu hafta'],
        ['next', 'Sonra'],
        ['none', 'Tarihi yok'],
    ];
    function dueOf(task) {
        const week = shift(mondayOf(data.today), 6);
        return outcome(task)
            ? 'closed'
            : task.end && task.end < data.today
              ? 'late'
              : !task.start && !task.end
                ? 'none'
                : (task.start || task.end) <= week
                  ? 'now'
                  : 'next';
    }
    function drawDue() {
        const mine = data.tasks.filter((t) => mineOf(t).length && !(view.open && outcome(t)));
        byId('ht-due').replaceChildren(
            ...DUE.map(([key, name]) => {
                const count = key ? mine.filter((t) => dueOf(t) === key).length : mine.length,
                    b = el('button', key === 'late' && count ? 'ht-due-late' : '', `${name} ${count}`);
                b.type = 'button';
                b.dataset.due = key;
                b.setAttribute('aria-pressed', String((view.due || '') === key));
                return b;
            }),
        );
    }

    // What the numbers of one engagement depend on: its tasks and how loaded their people are.
    const contentOf = ([engagement, tasks]) =>
        JSON.stringify([tasks.map((t) => t.raw), tasks.flatMap((t) => [data.load[t.preparer], data.load[t.reviewer]])]);
    let contents = [];
    let parts = [],
        windows = [];
    // Which columns to draw for a scroll position: all of them, or whole weeks around the visible part.
    function rangeFor(left) {
        if (units.length <= 90) return [0, columns.length];
        // Eight hundred pixels on both sides are ready before they are needed.
        const right = left + host.clientWidth + 800;
        let a = columns.findIndex((c) => c.left + c.width > left - 800),
            b = columns.findIndex((c) => c.left > right);
        if (a < 0) a = 0;
        if (b < 0) b = columns.length;
        return [a, b];
    }
    const boxes = () => [...host.querySelectorAll('.gantt-table-container')];
    const nowLeft = () => {
        const now = columns.find((c) => c.now || c.weeks[0].now);
        return now?.left ? now.left + (pinned() ? 0 : SIDE.slice(2).reduce((s, item) => s + sideSize(item), 0)) : 0;
    };
    let toNow = true;
    function draw() {
        const old = boxes(),
            scrolled = old.map((box) => [box.scrollLeft, box.scrollTop]);
        byId('ht-new').hidden = myPage || teamPage || !data.engagements.some((e) => e.plan);
        byId('ht-measure').hidden = !teamPage && (myPage || !data.fields.includes('actual'));
        if (byId('ht-measure').hidden) view.measure = 'budget';
        if (byId('ht-scale')) {
            byId('ht-scale').value = view.scale;
            byId('ht-free').hidden = view.scale !== 'free';
        }
        document
            .querySelectorAll('#ht-measure button')
            .forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.measure === view.measure)));
        byId('ht-open').checked = view.open;
        setColumns();
        range = [0, columns.length];
        parts = [];
        const note = (text, link) => {
            const p = el('p', 'staff-empty', text + ' ');
            if (link && data.manage) {
                const a = el('a', '', 'Kurulumdan ekle');
                a.href = page.dataset.settings;
                p.append(a);
            }
            host.replaceChildren(p);
        };
        if (myPage) drawDue();
        if (myPage && !data.me) {
            note('Hesabın bir kişi kaydına bağlı olmadığı için sana ait görev yok.');
            parts = [];
            return;
        }
        parts = sections();
        const start = nowLeft(),
            lefts = parts.map((_, i) => (toNow || !scrolled[i] ? start : scrolled[i][0]));
        if (!data.engagements.length) {
            note('Bu grupta henüz engagement yok.', true);
            parts = [];
        } else if (!parts.some((part) => part.list.length) && filterCount()) {
            note(teamPage ? 'Filtrelerine uyan kişi yok.' : 'Filtrelerine uyan görev yok.');
            parts = [];
        } else if (myPage && !parts.some((part) => part.list.length)) {
            note(view.due ? 'Bu süzgeçte görevin yok.' : 'Bu grupta sana atanmış açık görev yok.');
            parts = [];
        } else {
            windows = lefts.map(rangeFor);
            host.replaceChildren(
                ...parts.map((part, i) => {
                    range = windows[i];
                    return block(
                        part.sub,
                        teamPage ? part.list.length : part.list.reduce((n, [, tasks]) => n + tasks.length, 0),
                        build(part.list),
                    );
                }),
            );
        }
        boxes().forEach((box, i) => {
            box.scrollLeft = lefts[i];
            if (scrolled[i]) box.scrollTop = scrolled[i][1];
            box.addEventListener('scroll', () => moved(box, i), { passive: true });
        });
        toNow = false;
        drawn = shape();
        contents = parts.map((part) => part.list.map(contentOf));
        window.fitPlanTables?.();
    }
    // Scrolling sideways in a very wide table brings in the next columns.
    let frame = 0;
    function moved(box, i, force = false) {
        if (units.length <= 90 || (frame && !force)) return;
        const work = () => {
            frame = 0;
            const next = rangeFor(box.scrollLeft),
                [a, b] = windows[i] || [0, 0],
                seen = [
                    columns.findIndex((c) => c.left + c.width > box.scrollLeft),
                    columns.findLastIndex((c) => c.left < box.scrollLeft + box.clientWidth),
                ];
            if (!box.isConnected || (!force && ((pen && box.contains(pen.cell)) || (seen[0] >= a && seen[1] < b))))
                return;
            const left = box.scrollLeft;
            range = windows[i] = next;
            box.querySelector('table').replaceWith(build(parts[i].list));
            box.scrollLeft = left;
        };
        if (force) work();
        else frame = requestAnimationFrame(work);
    }
    // After a save: same rows and columns, so only what changed is replaced and a cell being typed in stays untouched.
    function patch() {
        if (myPage) drawDue();
        const tables = host.querySelectorAll('.ht-table');
        setColumns();
        if (!tables.length || drawn !== shape()) {
            redrawKeepingFocus();
            return;
        }
        parts = sections();
        parts.forEach((part, n) => {
            const now = part.list.map(contentOf),
                tasks = part.list.flatMap(([, list]) => list);
            range = windows[n];
            part.list.forEach(([engagement, list], i) => {
                if (now[i] !== contents[n][i]) patchBody(tables[n].tBodies[i], engagementBody(engagement, list));
            });
            tables[n].querySelectorAll('.week-total-cell').forEach((th, i) => {
                th.textContent = totalAt(tasks, columns[range[0] + i]);
                th.classList.toggle('has-hours', !!th.textContent);
            });
            contents[n] = now;
        });
    }
    function patchBody(body, next) {
        const fresh = [...next.rows],
            parts = (td) => (td.matches('.ht-c') ? [td] : [...td.querySelectorAll('.ht-c')]),
            picks = new Set(picked);
        [...body.rows].forEach((row, r) => {
            const other = [...fresh[r].cells];
            row.className = fresh[r].className;
            [...row.cells].forEach((cell, c) => {
                const from = other[c],
                    mine = parts(cell),
                    theirs = parts(from);
                if (cell !== mine[0]) {
                    cell.className = from.className;
                    cell.title = from.title;
                }
                if (mine.length && mine.length === theirs.length) {
                    [...cell.children].forEach((half, h) => {
                        if (!half.matches('.ht-c,.ht-in') && from.children[h]) {
                            half.className = from.children[h].className;
                            half.title = from.children[h].title;
                        }
                    });
                    mine.forEach((item, i) => {
                        item.className =
                            theirs[i].className + (picks.has(item) && picked.length > 1 ? ' ht-picked' : '');
                        if ('v' in theirs[i].dataset) item.dataset.v = theirs[i].dataset.v;
                        for (const key of ['hint'])
                            if (theirs[i].dataset[key]) item.dataset[key] = theirs[i].dataset[key];
                            else delete item.dataset[key];
                        item.title = theirs[i].title;
                        if (item === pen?.cell) {
                            if (!pen.typed) {
                                pen.input.value = item.dataset.v;
                                pen.input.select();
                            }
                        } else if (item.textContent !== theirs[i].textContent) item.textContent = theirs[i].textContent;
                    });
                    return;
                }
                if (cell.innerHTML === from.innerHTML) return;
                const active = document.activeElement,
                    inside = cell.contains(active),
                    key = inside ? keyOf(active) : '';
                if (inside && active.matches('.ht-add,.ht-budget-in')) return;
                cell.replaceChildren(...from.childNodes);
                if (key) cell.querySelector(key)?.focus({ preventScroll: true });
            });
        });
    }
    const keyOf = (node) =>
        node?.dataset
            ? [
                  'task',
                  'role',
                  'at',
                  'measure',
                  'status',
                  'add',
                  'who',
                  'edit',
                  'expand',
                  'fold',
                  'notes',
                  'focus',
                  'when',
                  'due',
                  'budget',
                  'week',
                  'month',
                  'year',
              ]
                  .filter((k) => k in node.dataset)
                  .map((k) => `[data-${k}="${node.dataset[k]}"]`)
                  .join('')
            : '';
    function redrawKeepingFocus() {
        const writing = pen && { key: keyOf(pen.cell), value: pen.input.value, typed: pen.typed },
            old = document.activeElement,
            key = !writing && host.contains(old) ? keyOf(old) : '',
            typed = old?.matches?.('.ht-add') && old.value ? old.value : null;
        pen = null;
        closeForm();
        pick([]);
        draw();
        if (writing) {
            const cell = host.querySelector('.ht-edit' + writing.key);
            if (cell) {
                open(cell);
                if (writing.typed) {
                    pen.input.value = writing.value;
                    pen.typed = true;
                    pen.input.setSelectionRange(writing.value.length, writing.value.length);
                }
            }
            return;
        }
        const next = key && host.querySelector(key);
        if (!next) return;
        next.focus({ preventScroll: true });
        if (typed !== null) next.value = typed;
    }
    let requested = 0;
    async function refresh(full = false) {
        const mine = ++requested;
        try {
            const fresh = await fetchTable();
            if (mine !== requested) return;
            prepare(fresh);
            fillFilters();
            periods.clear();
            if (full) redrawKeepingFocus();
            else patch();
            showLoad();
            drawNotes();
        } catch (err) {
            fail(err);
        }
    }
    // Saves run one after another; the table is read again when the last one is done.
    let queue = Promise.resolve(),
        waiting = 0;
    function save(work) {
        waiting++;
        const result = queue.then(work);
        queue = result.catch(() => {});
        return result.finally(() => {
            if (!--waiting) return refresh();
        });
    }

    // ============ HOURS ============
    // Cells are plain text until one is opened; the open one holds the only input of the table.
    let pen = null,
        picked = [],
        undoCard = null,
        lastWeek = '';
    const attr = (cell, ...names) => names.map((n) => `[data-${n}="${cell.dataset[n]}"]`).join('');
    const line = (cell) => [...cell.closest('tr').querySelectorAll('.ht-edit' + attr(cell, 'task', 'role', 'measure'))];
    const below = (cell, scope = host) => [
        ...scope.querySelectorAll('.ht-edit' + attr(cell, 'at') + (myPage ? attr(cell, 'measure') : '')),
    ];
    function pick(list) {
        picked.forEach((c) => c.classList.remove('ht-picked'));
        picked = list;
        if (list.length > 1) list.forEach((c) => c.classList.add('ht-picked'));
    }
    function pickTo(end, from = pen?.cell) {
        const all = from ? line(from) : [],
            i = all.indexOf(from),
            k = all.indexOf(end);
        if (i >= 0 && k >= 0) pick(all.slice(Math.min(i, k), Math.max(i, k) + 1));
    }
    const most = (cell) => (cell.dataset.at[0] === 'd' ? 24 : 120);
    const parse = (text, max) => {
        const value = text.trim() === '' ? 0 : Number(text.trim().replace(',', '.'));
        return Number.isFinite(value) && value >= 0 && value <= max ? round(value) : null;
    };
    function open(cell) {
        if (pen?.cell === cell) return;
        shut();
        pick([cell]);
        const input = el('input', 'ht-in');
        input.inputMode = 'decimal';
        input.autocomplete = 'off';
        input.value = cell.dataset.v;
        input.setAttribute('aria-label', cellLabel(cell));
        pen = { cell, input, typed: false };
        cell.replaceChildren(input);
        input.addEventListener('input', () => {
            if (pen?.input === input) pen.typed = true;
        });
        cell.scrollIntoView({ block: 'nearest', inline: 'nearest' });
        input.focus({ preventScroll: true });
        input.select();
        lastWeek = columnAt.get(cell.dataset.at).weeks[0].start;
        showLoad();
    }
    function shut() {
        if (!pen) return;
        const { cell, input, typed } = pen,
            list = picked;
        pen = null;
        cell.textContent = cell.dataset.v;
        pick([]);
        if (!typed) return;
        const targets = list.length > 1 && list.includes(cell) ? list : [cell],
            max = Math.min(...targets.map(most)),
            hours = parse(input.value, max);
        if (hours === null) {
            showToast(`Saat 0 ile ${max} arasında bir sayı olmalı.`, 4000);
            return;
        }
        if (targets.length > 1 || num(hours) !== cell.dataset.v) write(targets.map((item) => [item, hours]));
    }
    function offerUndo(task, role, measure, before, count) {
        undoCard?.remove();
        if (!before.length) return;
        const bar = el('div', 'booking-undo'),
            button = el('button', 'btn btn-outline btn-sm', 'Geri al');
        button.type = 'button';
        bar.append(el('span', '', count > 1 ? `${count} hücre kaydedildi.` : 'Kaydedildi.'), button);
        const card = (undoCard = toastStack.add(bar, 20000));
        button.addEventListener('click', () => {
            card.remove();
            takeBack(task, role, measure, before);
        });
    }
    const takeBack = (task, role, measure, before) =>
        save(() => api(`${base}/task/${task}/hours`, { role, measure, scale: 'restore', cells: before })).then(
            () => showToast('Geri alındı.'),
            fail,
        );
    // Hours outside the dates of a task are saved, and whoever may plan it is asked: move the dates, or take the hours
    // back. Returns whether it asked.
    let datesCard = null;
    function offerDates(id, spans, undo, done) {
        datesCard?.remove();
        const task = taskOf(id);
        if (!task?.can.plan || (!task.start && !task.end)) return false;
        // A week that overlaps the dates is inside; one before starts on its Monday, one after ends on its Friday.
        const early = spans
                .filter(([, last]) => task.start && last < task.start)
                .map(([first]) => first)
                .sort()[0],
            late = spans
                .filter(([first]) => task.end && first > task.end)
                .map(([, last]) => last)
                .sort()
                .at(-1);
        if (!early && !late) return false;
        const start = early || task.start,
            end = late || task.end,
            span = (a, b) => `${short(a) || '…'} – ${short(b) || '…'}`,
            card = el('div', 'booking-undo ht-dates-ask'),
            text = el('div'),
            buttons = el('div', 'ht-dates-buttons'),
            yes = el('button', 'btn btn-primary btn-sm', 'Güncelle'),
            no = el('button', 'btn btn-outline btn-sm', 'Geri al');
        text.append(
            el('strong', '', `“${task.name}” ${span(task.start, task.end)} arasında, yazdığın saat bunun dışında.`),
            el('span', '', `Tarihler ${span(start, end)} olarak güncellensin mi?`),
        );
        yes.type = no.type = 'button';
        buttons.append(yes, no);
        card.append(text, buttons);
        const shown = (datesCard = toastStack.add(card, 45000));
        no.addEventListener('click', () => {
            shown.remove();
            undo();
        });
        yes.addEventListener('click', () => {
            shown.remove();
            save(() => api(`${base}/task/${id}`, { start, end })).then(() => {
                showToast('Tarihler güncellendi.');
                done();
            }, fail);
        });
        return true;
    }
    function write(cells) {
        // cells: [[cell, hours]] of one line; opened weeks may put days between weeks, and those are saved on their
        // own.
        const { task, role, measure } = cells[0][0].dataset,
            old = cells.map(([cell]) => [cell, cell.dataset.v]),
            items = (kind) =>
                cells
                    .filter(([cell]) => cell.dataset.at[0] === kind)
                    .map(([cell, hours]) => ({ start: cell.dataset.at.slice(1), hours }));
        const sets = [
            ['week', items('w')],
            ['day', items('d')],
        ].filter(([, list]) => list.length);
        const spans = cells
            .filter(([, hours]) => hours)
            .map(([cell]) => columnAt.get(cell.dataset.at))
            .map((c) => (c.kind === 'day' ? [c.start, c.start] : [c.start, c.weeks[0].days[4]]));
        for (const [cell, hours] of cells) {
            cell.dataset.v = num(hours);
            if (cell !== pen?.cell) cell.textContent = num(hours);
        }
        save(async () => {
            const before = [];
            for (const [scale, list] of sets)
                before.push(...(await api(`${base}/task/${task}/hours`, { role, measure, scale, cells: list })).before);
            return before;
        }).then(
            (before) => {
                const undo = () => offerUndo(task, role, measure, before, cells.length);
                if (before.length && offerDates(Number(task), spans, () => takeBack(task, role, measure, before), undo))
                    undoCard?.remove();
                else undo();
            },
            (err) => {
                fail(err);
                for (const [cell, v] of old) {
                    cell.dataset.v = v;
                    if (cell !== pen?.cell) cell.textContent = v;
                }
            },
        );
    }
    function step(cell, by) {
        const all = line(cell),
            next = all[all.indexOf(cell) + by];
        if (next) {
            open(next);
            return;
        }
        const unit = units[columnAt.get(cell.dataset.at).at + by],
            column = unit?.inside || unit,
            box = cell.closest('.gantt-table-container'),
            key = attr(cell, 'task', 'role', 'measure');
        if (!column) return;
        shut();
        box.scrollLeft = Math.max(0, column.left - box.clientWidth / 3);
        moved(box, boxes().indexOf(box), true);
        const found = box.querySelector(`.ht-edit${key}[data-at="${unit.key}"]`);
        if (found) open(found);
    }
    host.addEventListener('mousedown', (event) => {
        const cell = event.target.closest('.ht-edit');
        if (!cell || event.button || pen?.cell === cell) return;
        event.preventDefault();
        const from = pen?.cell;
        shut();
        closeForm();
        // Nothing opens until the button is released: one cell is typed in place, several get a form, like in the plan.
        if (event.shiftKey && from && from !== cell) {
            pickTo(cell, from);
            if (picked.length > 1) {
                openForm();
                return;
            }
        }
        dragging = cell;
        pick([cell]);
        cell.classList.add('ht-picked');
    });
    let dragging = null;
    // A cell that cannot be typed in says why. The sum of a task opens its rows and goes on in the right one.
    host.addEventListener('click', (event) => {
        const cell = event.target.closest('[data-sum]') || event.target.closest('.ht-task .ht-cell');
        if (!cell || event.target.closest('.ht-edit,.ht-in') || hoursForm.style.display === 'block') return;
        const c = columnAt.get(cell.dataset.at),
            wide = ['month', 'year'].includes(view.scale) || (c && !['day', 'week', 'open'].includes(c.kind));
        if (cell.dataset.sum && !wide) {
            const task = taskOf(cell.dataset.sum),
                actual = data.fields.includes('actual'),
                mine = mineOf(task),
                rights = [];
            // What is on screen comes first: budget for planners, actual for one's own row.
            for (const measure of view.measure === 'actual'
                ? ['actual', 'budget']
                : task.can.plan
                  ? ['budget', 'actual']
                  : ['actual'])
                for (const role of measure === 'actual' ? [...mine, ...roles()] : roles())
                    if ((measure === 'budget' || actual) && canWrite(task, role, measure)) rights.push([role, measure]);
            if (!rights.length) {
                explain(view.measure === 'actual' ? 'actual' : 'budget');
                return;
            }
            if (!expanded.has(task.id)) {
                expanded.add(task.id);
                redrawKeepingFocus();
            }
            const [role, measure] = rights[0],
                target = host.querySelector(
                    `.ht-edit[data-task="${task.id}"][data-role="${role}"][data-measure="${measure}"][data-at="${c.key}"]`,
                );
            if (target) open(target);
            return;
        }
        if (wide) showToast('Ay ve yıl kutuları toplamdır. Saat yazmak için Haftalık veya Günlük ölçeğini seç.', 4500);
        else if (view.measure === 'compare')
            showToast('Karşılaştır yalnızca gösterir. Saat yazmak için yukarıdan Budget veya Actual’ı seç.', 4500);
        else if (event.target.closest('[data-closed]')) explain(event.target.closest('[data-closed]').dataset.closed); // Not the gap between two day tiles.
    });
    const explain = (measure) =>
        showToast(
            measure === 'actual'
                ? 'Actual saati preparer ve reviewer yalnızca kendi satırına yazar.'
                : 'Budget saatlerini bu işin planner’ı ve grup yöneticileri yazar.' +
                      (data.fields.includes('actual') ? ' Kendi actual saatin için yukarıdan Actual’ı seç.' : ''),
            4500,
        );
    host.addEventListener('mouseover', (event) => {
        if (!dragging || !(event.buttons & 1)) return;
        const cell = event.target.closest('.ht-edit');
        if (cell && dragging.isConnected) {
            pickTo(cell, dragging);
            if (picked.length === 1) picked[0].classList.add('ht-picked');
        }
    });
    window.addEventListener('mouseup', () => {
        if (!dragging) return;
        const cell = dragging;
        dragging = null;
        if (!cell.isConnected) {
            pick([]);
            return;
        }
        if (picked.length > 1) openForm();
        else open(cell);
    });
    host.addEventListener('focusin', (event) => {
        if (event.target.matches('.ht-edit')) open(event.target);
    });
    host.addEventListener('focusout', (event) => {
        if (pen && event.target === pen.input && document.hasFocus()) shut();
    });
    host.addEventListener('keydown', (event) => {
        const input = event.target;
        if (input.matches('[data-add]') && event.key === 'Enter' && input.value.trim()) {
            const name = input.value;
            input.value = '';
            save(() => api(base + '/tasks', { engagement_id: Number(input.dataset.add), name })).catch((err) => {
                fail(err);
                input.value = name;
            });
            return;
        }
        if (['Enter', ' '].includes(event.key) && input.matches('.free-toggle')) {
            event.preventDefault();
            input.click();
            return;
        }
        if (!pen || input !== pen.input) return;
        const { cell } = pen;
        if (event.key === 'Escape') {
            event.preventDefault();
            input.value = cell.dataset.v;
            pen.typed = false;
            pick([cell]);
            input.select();
            return;
        }
        const side = { ArrowLeft: -1, ArrowRight: 1 }[event.key],
            up = { ArrowUp: -1, ArrowDown: 1, Enter: event.shiftKey ? -1 : 1 }[event.key];
        if (side) {
            if (event.shiftKey) {
                const all = line(cell),
                    end = picked.length > 1 ? (picked[0] === cell ? picked.at(-1) : picked[0]) : cell,
                    to = all[all.indexOf(end) + side];
                if (to) {
                    event.preventDefault();
                    pickTo(to);
                }
                return;
            }
            const whole = input.selectionStart === 0 && input.selectionEnd === input.value.length,
                edge = side < 0 ? input.selectionEnd === 0 : input.selectionStart === input.value.length;
            if (whole || edge) {
                event.preventDefault();
                step(cell, side);
            }
        }
        if (event.key === 'Tab') {
            event.preventDefault();
            step(cell, event.shiftKey ? -1 : 1);
        }
        if (up) {
            event.preventDefault();
            const all = below(cell),
                next = all[all.indexOf(cell) + up];
            if (next) open(next);
            else input.blur();
        }
        if (event.key === 'Delete' && picked.length > 1) {
            event.preventDefault();
            const list = picked;
            pen.typed = false;
            pick([cell]);
            write(list.map((item) => [item, 0]));
            input.value = '';
        }
    });
    host.addEventListener('paste', (event) => {
        const text = event.clipboardData?.getData('text') || '';
        if (!pen || event.target !== pen.input || !/[\t\n]/.test(text.trim())) return;
        event.preventDefault();
        const { cell } = pen,
            rows = text
                .replace(/\r/g, '')
                .replace(/\n$/, '')
                .split('\n')
                .map((r) => r.split('\t')),
            all = below(cell, cell.closest('table')),
            from = all.indexOf(cell),
            jobs = [];
        rows.forEach((values, r) => {
            const first = all[from + r];
            if (!first) return;
            const cells = line(first),
                start = cells.indexOf(first),
                list = values
                    .map((value, c) => cells[start + c] && [cells[start + c], parse(value, most(cells[start + c]))])
                    .filter(Boolean);
            if (list.length) jobs.push(list);
        });
        if (jobs.flat().some(([, hours]) => hours === null)) {
            showToast('Yapıştırılan alanda saat olmayan veya çok büyük bir değer var.', 5000);
            return;
        }
        pen.typed = false;
        jobs.forEach(write);
        pen.input.value = pen.cell.dataset.v;
    });
    // ---- the form for several cells of one line
    const hoursForm = byId('ht-hours'),
        hoursInput = hoursForm.querySelector('input'),
        hoursRows = byId('ht-hours-rows'),
        hoursError = hoursForm.querySelector('.hub-error');
    function closeForm() {
        if (hoursForm.style.display !== 'block') return;
        hoursForm.style.display = 'none';
        pick([]);
    }
    function paintForm() {
        const { task: id, role, measure } = picked[0].dataset,
            task = taskOf(id),
            max = Math.min(...picked.map(most)),
            typed = hoursInput.value.trim() === '' ? null : parse(hoursInput.value, max);
        hoursRows.replaceChildren(
            ...picked.map((cell) => {
                const c = columnAt.get(cell.dataset.at),
                    old = amount(task.hours[role], measure, c),
                    next = typed ?? old,
                    row = el('div', 'ht-hours-row');
                if (measure === 'budget') {
                    const who = task[role],
                        cap = capacityOf(c, who),
                        sum = who ? round(loadOf(who, c) + (outcome(task) === 'cancelled' ? 0 : next - old)) : next;
                    if (who) row.classList.add('cell-' + level(sum, cap));
                    row.append(
                        el('strong', '', when(c)),
                        el(
                            'span',
                            '',
                            who
                                ? `${formatHours(sum)} / ${formatHours(cap)} sa · ${sum > cap ? formatHours(round(sum - cap)) + ' sa aşım' : formatHours(round(cap - sum)) + ' sa boş'}`
                                : `${formatHours(next)} sa`,
                        ),
                    );
                } else
                    row.append(
                        el('strong', '', when(c)),
                        el(
                            'span',
                            '',
                            `Actual ${formatHours(next)} · budget ${formatHours(amount(task.hours[role], 'budget', c))} sa`,
                        ),
                    );
                return row;
            }),
        );
        const change =
                typed === null
                    ? 0
                    : round(
                          picked.reduce(
                              (s, cell) => s + typed - amount(task.hours[role], measure, columnAt.get(cell.dataset.at)),
                              0,
                          ),
                      ),
            used = round(usedOf(task)[measure] + change),
            over = task.budget && used > task.budget,
            line = byId('ht-hours-budget');
        line.className = over ? 'ht-more' : 'text-muted';
        line.textContent = task.budget
            ? `Görev budget’ı: ${formatHours(used)} / ${formatHours(task.budget)} sa${over ? ` (${formatHours(round(used - task.budget))} sa aşım)` : ''}`
            : 'Görevin budget’ı girilmemiş.';
    }
    function openForm() {
        const { task: id, role, measure } = picked[0].dataset,
            task = taskOf(id),
            values = new Set(picked.map((cell) => cell.dataset.v));
        byId('ht-hours-title').textContent = `${person(task[role])?.name || ROLE[role]} · ${task.name}`;
        hoursForm.querySelector('label span').textContent =
            `${picked.length} hücrenin her birine ${measure === 'budget' ? 'budget' : 'actual'} saat`;
        hoursInput.value = values.size === 1 ? [...values][0] : '';
        hoursInput.placeholder = values.size === 1 ? '0' : 'Farklı saatler';
        hoursError.textContent = '';
        paintForm();
        // Below the chosen cells (or above, near the bottom of the window), so they stay in view.
        positionCellPopup(hoursForm, picked.at(-1));
        const first = picked[0].getBoundingClientRect(),
            { width, height } = hoursForm.getBoundingClientRect(),
            scale = width / hoursForm.offsetWidth || 1;
        hoursForm.style.left = Math.max(8, Math.min(first.left, innerWidth - width - 8)) / scale + 'px';
        hoursForm.style.top =
            (first.bottom + height + 16 <= innerHeight ? first.bottom + 8 : Math.max(8, first.top - height - 8)) /
                scale +
            'px';
        hoursInput.focus({ preventScroll: true });
        hoursInput.select();
    }
    function saveForm(hours) {
        const list = picked.filter((cell) => cell.isConnected);
        closeForm();
        if (list.length) write(list.map((cell) => [cell, hours]));
    }
    hoursInput.addEventListener('input', () => {
        hoursError.textContent = '';
        paintForm();
    });
    hoursForm.querySelector('form').addEventListener('submit', (event) => {
        event.preventDefault();
        const max = Math.min(...picked.map(most)),
            hours = hoursInput.value.trim() === '' ? null : parse(hoursInput.value, max);
        if (hours === null) {
            hoursError.textContent = `0 ile ${max} arasında bir saat yaz.`;
            hoursInput.focus();
            return;
        }
        saveForm(hours);
    });
    byId('ht-hours-clear').addEventListener('click', () => saveForm(0));
    hoursForm.addEventListener('click', (event) => {
        if (event.target.closest('[data-close]')) closeForm();
    });
    hoursForm.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') {
            event.preventDefault();
            event.stopPropagation();
            closeForm();
        }
    });
    document.addEventListener('mousedown', (event) => {
        if (!hoursForm.contains(event.target) && !event.target.closest('.ht-edit')) closeForm();
    });

    // ---- start and end, changed from the table
    const whenBox = byId('ht-when'),
        whenForm = whenBox.querySelector('form'),
        whenError = whenBox.querySelector('.hub-error');
    let whenFor = null;
    function closeWhen(focus = false) {
        if (!whenFor) return;
        whenBox.style.display = 'none';
        const id = whenFor;
        whenFor = null;
        if (focus) host.querySelector(`[data-when="${id}"]`)?.focus({ preventScroll: true });
    }
    function openWhen(button) {
        const task = taskOf(button.dataset.when);
        if (whenFor === task.id) {
            closeWhen(true);
            return;
        }
        whenFor = task.id;
        byId('ht-when-title').textContent = task.name;
        whenError.textContent = '';
        whenForm.elements.start.value = task.start;
        whenForm.elements.end.value = task.end;
        positionCellPopup(whenBox, button);
        whenForm.elements.start.focus({ preventScroll: true });
    }
    function saveWhen(start, end) {
        if (start && end && end < start) {
            whenError.textContent = 'Bitiş, başlangıçtan önce olamaz.';
            return;
        }
        const id = whenFor;
        closeWhen(true);
        save(() => api(`${base}/task/${id}`, { start, end })).then(() => showToast('Tarihler kaydedildi.'), fail);
    }
    whenForm.addEventListener('submit', (event) => {
        event.preventDefault();
        if ([...whenForm.elements].some((field) => field.validity?.badInput)) {
            whenError.textContent = 'Tarihi tamamla.';
            return;
        }
        saveWhen(whenForm.elements.start.value, whenForm.elements.end.value);
    });
    whenBox.addEventListener('click', (event) => {
        if (event.target.closest('[data-close]')) closeWhen(true);
        if (event.target.closest('[data-clear]')) saveWhen('', '');
    });
    whenBox.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') {
            event.preventDefault();
            event.stopPropagation();
            closeWhen(true);
        }
    });
    document.addEventListener('mousedown', (event) => {
        if (!whenBox.contains(event.target) && !event.target.closest('[data-when]')) closeWhen();
    });

    // The budget of a task is typed in its own cell.
    function writeBudget(button) {
        const task = taskOf(button.dataset.budget),
            input = el('input', 'ht-budget-in');
        let done = false;
        input.inputMode = 'decimal';
        input.value = task.budget ? formatHours(task.budget) : '';
        input.setAttribute('aria-label', task.name + ' budget, saat');
        const finish = (keep) => {
            if (done) return;
            done = true;
            const hours = parse(input.value, 10000);
            input.replaceWith(button);
            if (!keep || hours === task.budget) return;
            if (hours === null) {
                showToast('Budget 0 ile 10.000 arasında bir sayı olmalı.', 4000);
                return;
            }
            save(() => api(`${base}/task/${task.id}`, { budget: hours })).catch(fail);
        };
        input.addEventListener('keydown', (event) => {
            if (event.key === 'Enter' || event.key === 'Escape') {
                event.preventDefault();
                finish(event.key === 'Enter');
                host.querySelector(`[data-budget="${task.id}"]`)?.focus({ preventScroll: true });
            }
        });
        input.addEventListener('blur', () => finish(true));
        button.replaceWith(input);
        input.focus();
        input.select();
    }

    // ============ LOAD ============
    const level = (hours, cap) => (hours > cap ? 'red' : cap && hours >= cap * 0.85 ? 'yellow' : 'green');
    function meter(hours, cap, label) {
        const bar = el('span', 'ht-meter ht-' + level(hours, cap));
        bar.title = `${label}: ${formatHours(hours)} / ${formatHours(cap)} sa`;
        const fill = el('i');
        fill.style.width = Math.min(100, cap ? (100 * hours) / cap : 0) + '%';
        bar.append(fill);
        return bar;
    }
    // Load of everyone in one period, with other groups and the plan; kept until something is saved.
    const periods = new Map(),
        periodLoad = (from, to) => {
            const key = from + '|' + to;
            if (!periods.has(key)) periods.set(key, api(base + '/load?' + new URLSearchParams({ from, to })));
            return periods.get(key);
        };
    let loadShown = 0;
    async function showLoad() {
        const box = byId('ht-load'),
            c = pen && columnAt.get(pen.cell.dataset.at),
            task = pen && taskOf(pen.cell.dataset.task),
            role = pen?.cell.dataset.role;
        if (!c || !data) return;
        const who = person(task[role]),
            mine = ++loadShown;
        if (!who) {
            box.replaceChildren(
                el('span', 'text-muted', `${ROLE[role]} seçilmemiş. Kişi seçince ${when(c)} yoğunluğu burada görünür.`),
            );
            return;
        }
        let result;
        try {
            result = await periodLoad(c.start, c.end);
        } catch (err) {
            periods.clear();
            return;
        }
        if (mine !== loadShown) return;
        const [here, others, plan] = result.load[who.id] || [0, 0, 0],
            cap = result.own[who.id] ?? result.capacity,
            nodes = [
                el('strong', '', who.name),
                el('span', '', when(c)),
                meter(here + others, cap, 'Hub'),
                el(
                    'span',
                    '',
                    `Hub ${formatHours(round(here + others))} / ${formatHours(cap)} sa${others ? ` (bu grup ${formatHours(here)}, diğer gruplar ${formatHours(others)})` : ''}`,
                ),
                meter(plan, cap, 'Plan'),
                el('span', '', `Plan ${formatHours(plan)} sa`),
            ];
        {
            const job = round(
                    living(data.tasks.filter((t) => t.engagement === task.engagement)).reduce(
                        (s, t) =>
                            s +
                            roles().reduce((u, r) => u + (t[r] === who.id ? amount(t.hours[r], 'budget', c) : 0), 0),
                        0,
                    ),
                ),
                booked = result.booked[`${who.id}:${task.engagement}`] || 0;
            nodes.push(
                el(
                    'span',
                    job > booked ? 'ht-gap' : 'text-muted',
                    booked
                        ? `Bu işte booking ${formatHours(booked)}, görev ${formatHours(job)} sa`
                        : job
                          ? `Bu işte ${formatHours(job)} sa görev var, planda booking yok`
                          : 'Bu işte booking yok',
                ),
            );
        }
        box.replaceChildren(...nodes);
    }

    // ============ STATUS MENU ============
    const menu = byId('status-menu');
    let menuFor = null;
    function closeMenu(focus = false) {
        if (!menuFor) return;
        menu.style.display = 'none';
        const back = menuFor;
        menuFor = null;
        back.removeAttribute('aria-expanded');
        if (focus) back.focus({ preventScroll: true });
    }
    function openMenu(button) {
        const task = taskOf(button.dataset.status),
            option = (s) => {
                const node = el('button', 'status-option');
                node.type = 'button';
                node.setAttribute('role', 'menuitem');
                const dot = el('i');
                if (s.color) dot.style.background = s.color;
                node.append(dot, s.name);
                if (s.id === task.status) node.setAttribute('aria-current', 'true');
                node.addEventListener('click', () => {
                    closeMenu(true);
                    if (s.id !== task.status)
                        save(() => api(`${base}/task/${task.id}`, { status_id: s.id })).catch(fail);
                });
                return node;
            };
        menu.replaceChildren(
            ...data.statuses.map(option),
            ...(task.status || !data.statuses.length
                ? [option({ id: null, name: data.statuses.length ? 'Boş bırak' : 'Kurulum’da henüz durum yok' })]
                : []),
        );
        menuFor = button;
        button.setAttribute('aria-expanded', 'true');
        positionCellPopup(menu, button);
        menu.firstElementChild.focus({ preventScroll: true });
    }
    menu.addEventListener('keydown', (event) => {
        const all = [...menu.children],
            step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
        if (step) {
            event.preventDefault();
            all[(all.indexOf(document.activeElement) + step + all.length) % all.length].focus();
        }
        if (['Escape', 'Tab'].includes(event.key)) {
            event.preventDefault();
            event.stopPropagation();
            closeMenu(true);
        }
    });

    // ============ NOTES ============
    const notePopup = byId('ht-notes');
    let noteFor = null,
        noteAnchor = null;
    function noteList(box, id) {
        const task = taskOf(id);
        if (!task) return;
        // Kept while the list is drawn again, so a half-written note is not lost.
        let form = box.querySelector('.ht-note-form');
        if (!form) {
            form = el('div', 'ht-note-form');
            const area = el('textarea', 'planner-field'),
                add = el('button', 'btn btn-primary btn-sm', 'Not ekle');
            area.rows = 2;
            area.maxLength = 1000;
            area.placeholder = 'Not yaz…';
            area.setAttribute('aria-label', 'Yeni not');
            add.type = 'button';
            const send = async () => {
                const text = area.value.trim();
                if (!text || add.disabled) return;
                add.disabled = true;
                try {
                    await save(() => api(`${base}/task/${box.dataset.task}/notes`, { text }));
                    area.value = '';
                    area.focus();
                } catch (err) {
                    fail(err);
                } finally {
                    add.disabled = false;
                }
            };
            add.addEventListener('click', send);
            area.addEventListener('keydown', (event) => {
                if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
                    event.preventDefault();
                    send();
                }
            });
            form.append(area, add);
        }
        const list = el('div', 'ht-note-list');
        for (const note of task.notes) {
            const item = el('div', 'ht-note-item'),
                top = el('div', 'ht-note-top');
            top.append(el('strong', '', note.author), el('small', '', note.when));
            if (note.can_delete) {
                const drop = el('button', 'action-btn action-delete');
                drop.type = 'button';
                drop.dataset.hold = 'Not silinir.';
                drop.dataset.holdMs = 650;
                drop.setAttribute('aria-label', 'Notu sil');
                drop.append(el('i', 'fas fa-trash-alt'));
                drop.addEventListener('click', () =>
                    save(() => remove(`/task/${task.id}/note/${note.id}`)).catch(fail),
                );
                top.append(drop);
            }
            item.append(top, el('p', '', note.text));
            list.append(item);
        }
        if (!task.notes.length) list.append(el('p', 'text-muted', 'Henüz not yok.'));
        box.dataset.task = id;
        const old = box.querySelector('.ht-note-list');
        if (old) old.replaceWith(list);
        else box.replaceChildren(list, form);
        list.scrollTop = list.scrollHeight;
    }
    function drawNotes() {
        if (noteFor) noteList(byId('ht-notes-body'), noteFor);
        if (editing && dialog.open) noteList(byId('ht-form-notes'), editing.id);
    }
    function closeNotes(focus = false) {
        if (!noteFor) return;
        notePopup.style.display = 'none';
        const id = noteFor;
        noteFor = null;
        if (focus) host.querySelector(`[data-notes="${id}"]`)?.focus({ preventScroll: true });
    }
    function openNotes(button) {
        noteFor = Number(button.dataset.notes);
        noteAnchor = button;
        byId('ht-notes-title').textContent = taskOf(noteFor).name;
        byId('ht-notes-body').replaceChildren();
        drawNotes();
        positionCellPopup(notePopup, button);
        notePopup.querySelector('textarea').focus({ preventScroll: true });
    }
    notePopup.addEventListener('click', (event) => {
        if (event.target.closest('[data-close]')) closeNotes(true);
    });
    notePopup.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') {
            event.stopPropagation();
            closeNotes(true);
        }
    });
    document.addEventListener('pointerdown', (event) => {
        if (menuFor && !menu.contains(event.target) && !menuFor.contains(event.target)) closeMenu();
        if (noteFor && !notePopup.contains(event.target) && !event.target.closest('[data-notes]')) closeNotes();
    });
    document.addEventListener(
        'scroll',
        (event) => {
            if (menuFor && event.target !== menu) closeMenu();
        },
        true,
    );

    // ============ PERSON PICKER ============
    const picker = byId('ht-picker'),
        search = byId('ht-picker-search'),
        period = byId('ht-picker-period'),
        people = byId('ht-picker-list');
    let choose = null,
        anchor = null,
        loads = null,
        loadToken = 0;
    function closePicker(focus = false) {
        if (picker.style.display !== 'block') return;
        picker.style.display = 'none';
        choose = null;
        if (focus) anchor?.focus({ preventScroll: true });
    }
    function listPeople() {
        const words = fold(search.value).split(/\s+/).filter(Boolean),
            { current, engagement, role, other } = choose,
            subs = data.engagements.find((e) => e.id === engagement)?.subs || [],
            near = (m) => m.subs.some((id) => subs.includes(id));
        const hub = (m) => (loads ? round(loads.load[m.id]?.[0] + loads.load[m.id]?.[1]) : 0),
            plan = (m) => (loads ? loads.load[m.id]?.[2] || 0 : 0);
        const found = data.members
            .filter(
                (m) =>
                    (m.id === current || (m.active && m.id !== other && m.roles.includes(role))) &&
                    words.every((word) => fold(m.name + ' ' + m.title).includes(word)),
            )
            .sort((a, b) => near(b) - near(a) || hub(a) - hub(b) || plan(a) - plan(b));
        const limit = (m) => loads.own[m.id] ?? loads.capacity,
            row = (m, inside) => {
                const b = el('button', 'ht-option');
                b.type = 'button';
                b.setAttribute('aria-pressed', String((m?.id ?? null) === current));
                b.append(...inside);
                b.addEventListener('click', () => {
                    const done = choose.done;
                    closePicker(true);
                    done(m?.id ?? null);
                });
                return b;
            };
        people.replaceChildren(
            ...(words.length ? [] : [row(null, [el('span', 'text-muted', 'Boş bırak')])]),
            ...found.slice(0, 60).map((m) =>
                row(m, [
                    el('strong', '', m.name),
                    el(
                        'small',
                        '',
                        [
                            m.title,
                            near(m) &&
                                data.subs
                                    .filter((s) => m.subs.includes(s.id) && subs.includes(s.id))
                                    .map((s) => s.name)
                                    .join(', '),
                        ]
                            .filter(Boolean)
                            .join(' · '),
                    ),
                    ...(loads
                        ? [
                              meter(hub(m), limit(m), 'Hub'),
                              el(
                                  'em',
                                  '',
                                  `Hub ${formatHours(hub(m))} · Plan ${formatHours(plan(m))} / ${formatHours(limit(m))} sa`,
                              ),
                          ]
                        : []),
                ]),
            ),
        );
        if (!found.length)
            people.append(
                el(
                    'p',
                    'text-muted',
                    words.length
                        ? 'Uygun üye yok.'
                        : `${ROLE[role]} rolünde seçilebilecek üye yok. Roller Kurulum’da, Üyeler bölümünde verilir.`,
                ),
            );
        else if (found.length > 60)
            people.append(el('small', 'text-muted', `${found.length - 60} kişi daha var, yazarak daralt.`));
    }
    async function readLoads() {
        const [from, to] = period.value.split('|'),
            mine = ++loadToken;
        try {
            const result = await api(base + '/load?' + new URLSearchParams({ from, to }));
            if (mine === loadToken && choose) {
                loads = result;
                listPeople();
                positionCellPopup(picker, anchor);
            }
        } catch (err) {
            fail(err);
        }
    }
    // Shows how busy each member is in the task's own dates, or in a week or day chosen here.
    function openPicker(button, { role, current, other, engagement, start, end, done }) {
        anchor = button;
        loads = null;
        choose = { current, engagement, role, other, done };
        (button.closest('dialog') || document.body).append(picker);
        byId('ht-picker-title').textContent = ROLE[role] + ' seç';
        search.value = '';
        period.replaceChildren();
        if (start && end && start <= end)
            period.add(new Option(`Görevin tarihleri (${short(start)} – ${short(end)})`, `${start}|${end}`));
        const near = lastWeek || (weeks.find((w) => w.now) || weeks[0]).start;
        for (const w of weeks) period.add(new Option(`${short(w.start)} ${w.year} haftası`, `${w.start}|${w.end}`));
        if (!(start && end && start <= end)) period.value = `${near}|${shift(near, 6)}`;
        listPeople();
        positionCellPopup(picker, button);
        search.focus({ preventScroll: true });
        readLoads();
    }
    period.addEventListener('change', readLoads);
    search.addEventListener('input', listPeople);
    search.addEventListener('keydown', (event) => {
        if (event.key === 'Enter') {
            event.preventDefault();
            [...people.querySelectorAll('.ht-option')].find((b) => b.querySelector('strong'))?.click();
        }
        if (event.key === 'ArrowDown') {
            event.preventDefault();
            people.querySelector('button')?.focus();
        }
    });
    picker.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') {
            event.preventDefault();
            event.stopPropagation();
            closePicker(true);
        }
        if (['ArrowDown', 'ArrowUp'].includes(event.key) && event.target.matches('.ht-option')) {
            event.preventDefault();
            (event.key === 'ArrowDown'
                ? event.target.nextElementSibling
                : event.target.previousElementSibling || search
            )?.focus();
        }
    });
    picker.querySelector('[data-close]').addEventListener('click', () => closePicker(true));
    document.addEventListener('pointerdown', (event) => {
        if (!picker.contains(event.target) && !anchor?.contains(event.target)) closePicker();
    });

    // ============ TASK FORM ============
    const dialog = byId('ht-dialog'),
        form = dialog.querySelector('form'),
        error = dialog.querySelector('.hub-error');
    let editing = null,
        draft = {};
    const field = (name) => form.elements[name];
    function paintPeople() {
        for (const role of ['preparer', 'reviewer']) {
            const who = person(draft[role]);
            form.querySelector(`[data-pick="${role}"]`).textContent = who ? who.name : 'Seçilmedi';
        }
    }
    function openTask(task, engagement = null, focus = 'name') {
        editing = task;
        const plan = task ? task.can.plan : true,
            choices = data.engagements.filter((e) => (task ? e.id === task.engagement : e.plan));
        draft = { preparer: task?.preparer ?? null, reviewer: task?.reviewer ?? null };
        form.reset();
        error.textContent = '';
        byId('ht-dialog-title').textContent = task ? 'Görev' : 'Yeni görev';
        field('engagement_id').replaceChildren(...choices.map((e) => new Option(e.name, e.id)));
        if (engagement) field('engagement_id').value = engagement;
        field('status_id').replaceChildren(
            new Option('Durum yok', ''),
            ...data.statuses.map((s) => new Option(s.name, s.id)),
        );
        field('status_id').value = task ? task.status || '' : data.statuses.find((s) => !s.outcome)?.id || '';
        for (const key of ['name', 'start', 'end', 'priority']) field(key).value = task?.[key] || '';
        form.querySelector('[data-new-note]').hidden = Boolean(task);
        byId('ht-form-notes').replaceChildren();
        if (task) noteList(byId('ht-form-notes'), task.id);
        changeLog.open = false;
        changeLog.hidden = !task;
        field('budget').value = task?.budget || '';
        form.querySelector('[data-role-row=reviewer]').hidden = !data.fields.includes('reviewer');
        form.querySelectorAll('[data-extra]').forEach((part) => {
            part.hidden =
                !data.fields.includes(part.dataset.extra) || (part.dataset.extra === 'tags' && !data.tags.length);
        });
        byId('ht-tags').replaceChildren(
            ...data.tags.map((t) => {
                const label = el('label', 'hub-chip'),
                    box = el('input');
                box.type = 'checkbox';
                box.name = 'tag';
                box.value = t.id;
                box.checked = task?.tags.includes(t.id) || false;
                label.style.setProperty('--chip', t.color);
                label.append(box, ' ' + t.name);
                return label;
            }),
        );
        field('spread').checked = false;
        form.querySelector('.ht-spread span:last-child').textContent =
            'Budget’ı preparer’a, tarihler arasındaki iş günlerine eşit dağıt' +
            (task ? ' (ona yazılmış saatlerin yerine geçer, reviewer’ınkiler düşülür)' : '');
        for (const control of form.elements)
            if (!control.hasAttribute('data-close') && !control.closest('#ht-form-notes')) control.disabled = !plan;
        field('engagement_id').disabled = Boolean(task) || !plan;
        field('status_id').disabled = task ? !task.can.status : false;
        form.querySelector('.ht-spread').hidden = !plan;
        byId('ht-delete').hidden = !task || !plan;
        form.querySelector('[type=submit]').hidden = !plan && !task?.can.status;
        form.querySelector('[type=submit]').disabled = false;
        paintPeople();
        dialog.showModal();
        (field(focus)?.disabled ? form.querySelector('[data-close]') : field(focus)).focus();
    }
    // Who changed this task; read only when the person opens it.
    const changeLog = byId('ht-form-log');
    changeLog.addEventListener('toggle', async () => {
        const list = changeLog.querySelector('ol'),
            id = editing?.id;
        if (!changeLog.open || !id) return;
        list.replaceChildren(el('li', 'text-muted', 'Yükleniyor…'));
        try {
            const { rows, more } = await api(`${base}/task/${id}/history`);
            if (editing?.id !== id) return;
            list.replaceChildren(
                ...(rows.length
                    ? rows.map((r) => {
                          const row = el('li');
                          row.append(
                              el('small', '', `${r.when} · ${r.user}`),
                              el('strong', '', r.action),
                              el('span', '', r.text),
                          );
                          return row;
                      })
                    : [el('li', 'text-muted', 'Henüz kayıt yok.')]),
                ...(more ? [el('li', 'text-muted', 'Daha eskileri grubun Geçmiş sayfasında.')] : []),
            );
        } catch (err) {
            list.replaceChildren(el('li', 'text-muted', err.message));
        }
    });
    form.addEventListener('click', (event) => {
        const button = event.target.closest('[data-pick]');
        if (!button) return;
        const role = button.dataset.pick;
        openPicker(button, {
            role,
            current: draft[role],
            other: draft[OTHER[role]],
            engagement: Number(field('engagement_id').value),
            start: field('start').value,
            end: field('end').value,
            done: (id) => {
                draft[role] = id;
                paintPeople();
            },
        });
    });
    dialog.addEventListener('close', () => {
        closePicker();
        document.body.append(picker);
    });
    dialog.addEventListener('click', (event) => {
        if (event.target.closest('[data-close]') && !picker.contains(event.target)) dialog.close();
    });
    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        const plan = editing ? editing.can.plan : true,
            value = {};
        error.textContent = '';
        if (plan) {
            const number = (name) => Number(field(name).value || 0),
                wants = field('spread').checked;
            Object.assign(value, {
                name: field('name').value,
                preparer_id: draft.preparer,
                budget: number('budget'),
                start: field('start').value,
                end: field('end').value,
            });
            if (data.fields.includes('reviewer')) value.reviewer_id = draft.reviewer;
            if (data.fields.includes('priority')) value.priority = field('priority').value;
            if (data.fields.includes('tags'))
                value.tags = [...form.querySelectorAll('[name=tag]:checked')].map((box) => Number(box.value));
            if (!editing)
                Object.assign(value, {
                    engagement_id: Number(field('engagement_id').value),
                    note: field('note').value,
                });
            // A new task without dates or budget is fine; there is just nothing to spread yet.
            if (wants && (editing || (value.start && value.end && value.budget))) value.spread = true;
        }
        const status = field('status_id').value ? Number(field('status_id').value) : null;
        if (!editing || status !== editing.status) value.status_id = status;
        const button = form.querySelector('[type=submit]');
        button.disabled = true;
        try {
            await save(() => api(editing ? `${base}/task/${editing.id}` : base + '/tasks', value));
            dialog.close();
            showToast(editing ? 'Görev kaydedildi.' : 'Görev eklendi.');
        } catch (err) {
            error.textContent = err.message;
        } finally {
            button.disabled = false;
        }
    });
    byId('ht-delete').addEventListener('click', async () => {
        try {
            await save(() => remove('/task/' + editing.id));
            dialog.close();
            showToast('Görev silindi.');
        } catch (err) {
            error.textContent = err.message;
        }
    });

    // ============ TOOLBAR ============
    host.addEventListener('click', (event) => {
        const node = event.target.closest(
            '[data-edit],[data-who],[data-fold],[data-expand],[data-breakdown],[data-status],[data-notes],[data-budget],[data-when],[data-week],[data-month],[data-year]',
        );
        if (!node) return;
        const flip = (list, key) => (list.includes(key) ? list.filter((x) => x !== key) : [...list, key]);
        if (node.dataset.budget) writeBudget(node);
        if (node.dataset.when) openWhen(node);
        if (node.dataset.week) {
            const week = node.dataset.week,
                opened = !openWeeks.delete(week);
            if (opened) openWeeks.add(week);
            redrawKeepingFocus();
            if (opened)
                host.querySelectorAll(`[data-open="${week}"]`).forEach((box) => box.classList.add('ht-opening'));
        }
        if (node.dataset.month) {
            view.months = flip(view.months, node.dataset.month);
            remember();
            redrawKeepingFocus();
        }
        if (node.dataset.year) {
            view.years = flip(view.years, node.dataset.year);
            remember();
            redrawKeepingFocus();
        }
        if (node.dataset.status) {
            if (menuFor === node) closeMenu(true);
            else {
                closeMenu();
                openMenu(node);
            }
        }
        if (node.dataset.notes) {
            if (noteFor === Number(node.dataset.notes)) closeNotes(true);
            else openNotes(node);
        }
        if (node.dataset.edit) openTask(taskOf(node.dataset.edit), null, node.dataset.focus);
        if (node.dataset.who) {
            const task = taskOf(node.dataset.task),
                role = node.dataset.who;
            openPicker(node, {
                role,
                current: task[role],
                other: task[OTHER[role]],
                engagement: task.engagement,
                start: task.start,
                end: task.end,
                done: (id) => {
                    if (id !== task[role])
                        save(() => api(`${base}/task/${task.id}`, { [role + '_id']: id })).catch(fail);
                },
            });
        }
        if (node.dataset.fold) {
            const id = Number(node.dataset.fold);
            view.folded = view.folded.includes(id) ? view.folded.filter((x) => x !== id) : [...view.folded, id];
            remember();
            redrawKeepingFocus();
        }
        if (node.dataset.expand || node.dataset.breakdown) {
            const id = Number(node.dataset.expand || node.dataset.breakdown);
            if (!expanded.delete(id)) expanded.add(id);
            redrawKeepingFocus();
        }
    });
    byId('ht-new').addEventListener('click', () => openTask(null));
    byId('ht-scale')?.addEventListener('change', (event) => {
        view.scale = event.target.value;
        remember();
        toNow = true;
        redrawKeepingFocus();
    });
    document.querySelectorAll('[data-free-all]').forEach((b) =>
        b.addEventListener('click', () => {
            view.years = [];
            view.months = b.dataset.freeAll === 'open' ? [...new Set(weeks.map((w) => w.month))] : [];
            remember();
            redrawKeepingFocus();
        }),
    );
    document.querySelectorAll('#ht-measure button').forEach((b) =>
        b.addEventListener('click', () => {
            view.measure = b.dataset.measure;
            view.chosen = true;
            remember();
            draw();
        }),
    );
    byId('ht-due')?.addEventListener('click', (event) => {
        const b = event.target.closest('[data-due]');
        if (b) {
            view.due = b.dataset.due;
            remember();
            draw();
            byId('ht-due').querySelector('[aria-pressed=true]').focus();
        }
    });
    byId('ht-open').addEventListener('change', (event) => {
        view.open = event.target.checked;
        remember();
        draw();
    });
    let width = 0;
    new ResizeObserver(() => {
        if (data && Math.abs(host.clientWidth - width) > 1) {
            width = host.clientWidth;
            if (!pen) redrawKeepingFocus();
        }
    }).observe(host);
    setupFilters();
    refresh(true).finally(revealPage);
});
