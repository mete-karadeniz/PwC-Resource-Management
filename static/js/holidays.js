// Holidays of one year and the two capacity switches; one button saves both.
(() => {
    const form = document.getElementById('holiday-form');
    if (!form) return;
    const list = document.getElementById('holiday-list'),
        empty = document.getElementById('holiday-empty'),
        button = form.querySelector('[type=submit]'),
        status = form.querySelector('[role=status]'),
        year = form.dataset.year;
    const rows = () =>
        [...list.children].map((row) => {
            const [day, name, half] = row.querySelectorAll('input');
            return { day: day.value, name: name.value.trim(), half: half.checked };
        });
    const state = () => JSON.stringify([rows(), form.elements.holidays.checked, form.elements.leave.checked]);
    let saved = state();
    function paint() {
        empty.hidden = list.children.length > 0;
        button.disabled = state() === saved;
        status.textContent = '';
    }
    function add({ day = '', name = '', half = false } = {}) {
        const row = document.createElement('div');
        row.className = 'holiday-row';
        row.innerHTML = `<input type="date" class="setting-input" min="${year}-01-01" max="${year}-12-31" required aria-label="Tarih"><input type="text" class="setting-input" maxlength="80" required aria-label="Tatilin adı"><label class="planner-toggle"><input type="checkbox"> Yarım gün</label><button type="button" class="action-btn action-delete" aria-label="Kaldır"><i class="fas fa-trash-alt" aria-hidden="true"></i></button>`;
        const [date, text, box] = row.querySelectorAll('input');
        date.value = day;
        text.value = name;
        box.checked = half;
        list.append(row);
        return date;
    }
    document.getElementById('holiday-add').addEventListener('click', () => {
        const date = add();
        paint();
        date.focus();
    });
    document.getElementById('holiday-suggest').addEventListener('click', () => {
        const known = new Set(rows().map((row) => row.day)),
            missing = JSON.parse(form.dataset.suggested).filter((item) => !known.has(item.day));
        missing.forEach(add);
        list.append(
            ...[...list.children].sort((a, b) =>
                a.querySelector('input').value.localeCompare(b.querySelector('input').value),
            ),
        );
        paint();
        status.textContent = missing.length
            ? `${missing.length} gün eklendi. Kontrol edip kaydet.`
            : 'Eklenecek yeni gün yok.';
    });
    list.addEventListener('click', (event) => {
        const drop = event.target.closest('.action-delete');
        if (drop) {
            drop.closest('.holiday-row').remove();
            paint();
        }
    });
    form.addEventListener('input', paint);
    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        if (button.disabled) return;
        button.disabled = true;
        const sent = state();
        try {
            await api('/api/holidays', {
                year: Number(year),
                days: rows(),
                rules: { holidays: form.elements.holidays.checked, leave: form.elements.leave.checked },
            });
            saved = sent;
            paint();
            showToast('Tatiller ve kapasite ayarı kaydedildi.');
        } catch (err) {
            status.textContent = err.message;
            button.disabled = false;
        }
    });
})();
