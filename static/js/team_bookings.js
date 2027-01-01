document.addEventListener('DOMContentLoaded', () => {
    const grid = byId('av-table');
    if (!grid) return;
    const mode = byId('team-view-mode'),
        detail = byId('team-detail-scroll'),
        jobly = byId('team-jobly-scroll');
    const people = [...grid.querySelectorAll('[data-team-person-id]')];
    document.addEventListener('team-order', () => {
        people.splice(0, people.length, ...grid.querySelectorAll('[data-team-person-id]'));
        if (mode.value === 'detail') drawDetail();
    });
    const weeks = [...grid.querySelectorAll('.week-header-row th[data-week]')].map((th) => th.dataset.week);
    const free = document.querySelector('[data-grid-scale]').value === 'free',
        scale = free ? 'week' : document.querySelector('[data-grid-scale]').value;
    const add = (parent, tag, cls, text) => {
        const el = document.createElement(tag);
        if (cls) el.className = cls;
        if (text !== undefined) el.textContent = text;
        parent.append(el);
        return el;
    };
    const collapsed = new Set(),
        openDays = new Set(),
        drawn = new Set(),
        personRow = new Map(people.map((p) => [p.dataset.teamPersonId, p])),
        loaded = new Map();
    // Each person's weeks are read when first needed; read() forgets them so the next use is current.
    const records = {
        get(pid) {
            if (!loaded.has(pid) && personRow.has(pid))
                loaded.set(
                    pid,
                    [...personRow.get(pid).querySelectorAll('.gantt-cell')].map((cell) =>
                        availabilityDetails.jobs(cell.dataset.avKey),
                    ),
                );
            return loaded.get(pid);
        },
    };
    function read() {
        loaded.clear();
    }
    function openWeek(anchor, pid, eid, i) {
        if (!IS_ADMIN || saving || dailySaving || dailyDirty.size) return;
        const job = records.get(pid)?.[i]?.find((j) => j.id === eid);
        Object.assign(anchor.dataset, {
            personId: pid,
            engagementId: eid,
            week: weeks[i],
            hours: job?.hours || 0,
            bookingType: job?.type || 'final',
            bookingNote: job?.note || '',
        });
        openCellEdit(anchor);
    }
    const format = (sum) => formatHours(Math.round(sum * 100) / 100);
    function drawDetail() {
        if (mode.value !== 'detail') return;
        read();
        const left = detail.scrollLeft,
            top = detail.scrollTop;
        const compact = scale === 'month' || scale === 'year';
        const table = add(
            document.createDocumentFragment(),
            'table',
            'gantt-table availability-gantt hourly-detail-view' + (compact ? '' : ' plan-chunks'),
        );
        const groups = [];
        weeks.forEach((w, i) => {
            const key = scale === 'year' ? w.slice(0, 4) : scale === 'month' ? w.slice(0, 7) : w;
            if (groups.at(-1)?.key !== key) groups.push({ key, indices: [i] });
            else groups.at(-1).indices.push(i);
        });
        const thead = add(table, 'thead'),
            topRow = add(thead, 'tr', 'month-row');
        const leftHead = add(topRow, 'th', 'sticky-col col-person-single', 'Kişi');
        const titleHead = add(topRow, 'th', 'sticky-col col-title-single', 'Title');
        leftHead.rowSpan = titleHead.rowSpan = compact ? 1 : 3;
        const monthLabel = new Intl.DateTimeFormat('tr-TR', { month: 'long', year: 'numeric', timeZone: 'UTC' });
        const capacityRow = compact ? null : add(thead, 'tr', 'totals-row'),
            head = compact ? topRow : add(thead, 'tr', 'week-header-row');
        for (let i = 0; !compact && i < weeks.length;) {
            const key = weeks[i].slice(0, 7);
            let end = i + 1;
            while (end < weeks.length && weeks[end].startsWith(key)) end++;
            add(topRow, 'th', 'month-cell', monthLabel.format(new Date(key + '-01T00:00:00Z'))).colSpan = end - i;
            i = end;
        }
        const daysOpen = (i) => !compact && (scale === 'day' || openDays.has(weeks[i]));
        const heads = [...grid.querySelectorAll('.week-header-row [data-week]')],
            dayNotes = heads.map((th) => JSON.parse(th.dataset.off || '[]'));
        const caps = [...grid.querySelectorAll('.week-total-cell')].map(
            (h) => Number(h.textContent.trim().split(' ')[0]) || 0,
        );
        const current = byId('team-filters').dataset.currentWeek;
        groups.forEach(({ key, indices }) => {
            const i = indices[0],
                h = add(
                    head,
                    'th',
                    compact ? 'month-cell' : 'week-cell',
                    scale === 'month'
                        ? monthLabel.format(new Date(key + '-01T00:00:00Z'))
                        : scale === 'year'
                          ? key
                          : gridDay(key),
                );
            if (capacityRow)
                add(
                    capacityRow,
                    'th',
                    'week-total-cell' + (daysOpen(i) ? ' week-expanded-total' : ''),
                    format(caps[i]) + ' sa',
                );
            let face = h;
            if (!compact && scale !== 'day') {
                h.textContent = '';
                face = add(h, 'button', 'grid-week-face', gridDay(key));
                face.type = 'button';
                face.title = 'Günleri aç veya kapat';
                face.setAttribute('aria-expanded', String(daysOpen(i)));
                face.addEventListener('click', () => {
                    if (!openDays.delete(key)) openDays.add(key);
                    drawDetail();
                    [...detail.querySelectorAll('[data-detail-week] .grid-week-face')]
                        .find((b) => b.closest('th').dataset.detailWeek === key)
                        ?.focus({ preventScroll: true });
                });
            }
            if (daysOpen(i)) {
                h.classList.add('week-expanded-parent');
                face.textContent = '';
                const strip = add(face, 'span', 'day-header-row');
                const dates = JSON.parse(heads[i].dataset.days);
                ['Pzt', 'Sal', 'Çar', 'Per', 'Cum'].forEach((d, j) => {
                    const item = add(strip, 'span', 'day-header-item');
                    add(item, 'span', 'day-name', d);
                    add(item, 'span', 'day-date', dates[j]);
                    item.classList.toggle('day-holiday', Boolean(dayNotes[i][j]));
                    if (dayNotes[i][j]) item.title = dayNotes[i][j];
                });
            }
            if (indices.some((i) => weeks[i] === current)) {
                h.classList.add('planner-current-week');
                h.setAttribute('aria-current', 'date');
            }
            const off = heads[i];
            if (!compact && off.title && off.querySelector('.has-holiday')) {
                h.classList.toggle('has-holiday', !daysOpen(i));
                h.title = off.title;
            }
            if (free) h.dataset.week = weeks[i];
            h.dataset.detailWeek = weeks[i];
            h.dataset.detailLast = weeks[indices.at(-1)];
        });
        drawn.clear();
        // Only the people the filters show; the others are drawn when a filter lets them in.
        for (const p of people) {
            if (p.hidden) continue;
            drawn.add(p.dataset.teamPersonId);
            const pid = p.dataset.teamPersonId,
                slots = records.get(pid),
                source = [...p.querySelectorAll('.gantt-cell')],
                own = source.map((cell) => Number(cell.dataset.scaleCap));
            const body = add(table, 'tbody', 'team-detail-group');
            body.dataset.detailPid = pid;
            body.dataset.planChunk = '';
            const summary = add(body, 'tr', 'gantt-row team-person-start');
            const cell = add(summary, 'td', 'sticky-col col-person-single');
            add(summary, 'td', 'sticky-col col-title-single', p.dataset.teamTitle);
            const link = p.querySelector('.person-link');
            const toggle = add(cell, 'button', 'av-detail hourly-detail-toggle', collapsed.has(pid) ? '▸' : '▾');
            toggle.setAttribute('aria-label', p.dataset.teamName + ' engagement satırları');
            if (link) cell.append(link.cloneNode(true));
            toggle.type = 'button';
            toggle.setAttribute('aria-expanded', String(!collapsed.has(pid)));
            toggle.addEventListener('click', () => {
                if (collapsed.has(pid)) collapsed.delete(pid);
                else collapsed.add(pid);
                toggle.textContent = collapsed.has(pid) ? '▸' : '▾';
                toggle.setAttribute('aria-expanded', String(!collapsed.has(pid)));
                for (const row of body.querySelectorAll('.team-detail-job')) row.hidden = collapsed.has(pid);
            });
            const identities = new Map(slots.flat().map((j) => [j.id, j.name]));
            function drawCells(row, eid) {
                for (const { indices, key } of groups) {
                    const jobs = indices.flatMap((i) => slots[i]).filter((j) => eid === null || j.id === eid),
                        h = jobs.reduce((s, j) => s + j.hours, 0);
                    const td = add(row, 'td', 'gantt-cell team-detail-cell');
                    const i = indices[0];
                    if (free) {
                        td.dataset.week = weeks[i];
                        td.dataset.scaleHours = h;
                        if (eid === null) td.dataset.scaleCap = own[i];
                    }
                    if (eid !== null && !compact)
                        Object.assign(td.dataset, { personId: pid, engagementId: eid, week: weeks[i], hours: h });
                    if (!compact && eid === null)
                        td.classList.add(...[...source[i].classList].filter((name) => name.startsWith('away-')));
                    const kinds = new Set(jobs.map((job) => job.type));
                    if (h && kinds.size === 1) {
                        td.classList.add('booked', 'booking-type-' + [...kinds][0]);
                    }
                    if (eid === null && !daysOpen(i) && !compact && h) {
                        const cell = p.querySelector(`.gantt-cell[data-week="${weeks[i]}"]`);
                        const missing = Number(cell?.dataset.avUnallocated || 0);
                        markBookingMissing(td, missing);
                    }
                    if (daysOpen(i)) {
                        td.classList.add('expanded-week-cell');
                        const strip = add(td, 'div', 'day-cells-container');
                        const colors = eid === null ? JSON.parse(source[i].dataset.avColors) : null,
                            away = JSON.parse(source[i].dataset.away || '[]'),
                            edit = eid !== null && IS_ADMIN;
                        for (let day = 0; day < 5; day++) {
                            const hours = jobs.reduce((s, j) => s + (j.daily[day] || 0), 0),
                                off = [dayNotes[i][day], away[day]].filter(Boolean).join(' · '),
                                name = ['Pzt', 'Sal', 'Çar', 'Per', 'Cum'][day];
                            const tile = add(
                                strip,
                                edit ? 'button' : 'span',
                                'day-cell' +
                                    (edit ? '' : ' grid-day-read') +
                                    (hours ? ' day-has-hours' + (colors ? ' day-' + colors[day] : '') : '') +
                                    (off ? ' day-away' : ''),
                                hours ? format(hours) : '',
                            );
                            tile.title = [off, hours ? name + ' · ' + format(hours) + ' sa' : '']
                                .filter(Boolean)
                                .join(' · ');
                            if (!edit) continue;
                            // A booked week opens its days; an empty one opens the hours of the week.
                            tile.type = 'button';
                            tile.dataset.label = name + ' ' + weeks[i];
                            tile.setAttribute(
                                'aria-label',
                                (identities.get(eid) || 'Booking') +
                                    ' · ' +
                                    name +
                                    ' · ' +
                                    key +
                                    ' · ' +
                                    format(hours) +
                                    ' saat',
                            );
                            if (h) tile.dataset.detail = pid + '-' + i;
                            else tile.addEventListener('click', () => openWeek(tile, pid, eid, i));
                        }
                        const missing = h - jobs.reduce((s, j) => s + j.daily.reduce((u, d) => u + d, 0), 0);
                        markBookingMissing(td, missing);
                    } else if (eid === null) {
                        td.textContent = h ? format(h) : '';
                        const capacity = indices.reduce((s, j) => s + own[j], 0);
                        if (h)
                            td.classList.add(
                                'booked',
                                h > capacity ? 'cell-red' : h >= capacity * 0.85 ? 'cell-yellow' : 'cell-green',
                            );
                    } else if (IS_ADMIN && scale === 'week') {
                        markBookingMissing(td, h - jobs.reduce((s, j) => s + j.daily.reduce((u, d) => u + d, 0), 0));
                        const button = add(td, 'button', 'team-detail-edit', h ? format(h) : '');
                        button.type = 'button';
                        button.setAttribute(
                            'aria-label',
                            (identities.get(eid) || 'Booking') + ' · ' + key + ' · ' + format(h) + ' saat',
                        );
                        button.addEventListener('click', () => openWeek(button, pid, eid, i));
                    } else td.textContent = h ? format(h) : '';
                }
            }
            drawCells(summary, null);
            for (const [id, name] of [...identities].sort((a, b) => a[1].localeCompare(b[1], 'tr'))) {
                const line = add(body, 'tr', 'team-detail-job');
                line.hidden = collapsed.has(pid);
                const label = add(line, 'td', 'sticky-col col-person-single hourly-detail-engagement', name);
                label.title = name;
                add(line, 'td', 'sticky-col col-title-single');
                drawCells(line, id);
            }
            if (IS_ADMIN && !compact) {
                const line = add(body, 'tr', 'team-detail-job team-detail-add');
                line.hidden = collapsed.has(pid);
                add(line, 'td', 'sticky-col col-person-single hourly-detail-engagement', 'Booking oluştur');
                add(line, 'td', 'sticky-col col-title-single');
                weeks.forEach((w, i) => {
                    const slot = add(
                        line,
                        'td',
                        'gantt-cell team-detail-cell' + (daysOpen(i) ? ' expanded-week-cell' : ''),
                    );
                    if (free) slot.dataset.week = w;
                    const b = add(slot, 'button', 'team-detail-edit', '+');
                    b.type = 'button';
                    b.setAttribute('aria-label', w + ' haftasına booking ekle');
                    b.addEventListener('click', () => openMenu(b, pid, i, null));
                });
            }
        }
        for (const chunk of table.tBodies)
            chunk.style.setProperty('--plan-rows', [...chunk.rows].filter((row) => !row.hidden).length);
        table.classList.toggle('plan-days-open', !compact && Boolean(table.querySelector('.expanded-week-cell')));
        detail.replaceChildren(table);
        if (!compact) alignPlanChunks(table);
        window.addColumnTools?.(table);
        if (free) window.freeColumns?.(table);
        window.refreshHourlyDetailVisibility();
        detail.scrollLeft = left;
        detail.scrollTop = top;
        window.restoreGridCopyHighlight?.();
    }
    window.refreshHourlyDetailVisibility = () => {
        if (mode.value === 'detail' && people.some((p) => !p.hidden && !drawn.has(p.dataset.teamPersonId))) {
            drawDetail();
            return;
        }
        for (const body of detail.querySelectorAll('[data-detail-pid]'))
            body.hidden = personRow.get(body.dataset.detailPid)?.hidden || false;
    };
    window.refreshHourlyDetail = drawDetail;
    window.jumpHourlyDetail = (week) => {
        const head = [...detail.querySelectorAll('[data-detail-week]')].find(
            (h) => h.dataset.detailWeek <= week && h.dataset.detailLast >= week,
        );
        if (head)
            detail.scrollLeft +=
                head.getBoundingClientRect().left -
                detail.getBoundingClientRect().left -
                [...detail.querySelectorAll('thead .sticky-col')].reduce((sum, cell) => sum + cell.offsetWidth, 0);
    };
    const popup = byId('team-booking-menu');
    if (!popup) return;
    const job = byId('tb-job'),
        split = byId('tb-split'),
        join = byId('tb-merge'),
        next = byId('tb-next');
    const status = byId('tb-status'),
        preview = byId('tb-preview'),
        jobField = byId('tb-job-field'),
        jobName = byId('tb-job-name');
    let ctx = null,
        busy = false,
        seq = 0,
        options = null,
        drag = null,
        marked = [],
        confirm = null;
    const blocked = () => saving || dailySaving || dailyDirty.size || assignSaving;
    function close(focus = false) {
        if (busy) return;
        const a = ctx?.anchor;
        ctx = null;
        confirm = null;
        seq++;
        popup.style.display = 'none';
        if (focus) a?.focus({ preventScroll: true });
    }
    function range(pid, i, eid) {
        const at = (j) => records.get(pid)?.[j]?.find((b) => b.id === eid),
            item = at(i);
        if (!item) return null;
        let lo = i,
            hi = i;
        while (at(lo - 1)?.type === item.type && !at(lo).split) lo--;
        while (at(hi + 1)?.type === item.type && !at(hi + 1).split) hi++;
        return [lo, hi];
    }
    const base = (pid, eid, [lo, hi]) => ({
        person_id: Number(pid),
        engagement_id: Number(eid),
        first: weeks[lo],
        last: weeks[hi],
    });
    // Splitting an explicitly clicked band does not select it in the editor dropdown.
    function splitTarget() {
        if (ctx?.edge == null || !ctx.ready) return null;
        const eid = job.value || ctx.clickedJob;
        if (!eid) return null;
        const span = range(ctx.pid, ctx.i, eid);
        if (!span || span[0] === span[1]) return null;
        return { eid, span, cut: Math.min(span[1], Math.max(span[0] + 1, ctx.edge)) };
    }
    function boundaryTarget(pid, i, edge, eid, merge) {
        if (!eid) return null;
        const span = range(pid, i, eid);
        if (!span) return null;
        if (!merge)
            return span[0] === span[1] ? null : { eid, span, cut: Math.min(span[1], Math.max(span[0] + 1, edge)) };
        const slots = records.get(pid),
            kind = slots?.[i]?.find((item) => item.id === eid)?.type;
        const at = (j) => slots?.[j]?.find((item) => item.id === eid && item.type === kind);
        if (!at(i)) return null;
        let lo = i,
            hi = i;
        while (at(lo - 1)) lo--;
        while (at(hi + 1)) hi++;
        for (let cut = lo + 1; cut <= hi; cut++) if (at(cut).split) return { eid, span: [i, i], lo, hi };
        return null;
    }
    const tools = byId('tb-tools'),
        scopes = [...tools.querySelectorAll('[name=tb-scope]')];
    // The block (or only the clicked week) that delete and spread work on.
    function toolTarget() {
        if (ctx?.edge == null || !ctx.ready) return null;
        const eid = job.value || ctx.clickedJob,
            span = eid && range(ctx.pid, ctx.i, eid);
        if (!span) return null;
        const [lo, hi] = scopes[1].checked ? [ctx.i, ctx.i] : span;
        return {
            eid,
            span,
            rows: weeks.slice(lo, hi + 1).map((week, k) => {
                const b = records.get(ctx.pid)[lo + k].find((item) => item.id === eid);
                return {
                    person_id: Number(ctx.pid),
                    engagement_id: Number(eid),
                    week_start: week,
                    expected: { hours: b.hours, booking_type: b.type, note: b.note || null },
                };
            }),
        };
    }
    function updateTools() {
        const target = toolTarget();
        tools.hidden = !target;
        if (!target) return;
        const length = target.span[1] - target.span[0] + 1;
        byId('tb-tools-job').textContent = records.get(ctx.pid)[ctx.i].find((item) => item.id === target.eid).name;
        tools.querySelector('.tb-scope').hidden = length === 1;
        byId('tb-scope-block').textContent = `Tüm blok · ${length} hafta`;
        byId('tb-delete-label').textContent = target.rows.length > 1 ? `${target.rows.length} haftayı sil` : 'Sil';
    }
    tools.addEventListener('change', updateTools);
    tools.addEventListener('click', async (ev) => {
        const button = ev.target.closest('[data-tb-action]'),
            target = button && toolTarget();
        if (!target || busy || blocked()) return;
        if (target.rows.length > 100) {
            showToast('Bir işlemde en fazla 100 hafta seçilebilir.');
            return;
        }
        busy = true;
        for (const b of tools.querySelectorAll('button')) b.disabled = true;
        try {
            await runBookingAction(button.dataset.tbAction, target.rows);
            busy = false;
            close();
        } catch (err) {
            busy = false;
            close();
            showToast(err.message, 5000);
        } finally {
            busy = false;
            for (const b of tools.querySelectorAll('button')) b.disabled = false;
        }
    });
    function updateChoice() {
        updateTools();
        const target = splitTarget(),
            hint = byId('tb-split-hint');
        const showSplit = ctx?.edge != null;
        split.hidden = !showSplit;
        split.disabled = !target;
        const merge =
            showSplit && ctx.ready && boundaryTarget(ctx.pid, ctx.i, ctx.edge, job.value || ctx.clickedJob, true);
        join.hidden = !showSplit;
        join.disabled = !merge;
        join.title = merge
            ? 'Tüm bitişik blokları birleştir: ' + weeks[merge.lo] + ' – ' + weeks[merge.hi]
            : 'Birleştirilebilir bitişik blok yok';
        hint.hidden = !showSplit || Boolean(target);
        hint.textContent = hint.hidden
            ? ''
            : !ctx.ready
              ? 'Engagement’lar yükleniyor…'
              : !job.value && !ctx.clickedJob
                ? 'Bölmek istediğin engagement’ı seç.'
                : 'Bölmek için en az iki haftalık bir blok seç.';
        next.disabled = !job.value;
        jobName.hidden = !job.value;
        jobName.textContent = job.value ? job.selectedOptions[0].textContent : '';
        job.title = jobName.textContent;
        if (ctx?.anchor) positionCellPopup(popup, ctx.anchor);
    }
    async function openMenu(anchor, pid, i, eid, edge = null) {
        if (busy || blocked()) {
            showToast('Önce açık booking değişikliklerini bitir.');
            return;
        }
        closeCellPopup();
        read();
        scopes[0].checked = true;
        const id = ++seq;
        confirm = null;
        ctx = { anchor, pid, i, edge, clickedJob: eid, ready: false };
        jobField.hidden = false;
        job.disabled = true;
        const placeholder = new Option('Engagement seç…', '', true, true);
        placeholder.disabled = true;
        job.replaceChildren(placeholder);
        jobName.hidden = true;
        jobName.textContent = '';
        job.title = '';
        next.textContent = 'Saat girişini aç';
        next.disabled = true;
        preview.replaceChildren();
        status.textContent = 'Yükleniyor…';
        updateChoice();
        try {
            options ||= await api('/api/team-booking/options');
            if (id !== seq) return;
            const ordered = [...options.engagements];
            const underPointer = ordered.findIndex((item) => String(item.id) === eid);
            if (underPointer > 0) ordered.unshift(...ordered.splice(underPointer, 1));
            for (const item of ordered) job.add(new Option(item.name + ' · ' + item.unit, item.id));
            // No implicit selection, even when opening on an existing booking.
            job.value = '';
            job.disabled = !options.engagements.length;
            ctx.ready = true;
            status.textContent = options.engagements.length ? weeks[i] : 'Seçilebilecek engagement yok.';
            updateChoice();
            job.focus({ preventScroll: true });
        } catch (err) {
            if (id === seq) status.textContent = err.message;
        }
    }
    async function apply(payload, anchor, token) {
        if (busy || blocked()) return;
        busy = true;
        next.disabled = split.disabled = join.disabled = job.disabled = true;
        payload = { ...payload, ...bookingViewScope() };
        try {
            if (!token) {
                const result = await api('/api/team-booking/block', payload);
                if (!result.rows.length) {
                    busy = false;
                    close();
                    return;
                }
                token = result.preview_token;
                const excess = result.rows.filter((row) => row.over);
                if (excess.length) {
                    confirm = { payload, anchor, token };
                    ctx = { anchor };
                    jobField.hidden = true;
                    split.hidden = join.hidden = tools.hidden = true;
                    byId('tb-split-hint').hidden = true;
                    preview.replaceChildren();
                    status.textContent = 'Kapasite aşımı var. Yine de kaydedilsin mi?';
                    for (const row of excess)
                        add(
                            preview,
                            'p',
                            'load-red',
                            `${row.week} · ${row.person}: ${formatHours(row.projected)} / ${formatHours(row.capacity)} sa`,
                        );
                    next.textContent = 'Onayla ve kaydet';
                    positionCellPopup(popup, anchor);
                    next.disabled = false;
                    next.focus({ preventScroll: true });
                    return;
                }
            }
            const result = await api('/api/team-booking/block', { ...payload, preview_token: token });
            const active = ctx;
            ctx = null;
            confirm = null;
            seq++;
            popup.style.display = 'none';
            showBookingUndo(result.undo_token);
            try {
                await syncAfterSave([payload.person_id, payload.target_person_id].filter(Boolean));
            } catch (_) {
                showToast('Kaydedildi. Güncel tablo için sayfayı yenile.');
            }
        } catch (err) {
            busy = false;
            close();
            showToast(err.message, 5000);
        } finally {
            busy = false;
            job.disabled = false;
            if (ctx && !confirm) updateChoice();
            else if (confirm) next.disabled = false;
        }
    }
    next.addEventListener('click', () => {
        if (!ctx || busy) return;
        if (confirm) {
            const { payload, anchor, token } = confirm;
            apply(payload, anchor, token);
            return;
        }
        if (!job.value || blocked()) return;
        const { anchor, pid, i } = ctx,
            eid = job.value;
        close();
        openWeek(anchor, pid, eid, i);
    });
    job.addEventListener('change', updateChoice);
    split.addEventListener('click', () => {
        const target = splitTarget();
        if (!target || busy) return;
        const { anchor, pid } = ctx;
        apply({ ...base(pid, target.eid, target.span), action: 'split', target_first: weeks[target.cut] }, anchor);
    });
    function executeBoundary(anchor, pid, target, merge) {
        apply(
            {
                ...base(pid, target.eid, target.span),
                ...(merge ? { action: 'merge' } : { action: 'split', target_first: weeks[target.cut] }),
            },
            anchor,
        );
    }
    join.addEventListener('click', () => {
        if (!ctx || busy || join.disabled) return;
        const target = boundaryTarget(ctx.pid, ctx.i, ctx.edge, job.value || ctx.clickedJob, true);
        if (target) executeBoundary(ctx.anchor, ctx.pid, target, true);
    });
    byId('team-booking-close').addEventListener('click', () => close(true));
    document.addEventListener('pointerdown', (ev) => {
        if (ctx && !popup.contains(ev.target)) close();
    });
    function mark(cells = []) {
        for (const c of marked) c.classList.remove('jobly-drag-target');
        marked = cells;
        for (const c of marked) c.classList.add('jobly-drag-target');
    }
    function clearDrag() {
        mark();
        drag = null;
        jobly.classList.remove('jobly-dragging');
    }
    document.addEventListener('keydown', (ev) => {
        if (ev.key === 'Escape') {
            close(true);
            clearDrag();
        }
    });
    window.addEventListener('blur', clearDrag);
    function menuAt(ev, keyboard = false) {
        const td = ev.target.closest('[data-tb-week]');
        if (!td) return;
        ev.preventDefault();
        const i = weeks.indexOf(td.dataset.tbWeek),
            box = td.getBoundingClientRect();
        openMenu(
            td,
            td.closest('tr').dataset.tbPerson,
            i,
            ev.target.closest('[data-tb-job]')?.dataset.tbJob,
            i + (keyboard || ev.clientX >= box.left + box.width / 2 ? 1 : 0),
        );
    }
    function shortcut(ev, merge) {
        const cell = ev.target.closest('[data-tb-week]');
        if (!cell) return;
        ev.preventDefault();
        read();
        const pid = cell.closest('tr').dataset.tbPerson,
            i = weeks.indexOf(cell.dataset.tbWeek),
            box = cell.getBoundingClientRect();
        const eid =
            ev.target.closest('[data-tb-job]')?.dataset.tbJob ||
            (records.get(pid)?.[i]?.length === 1 ? records.get(pid)[i][0].id : null);
        const target = boundaryTarget(pid, i, i + (ev.clientX >= box.left + box.width / 2 ? 1 : 0), eid, merge);
        if (!target) {
            showToast(
                merge ? 'Birleştirilebilir bitişik blok yok.' : 'Bölmek için birden fazla haftalık iş bloğunu seç.',
            );
            return;
        }
        executeBoundary(cell, pid, target, merge);
    }
    jobly.addEventListener('contextmenu', (ev) => {
        if (ev.ctrlKey || ev.metaKey) shortcut(ev, true);
        else menuAt(ev);
    });
    jobly.addEventListener('click', (ev) => {
        if ((ev.ctrlKey || ev.metaKey) && ev.button === 0) shortcut(ev, false);
    });
    jobly.addEventListener('keydown', (ev) => {
        if (ev.key === 'ContextMenu' || (ev.shiftKey && ev.key === 'F10')) menuAt(ev, true);
    });
    jobly.addEventListener('pointerdown', (ev) => {
        const slot = ev.target.closest('[data-tb-job]'),
            td = slot?.closest('[data-tb-week]');
        if (!td || ev.button !== 0 || ev.ctrlKey || ev.metaKey || busy || blocked()) return;
        read();
        const pid = td.closest('tr').dataset.tbPerson,
            i = weeks.indexOf(td.dataset.tbWeek),
            eid = slot.dataset.tbJob,
            r = range(pid, i, eid);
        if (!r) return;
        drag = {
            pid,
            i,
            eid,
            r,
            td,
            pointer: ev.pointerId,
            x: ev.clientX,
            y: ev.clientY,
            edge: ev.target.closest('[data-tb-drag]')?.dataset.tbDrag,
            active: false,
        };
    });
    function track(ev) {
        if (!drag || drag.pointer !== ev.pointerId) return;
        if (!drag.active && Math.hypot(ev.clientX - drag.x, ev.clientY - drag.y) < 5) return;
        drag.active = true;
        jobly.classList.add('jobly-dragging');
        const td = document.elementFromPoint(ev.clientX, ev.clientY)?.closest('[data-tb-week]');
        const row = td?.closest('tr'),
            pid = row?.dataset.tbPerson;
        drag.payload = null;
        if (!td || !jobly.contains(td) || !pid || (drag.edge && pid !== drag.pid)) {
            mark();
            return;
        }
        const i = weeks.indexOf(td.dataset.tbWeek),
            [lo, hi] = drag.r,
            delta = i - drag.i;
        const left = drag.edge === 'start' ? Math.min(i, hi) : drag.edge === 'end' ? lo : lo + delta;
        const right = drag.edge === 'end' ? Math.max(i, lo) : drag.edge === 'start' ? hi : hi + delta;
        if (left < 0 || right >= weeks.length || (left === lo && right === hi && pid === drag.pid)) {
            mark();
            return;
        }
        drag.payload = {
            ...base(drag.pid, drag.eid, drag.r),
            action: drag.edge ? 'resize' : pid === drag.pid ? 'move' : 'transfer',
            target_first: weeks[left],
            target_last: weeks[right],
            target_person_id: Number(pid),
        };
        drag.target = td;
        mark([...row.querySelectorAll('[data-tb-week]')].slice(left, right + 1));
    }
    document.addEventListener('pointermove', (ev) => {
        if (ev.buttons & 1) track(ev);
    });
    document.addEventListener('pointerup', (ev) => {
        if (!drag || drag.pointer !== ev.pointerId) return;
        track(ev);
        const d = drag;
        clearDrag();
        if (d.payload) apply(d.payload, d.target);
    });
    document.addEventListener('pointercancel', clearDrag);
});
