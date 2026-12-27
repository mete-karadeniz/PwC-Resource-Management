// Request form for planners and the approval panel for resourcers. Both show the same week table.
/* columns: [heading, row => text]; the optional input column edits row[edit.key]; load(row) gives the week total that is coloured. */
function requestWeekTable(rows, columns, edit = null) {
    const wrap = requestNode('div', 'staff-table-wrap'),
        table = requestNode('table', 'req-week-table'),
        head = requestNode('tr'),
        body = document.createElement('tbody');
    for (const text of [
        'Hafta',
        ...columns.map((c) => c[0]),
        ...(edit ? [edit.label, edit.totalLabel].filter(Boolean) : []),
    ])
        head.append(requestNode('th', '', text));
    for (const row of rows) {
        const line = requestNode('tr');
        line.append(requestNode('td', '', row.label), ...columns.map((c) => requestNode('td', '', c[1](row))));
        if (edit) {
            const cell = requestNode('td'),
                input = requestNode('input', 'planner-field'),
                total = requestNode('td');
            input.type = 'number';
            input.min = 0;
            input.max = 168;
            input.step = 0.5;
            input.required = true;
            input.value = row[edit.key];
            input.setAttribute('aria-label', `${row.label} haftası, ${edit.label}`);
            const paint = () => {
                row[edit.key] = Number(input.value || 0);
                if (!edit.total) return;
                const sum = Math.round(edit.total(row) * 100) / 100;
                total.textContent = row.cap ? `${formatHours(sum)} / ${formatHours(row.cap)}` : '—';
                total.className = !row.cap
                    ? ''
                    : sum > row.cap
                      ? 'load-red'
                      : sum >= row.cap * 0.85
                        ? 'load-yellow'
                        : 'load-green';
            };
            input.addEventListener('input', () => {
                row.touched = true;
                paint();
            });
            row.set = (value) => {
                input.value = value;
                paint();
            };
            paint();
            cell.append(input);
            line.append(cell);
            if (edit.totalLabel) line.append(total);
        }
        body.append(line);
    }
    const thead = document.createElement('thead');
    thead.append(head);
    table.append(thead, body);
    wrap.append(table);
    return wrap;
}
const requestHours = (value) => (value ? formatHours(value) + ' sa' : '—');

document.addEventListener('DOMContentLoaded', () => {
    // Refresh only the list, so a half-filled form or an open menu is left alone.
    async function renew(message) {
        let done = false;
        try {
            done = await swapContent(byId('request-list') ? '#request-list' : '.content-area');
        } catch (_) {}
        if (done) showToast(message);
        else location.reload();
    }
    const form = byId('request-form');
    if (form) {
        const host = byId('request-weeks'),
            status = form.querySelector('[role=status]'),
            team = form.elements.team_person;
        const person = personPicker(form.querySelector('[data-name=person_id]'), refresh),
            replacement = personPicker(form.querySelector('[data-name=new_person_id]'), refresh);
        let rows = [],
            token = 0;
        const kind = () => form.elements.kind.value,
            byRole = () => kind() === 'new' && form.elements.who.value === 'role';
        const personId = () => (kind() === 'new' ? person.value : team.value);
        function layout() {
            const on = {
                new: kind() === 'new',
                person: kind() === 'new' && !byRole(),
                team: kind() !== 'new',
                swap: kind() === 'swap',
                role: byRole(),
                hours: kind() === 'new',
            };
            for (const node of form.querySelectorAll('[data-for]')) node.hidden = !on[node.dataset.for];
            byId('team-label').textContent =
                { swap: 'Değiştirilecek kişi', release: 'Bırakılacak kişi' }[kind()] || 'Kişi';
        }
        async function loadTeam() {
            const eid = form.elements.engagement_id.value;
            team.replaceChildren(new Option(eid ? 'Yükleniyor…' : 'Önce engagement seç', ''));
            if (!eid || kind() === 'new') return;
            try {
                const { people } = await api(`/api/engagement/${eid}/team`);
                if (eid !== form.elements.engagement_id.value) return;
                team.replaceChildren(
                    new Option(people.length ? 'Seç…' : 'Bu işte ileri tarihli kişi yok', ''),
                    ...people.map((p) => {
                        const option = new Option(`${p.name} — ${p.title}`, p.id);
                        option.dataset.start = p.first;
                        option.dataset.weeks = p.weeks;
                        return option;
                    }),
                );
            } catch (error) {
                status.textContent = error.message;
            }
        }
        async function refresh() {
            const mine = ++token,
                id = personId(),
                eid = form.elements.engagement_id.value,
                { start, weeks, hours } = form.elements;
            rows = [];
            status.textContent = '';
            if (byRole() || !id || !eid || !start.value || !weeks.value) {
                host.replaceChildren();
                return;
            }
            const query = (pid) =>
                '/api/staffing/weeks?' +
                new URLSearchParams({ person: pid, engagement: eid, start: start.value, weeks: weeks.value });
            try {
                const [main, other] = await Promise.all([
                    api(query(id)),
                    kind() === 'swap' && replacement.value ? api(query(replacement.value)) : null,
                ]);
                if (mine !== token) return;
                rows = main.rows;
                rows.forEach((row, i) => {
                    row.want = kind() === 'new' ? Number(hours.value || 0) : row.current;
                    row.free = other?.rows[i];
                });
                const free = (row) => requestHours(Math.max(0, Math.round((row.cap - row.load) * 100) / 100));
                if (kind() === 'new')
                    host.replaceChildren(
                        requestWeekTable(rows, [['Boş saati', free]], {
                            key: 'want',
                            label: 'İstenen saat',
                            totalLabel: 'Haftalık toplamı',
                            total: (row) => row.load + row.want,
                        }),
                    );
                else if (kind() === 'hours')
                    host.replaceChildren(
                        requestWeekTable(
                            rows,
                            [
                                ['Şu an bu işte', (row) => requestHours(row.current)],
                                ['Boş saati', free],
                            ],
                            {
                                key: 'want',
                                label: 'İstenen saat',
                                totalLabel: 'Haftalık toplamı',
                                total: (row) => row.load - row.current + row.want,
                            },
                        ),
                    );
                else
                    host.replaceChildren(
                        requestWeekTable(rows, [
                            [
                                kind() === 'swap' ? 'Devredilecek saat' : 'Bırakılacak saat',
                                (row) => requestHours(row.current),
                            ],
                            ...(other ? [[replacement.text + ' boş saati', (row) => free(row.free)]] : []),
                        ]),
                    );
            } catch (error) {
                if (mine === token) host.replaceChildren(requestNode('p', 'planner-msg', error.message));
            }
        }
        form.addEventListener('change', async (event) => {
            const name = event.target.name;
            if (name === 'kind' || name === 'engagement_id') {
                layout();
                await loadTeam();
            }
            if (name === 'who') layout();
            if (name === 'team_person') {
                const option = team.selectedOptions[0];
                if (option?.dataset.start) {
                    form.elements.start.value = option.dataset.start;
                    form.elements.weeks.value = option.dataset.weeks;
                }
            }
            if (name === 'hours' && rows.length) {
                rows.forEach((row) => row.set(form.elements.hours.value || 0));
                return;
            }
            if (['kind', 'engagement_id', 'who', 'team_person', 'start', 'weeks'].includes(name)) refresh();
        });
        form.addEventListener('submit', async (event) => {
            event.preventDefault();
            const button = form.querySelector('button[type=submit]'),
                f = form.elements;
            if (button.disabled) return;
            const payload = { kind: kind(), engagement_id: f.engagement_id.value, note: f.note.value };
            if (byRole())
                Object.assign(payload, {
                    title: f.title.value,
                    people_count: f.people_count.value,
                    start: f.start.value,
                    weeks: f.weeks.value,
                    hours: f.hours.value,
                });
            else {
                if (!personId()) {
                    status.textContent = 'Listeden bir kişi seç.';
                    return;
                }
                if (!rows.length) {
                    status.textContent = 'Haftalar yüklenmedi. Dönemi kontrol et.';
                    return;
                }
                if (kind() === 'swap' && replacement.text.trim() && !replacement.value) {
                    status.textContent = 'Yerine geçecek kişiyi listeden seç veya alanı boşalt.';
                    return;
                }
                Object.assign(payload, {
                    person_id: personId(),
                    new_person_id: kind() === 'swap' ? replacement.value : '',
                    weeks: rows.map((row) => ({ week: row.week, hours: row.want })),
                });
            }
            button.disabled = true;
            status.textContent = 'Gönderiliyor…';
            try {
                await api('/api/demand', payload);
                await renew('Talep gönderildi.');
                const eid = f.engagement_id.value,
                    asked = kind(),
                    who = f.who.value;
                form.reset();
                f.engagement_id.value = eid;
                f.kind.value = asked;
                f.who.value = who;
                person.clear();
                replacement.clear();
                rows = [];
                status.textContent = '';
                layout();
                await loadTeam();
                refresh();
            } catch (error) {
                status.textContent = error.message;
            }
            button.disabled = false;
        });
        layout();
        loadTeam();
        refresh();
    }

    async function openReview(card, panel) {
        const id = card.dataset.demand,
            kind = card.dataset.kind,
            moves = kind === 'new' || kind === 'swap';
        const controls = requestNode('div', 'req-fields'),
            host = requestNode('div', 'req-weeks'),
            send = requestNode('div', 'req-send'),
            status = requestNode('p', 'planner-msg');
        status.setAttribute('role', 'status');
        const labelled = (text, field, cls = '') => {
            const label = requestNode('label', cls, text + ' ');
            field.classList.add('planner-field');
            label.append(field);
            return label;
        };
        const field = (type, extra = {}) => Object.assign(document.createElement('input'), { type, ...extra });
        const first = await api(`/api/demand/${id}/review`);
        const start = field('date', { value: first.start }),
            weeks = field('number', { min: 1, max: 26, value: first.weeks }),
            all = field('number', { min: 0, max: 168, step: 0.5, placeholder: '—' }),
            note = field('text', { maxLength: 200 });
        let picker = null,
            type = null,
            rows = first.rows,
            token = 0;
        if (moves) {
            const box = requestNode('div', 'staff-wide'),
                pick = requestNode('div', 'person-picker');
            pick.dataset.id = `review-person-${id}`;
            if (first.person) {
                pick.dataset.value = first.person.id;
                pick.dataset.text = first.person.name;
            }
            const label = requestNode('label', '', kind === 'swap' ? 'Yerine geçecek kişi' : 'Verilecek kişi');
            label.htmlFor = pick.dataset.id;
            box.append(label, pick);
            controls.append(box);
            picker = personPicker(pick, reload);
        }
        controls.append(
            labelled('Başlangıç', start),
            labelled('Süre (hafta)', weeks),
            labelled('Bütün haftalara', all),
        );
        if (kind === 'new') {
            type = document.createElement('select');
            type.append(new Option('Final', 'final'), new Option('Ghost', 'ghost'), new Option('Stok', 'stock'));
            controls.append(labelled('Tip', type));
        }
        const approve = requestNode(
            'button',
            'btn btn-primary',
            kind === 'release' ? 'Bırakmayı onayla' : 'Onayla ve plana işle',
        );
        approve.type = 'button';
        send.append(labelled('İsteyene not (isteğe bağlı)', note, 'staff-wide'), approve);
        panel.replaceChildren(controls, host, send, status);
        function draw() {
            const columns =
                kind === 'swap'
                    ? [
                          ['Şu anki kişi', (row) => requestHours(row.source)],
                          [
                              'Yeni kişinin diğer işleri',
                              (row) => (row.cap ? requestHours(row.load - row.current) : '—'),
                          ],
                      ]
                    : [
                          ['Diğer işleri', (row) => requestHours(row.load - row.current)],
                          ...(kind === 'new' ? [] : [['Şu an bu işte', (row) => requestHours(row.current)]]),
                          ...(kind === 'release'
                              ? []
                              : [['İstenen', (row) => (row.asked === null ? '—' : formatHours(row.asked) + ' sa')]]),
                      ];
            host.replaceChildren(
                requestWeekTable(rows, columns, {
                    key: 'give',
                    label: kind === 'release' ? 'Kalacak saat' : 'Verilecek saat',
                    totalLabel: 'Haftalık toplamı',
                    total: (row) => row.load - row.current + row.give,
                }),
            );
        }
        async function reload() {
            const mine = ++token,
                edited = new Map(rows.filter((row) => row.touched).map((row) => [row.week, row.give]));
            status.textContent = '';
            approve.disabled = true;
            try {
                const data = await api(
                    `/api/demand/${id}/review?` +
                        new URLSearchParams({ start: start.value, weeks: weeks.value, person: picker?.value || '' }),
                );
                if (mine !== token) return;
                rows = data.rows;
                for (const row of rows)
                    if (edited.has(row.week)) {
                        row.give = edited.get(row.week);
                        row.touched = true;
                    }
                draw();
                approve.disabled = false;
            } catch (error) {
                if (mine === token) status.textContent = error.message;
            }
        }
        start.addEventListener('change', reload);
        weeks.addEventListener('change', reload);
        all.addEventListener('input', () => {
            if (all.value !== '')
                rows.forEach((row) => {
                    row.touched = true;
                    row.set(all.value);
                });
        });
        approve.addEventListener('click', async () => {
            if (approve.disabled) return;
            if (picker && !picker.value) {
                status.textContent = 'Listeden bir kişi seç.';
                return;
            }
            const payload = {
                person_id: picker?.value,
                booking_type: type?.value || 'final',
                decision_note: note.value,
                weeks: rows.map((row) => ({
                    week: row.week,
                    hours: row.give,
                    current: row.current,
                    source: row.source,
                })),
            };
            approve.disabled = true;
            status.textContent = 'Plana işleniyor…';
            try {
                let result;
                try {
                    result = await api(`/api/demand/${id}/approve`, payload);
                } catch (error) {
                    if (
                        !error.over ||
                        !(await askConfirm(error.message + ' Yine de onaylansın mı?', { ok: 'Yine de onayla' }))
                    )
                        throw error;
                    result = await api(`/api/demand/${id}/approve`, { ...payload, allow_over: true });
                }
                card.replaceChildren(requestNode('p', 'req-done', 'Onaylandı ve plana işlendi.'));
                showBookingUndo(result.undo_token, 'Talep onaylandı.');
            } catch (error) {
                approve.disabled = false;
                status.textContent = error.message;
                if (error.stale) {
                    await reload();
                    status.textContent = error.message + ' Güncel saatler yüklendi, kontrol edip tekrar onayla.';
                }
            }
        });
        draw();
    }
    document.addEventListener('click', async (event) => {
        const button = event.target.closest('[data-review],[data-reject],[data-demand-action]');
        if (!button || button.disabled) return;
        const card = button.closest('[data-demand]');
        if (button.dataset.demandAction) {
            const action = button.dataset.demandAction;
            button.disabled = true;
            try {
                await api(`/api/demand/${card.dataset.demand}/${action}`, {});
                await renew(
                    { delete: 'Talep silindi.', withdraw: 'Talep geri çekildi.', reopen: 'Talep yeniden açıldı.' }[
                        action
                    ],
                );
            } catch (error) {
                showToast(error.message, 5000);
                button.disabled = false;
            }
            return;
        }
        const target = card.querySelector(button.hasAttribute('data-review') ? '.req-panel' : '.req-reject'),
            open = target.hidden;
        card.querySelectorAll('.req-panel,.req-reject').forEach((part) => {
            part.hidden = true;
        });
        card.querySelectorAll('[aria-expanded]').forEach((item) => item.setAttribute('aria-expanded', 'false'));
        target.hidden = !open;
        button.setAttribute('aria-expanded', String(open));
        if (!open) return;
        if (target.matches('.req-reject')) {
            target.elements.reason.focus();
            return;
        }
        if (target.childElementCount) return;
        target.textContent = 'Yükleniyor…';
        try {
            await openReview(card, target);
        } catch (error) {
            target.replaceChildren();
            target.hidden = true;
            button.setAttribute('aria-expanded', 'false');
            showToast(error.message, 5000);
        }
    });
    document.addEventListener('submit', async (event) => {
        if (!event.target.matches('.req-reject')) return;
        event.preventDefault();
        const form = event.target,
            button = form.querySelector('button');
        button.disabled = true;
        try {
            await api(`/api/demand/${form.closest('[data-demand]').dataset.demand}/reject`, {
                reason: form.elements.reason.value,
            });
            await renew('Talep reddedildi.');
        } catch (error) {
            showToast(error.message, 5000);
            button.disabled = false;
        }
    });
});
