// "Çözüm öner": the ways to move hours above the capacity to someone else, under the person's own row.
document.addEventListener('DOMContentLoaded', () => {
    const table = document.querySelector('.warn-table');
    if (!table) return;
    const make = (tag, cls = '', text = '') => {
        const node = document.createElement(tag);
        if (cls) node.className = cls;
        if (text) node.textContent = text;
        return node;
    };
    function option(person, item) {
        const box = make('li', 'balance-option'),
            text = make('div'),
            button = make('button', 'btn btn-primary btn-sm', 'Taşı');
        button.type = 'button';
        text.append(
            make('strong', '', `${formatHours(item.hours)} sa · ${item.engagement} → ${item.target}`),
            make(
                'small',
                '',
                `${item.title} · ${item.moves.map((m) => `${m.label}: ${formatHours(m.hours)} sa`).join(', ')}`,
            ),
            make('small', '', item.reasons.join(' · ')),
        );
        if (item.solves) text.firstChild.append(make('span', 'badge badge-success', 'Fazlayı bitirir'));
        button.addEventListener('click', async () => {
            const all = box.parentElement.querySelectorAll('button');
            all.forEach((b) => {
                b.disabled = true;
            });
            try {
                const result = await api('/api/advice/balance', {
                    person_id: person,
                    target_id: item.target_id,
                    engagement_id: item.engagement_id,
                    moves: item.moves.map((m) => ({ week: m.week, hours: m.hours })),
                });
                showBookingUndo(result.undo_token, result.text);
                await load(person);
            } catch (err) {
                all.forEach((b) => {
                    b.disabled = false;
                });
                showToast(err.message, 6000);
                if (err.stale) load(person);
            }
        });
        box.append(text, button);
        return box;
    }
    const holder = (person) => table.querySelector(`[data-balance-for="${person}"] td`);
    async function load(person) {
        const cell = holder(person);
        if (!cell) return;
        try {
            const { excess, options } = await api(`/api/advice/balance/${person}?weeks=${table.dataset.weeks}`),
                list = make('ul', 'balance-list');
            if (!excess) {
                cell.replaceChildren(make('p', 'balance-note', 'Bu dönemde artık kapasite aşımı yok.'));
                return;
            }
            if (!options.length) {
                cell.replaceChildren(
                    make(
                        'p',
                        'balance-note',
                        `${formatHours(excess)} saat fazla var ama aynı unvandan bu haftalarda yeri olan biri bulunamadı. İşin haftalarını kaydırmayı veya başka bir unvanı deneyebilirsin.`,
                    ),
                );
                return;
            }
            list.append(...options.map((item) => option(person, item)));
            cell.replaceChildren(
                make(
                    'p',
                    'balance-note',
                    `Dönemdeki fazla: ${formatHours(excess)} saat. Taşımadan sonra Geri al çıkar.`,
                ),
                list,
            );
        } catch (err) {
            cell.replaceChildren(make('p', 'balance-note', err.message));
        }
    }
    table.addEventListener('click', (event) => {
        const button = event.target.closest('[data-balance]');
        if (!button) return;
        const row = button.closest('tr'),
            person = Number(row.dataset.person),
            open = row.nextElementSibling?.dataset.balanceFor;
        button.setAttribute('aria-expanded', String(!open));
        button.textContent = open ? 'Çözüm öner' : 'Kapat';
        if (open) {
            row.nextElementSibling.remove();
            return;
        }
        const line = make('tr', 'balance-row'),
            cell = make('td');
        line.dataset.balanceFor = person;
        cell.colSpan = row.cells.length;
        cell.append(make('p', 'balance-note', 'Uygun kişiler aranıyor…'));
        line.append(cell);
        row.after(line);
        load(person);
    });
});
