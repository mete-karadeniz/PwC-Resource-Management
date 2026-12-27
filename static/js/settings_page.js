// Month cards: a bar per month, a summary, and a save button that wakes up only when something changed.
document.querySelectorAll('[data-month-form]').forEach((form) => {
    const inputs = [...form.querySelectorAll('.month-tile input')],
        button = form.querySelector('[type=submit]'),
        summary = form.querySelector('.month-summary');
    const hours = (value) => formatHours(Math.round(value * 100) / 100);
    function paint() {
        // In a group an empty month shows, and counts as, the hours of the plan.
        const values = inputs.map((input) =>
                input.value !== '' ? Number(input.value) : Number(input.placeholder) || null,
            ),
            known = values.filter((value) => value !== null),
            top = Math.max(1, ...known);
        const sum = known.reduce((total, value) => total + value, 0);
        inputs.forEach((input, i) => {
            const tile = input.closest('.month-tile');
            tile.querySelector('b').style.width = (100 * (values[i] || 0)) / top + '%';
            tile.classList.toggle('month-changed', input.value !== input.defaultValue);
            tile.classList.toggle('month-empty', values[i] === null);
        });
        summary.textContent = !known.length
            ? 'Henüz ay girilmedi'
            : form.dataset.monthForm === 'total'
              ? `Yıl toplamı ${hours(sum)} sa · ${known.length}/12 ay girildi`
              : `Yıl ortalaması ${hours(sum / known.length)} sa · en yüksek ${hours(top)} sa`;
        button.disabled = !inputs.some((input) => input.value !== input.defaultValue);
    }
    form.addEventListener('input', paint);
    form.addEventListener('month-saved', () => {
        inputs.forEach((input) => {
            input.defaultValue = input.value;
        });
        paint();
    });
    paint();
});

document.querySelectorAll('[data-sort-list]').forEach((list) =>
    makeSortable(list, async (rows) => {
        await api('/api/order/' + list.dataset.sortList, { ids: rows.map((row) => Number(row.dataset.sortId)) });
        showToast('Sıralama kaydedildi.');
    }),
);
