document.addEventListener('DOMContentLoaded', () => {
    const popup = byId('replace-person-popup');
    if (!popup) return;
    const search = byId('replace-search'),
        options = byId('replace-options'),
        all = byId('replace-all');
    const status = byId('replace-status'),
        confirm = byId('replace-confirm');
    const comparison = byId('replace-comparison'),
        weeksHost = byId('replace-weeks'),
        weekDetail = byId('replace-week-detail');
    const toggle = byId('plan-show-replace'),
        key = 'planner.showReplaceButtons';
    try {
        toggle.checked = localStorage.getItem(key) === 'true';
    } catch (_) {}
    function syncTriggers() {
        for (const trigger of document.querySelectorAll('[data-replace-trigger]')) trigger.hidden = !toggle.checked;
    }
    window.syncReplaceTriggers = syncTriggers;
    syncTriggers();
    toggle.addEventListener('change', () => {
        syncTriggers();
        try {
            localStorage.setItem(key, String(toggle.checked));
        } catch (_) {}
    });
    function hideComparison() {
        comparison.hidden = true;
        weeksHost.replaceChildren();
        weekDetail.textContent = '';
    }
    function showComparison(weeks, person) {
        if (!weeks.length) {
            status.textContent = 'Devredilecek saat yok; yalnızca kişi ataması değişecek.';
            return;
        }
        const add = (parent, tag, text = '') => {
            const el = document.createElement(tag);
            el.textContent = text;
            parent.append(el);
            return el;
        };
        const jobs = (items) => items.map((item) => `${item.name}: ${formatHours(item.hours)} sa`).join(' · ') || 'yok';
        const table = add(weeksHost, 'table');
        const header = add(add(table, 'thead'), 'tr');
        add(header, 'th', 'Kişi').scope = 'col';
        for (const week of weeks) add(header, 'th', week.label).scope = 'col';
        const body = add(table, 'tbody'),
            current = add(body, 'tr'),
            target = add(body, 'tr');
        add(current, 'th', source.sourceName).scope = 'row';
        add(target, 'th', person.name).scope = 'row';
        function cell(row, text, detail, over = false) {
            const td = add(row, 'td');
            if (over) td.classList.add('replace-week-over');
            const button = add(td, 'button', text);
            button.type = 'button';
            button.title = detail;
            button.setAttribute('aria-label', detail);
            for (const event of ['mouseenter', 'focus', 'click'])
                button.addEventListener(event, () => {
                    weekDetail.textContent = detail;
                });
        }
        for (const week of weeks) {
            cell(
                current,
                formatHours(week.transfer) + ' sa',
                `${week.label} · ${source.sourceName} · ${source.engagementName}: ${formatHours(week.transfer)} sa devredilecek. Diğer işleri (devredilmez): ${jobs(week.source_other)}.`,
            );
            cell(
                target,
                `${formatHours(week.current)} → ${formatHours(week.projected)} sa`,
                `${week.label} · ${person.name} · Mevcut işleri: ${jobs(week.target_other)}. Devir sonrası: ${formatHours(week.projected)} / ${formatHours(week.capacity)} sa${week.over ? ' · Kapasite aşımı' : ''}.`,
                week.over,
            );
        }
        comparison.hidden = false;
        status.textContent = weeks.some((w) => w.over) ? 'Kırmızı haftalarda devir sonrası kapasite aşılır.' : '';
    }
    let anchor = null,
        source = null,
        candidate = null,
        data = null,
        proof = null,
        seq = 0,
        busy = false;
    const blocked = () => dailyDirty.size || dailySaving || saving || assignSaving;
    const url = () => '/api/engagement/' + source.engagement + '/replace-person';
    function close(focus = false) {
        if (busy || !source) return;
        seq++;
        const previous = anchor;
        if (previous) previous.setAttribute('aria-expanded', 'false');
        anchor = null;
        source = null;
        popup.style.display = 'none';
        if (focus) previous?.focus({ preventScroll: true });
    }
    const position = () => {
        if (anchor) positionCellPopup(popup, anchor);
    };
    function render() {
        if (!data) return;
        const term = search.value.trim().toLocaleLowerCase('tr-TR');
        options.replaceChildren();
        for (const person of data.people) {
            if (
                (!all.checked && !person.units.some((unit) => data.units.includes(unit))) ||
                !(person.name + ' ' + person.title).toLocaleLowerCase('tr-TR').includes(term)
            )
                continue;
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'planner-pick-option';
            button.textContent = person.name + ' — ' + person.title;
            button.setAttribute('aria-pressed', String(person.id === candidate?.id));
            button.addEventListener('click', () => preview(person));
            options.append(button);
        }
        if (!options.childElementCount) options.textContent = 'Uygun kişi bulunamadı.';
    }
    async function preview(person) {
        if (!source || busy) return;
        const id = ++seq;
        candidate = person;
        proof = null;
        confirm.disabled = true;
        hideComparison();
        render();
        status.textContent = 'Kontrol ediliyor…';
        try {
            const result = await api(url(), { source_id: Number(source.source), target_id: person.id });
            if (id !== seq) return;
            proof = result.preview_token;
            showComparison(result.comparison, person);
            confirm.disabled = false;
        } catch (err) {
            if (id === seq) status.textContent = err.message;
        } finally {
            if (id === seq) position();
        }
    }
    async function open(trigger, origin) {
        if (busy) return;
        if (blocked()) {
            showToast('Önce açık booking değişikliklerini bitir.');
            return;
        }
        close();
        closeAssign();
        closeCellPopup();
        anchor = origin;
        source = trigger.dataset;
        candidate = null;
        data = null;
        proof = null;
        const id = ++seq;
        anchor.setAttribute('aria-expanded', 'true');
        byId('replace-context').textContent = source.sourceName + ' · ' + source.engagementName;
        search.value = '';
        all.checked = false;
        confirm.disabled = true;
        options.replaceChildren();
        hideComparison();
        status.textContent = 'Kişiler yükleniyor…';
        position();
        search.focus({ preventScroll: true });
        try {
            const result = await api('/api/engagement/' + source.engagement + '/people-options');
            if (id !== seq) return;
            data = result;
            status.textContent = 'Yeni kişiyi seç.';
            render();
        } catch (err) {
            if (id === seq) status.textContent = err.message;
        } finally {
            if (id === seq) position();
        }
    }
    document.addEventListener('click', (event) => {
        const button = event.target.closest('[data-replace-trigger]');
        const link = event.target.closest('[data-replace-person-link]');
        const trigger =
            button || ((event.ctrlKey || event.metaKey) && link?.parentElement.querySelector('[data-replace-trigger]'));
        if (!trigger) return;
        event.preventDefault();
        open(trigger, button || link);
    });
    document.addEventListener('pointerdown', (e) => {
        if (
            source &&
            !popup.contains(e.target) &&
            !e.target.closest('[data-replace-trigger],[data-replace-person-link]')
        )
            close();
    });
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') close(true);
    });
    byId('replace-close').addEventListener('click', () => close(true));
    search.addEventListener('input', () => {
        render();
        position();
    });
    all.addEventListener('change', () => {
        render();
        position();
    });
    window.addEventListener('resize', position);
    confirm.addEventListener('click', async () => {
        if (!source || !candidate || !proof || busy) return;
        if (blocked()) {
            showToast('Önce açık booking değişikliklerini bitir.');
            return;
        }
        busy = true;
        const done = busyButton(confirm, 'Devrediliyor…');
        status.textContent = '';
        try {
            const result = await api(url(), {
                source_id: Number(source.source),
                target_id: candidate.id,
                preview_token: proof,
            });
            const change = {
                engagements: [Number(source.engagement)],
                people: [Number(source.source), candidate.id],
            };
            if ((await updatePlanBlocks(change).catch(() => false)) || (await updatePlanInPlace().catch(() => false))) {
                busy = false;
                close();
                if (result.undo_token) showBookingUndo(result.undo_token, 'Kişi değiştirildi.');
                else showToast('Kişi değiştirildi.');
                return;
            }
            try {
                sessionStorage.setItem(
                    'planner.replaceFeedback',
                    JSON.stringify({ token: result.undo_token, path: location.pathname + location.search }),
                );
            } catch (_) {}
            rememberExpandedDays();
            refreshGrid();
        } catch (err) {
            proof = null;
            status.textContent = err.message;
        } finally {
            busy = false;
            done();
        }
    });
    try {
        const item = JSON.parse(sessionStorage.getItem('planner.replaceFeedback'));
        if (item?.path === location.pathname + location.search) {
            sessionStorage.removeItem('planner.replaceFeedback');
            if (item.token) showBookingUndo(item.token, 'Kişi değiştirildi.');
            else showToast('Kişi değiştirildi.');
        }
    } catch (_) {}
});
