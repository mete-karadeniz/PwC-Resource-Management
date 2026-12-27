// Many settings load the page again when they are saved. The section that was used stays where it was on the screen, also
// after a link to another year; a name after # in the address only counts when coming from another page.
(() => {
    const key = 'planner.settingsPlace',
        sections = () => [...document.querySelectorAll('.settings-section, .hub-section')];
    let used = null;
    const note = (event) => {
        used = event.target.closest?.('.settings-section, .hub-section') || used;
    };
    for (const type of ['pointerdown', 'focusin', 'change']) document.addEventListener(type, note, true);
    window.addEventListener('pagehide', () => {
        const all = sections(),
            seen = used?.isConnected && used.getBoundingClientRect(),
            place =
                seen && seen.bottom > 0 && seen.top < innerHeight
                    ? used
                    : all.find((node) => node.getBoundingClientRect().bottom > 80);
        if (!place) return;
        const top = place.getBoundingClientRect().top;
        try {
            sessionStorage.setItem(
                key,
                JSON.stringify({ path: location.pathname, id: place.id, index: all.indexOf(place), top }),
            );
        } catch (_) {}
    });
    let kept = null;
    try {
        kept = JSON.parse(sessionStorage.getItem(key));
        sessionStorage.removeItem(key);
    } catch (_) {}
    const same =
        performance.getEntriesByType('navigation')[0]?.type === 'reload' ||
        (document.referrer && new URL(document.referrer).pathname === location.pathname);
    if (!kept || kept.path !== location.pathname || !same) return;
    history.scrollRestoration = 'manual';
    if (location.hash) history.replaceState(history.state, '', location.pathname + location.search);
    let moved = false;
    for (const type of ['wheel', 'pointerdown', 'keydown', 'touchstart'])
        window.addEventListener(type, () => (moved = true), { once: true, passive: true, capture: true });
    const restore = () => {
        const place = (kept.id && document.getElementById(kept.id)) || sections()[kept.index];
        if (place && !moved)
            window.scrollBy({ top: place.getBoundingClientRect().top - kept.top, behavior: 'instant' });
    };
    restore();
    document.addEventListener('DOMContentLoaded', restore);
    window.addEventListener('load', restore);
})();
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
