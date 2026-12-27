function planSelection(field) {
    try {
        const values = JSON.parse(field.value);
        return Array.isArray(values) ? values : [];
    } catch (_) {
        return [];
    }
}
function mountPlanMulti(field, choices, label) {
    const root = document.createElement('details');
    root.className = 'plan-multi';
    root.dataset.multiWidget = '';
    const summary = document.createElement('summary');
    summary.className = 'planner-field';
    root.append(summary);
    const panel = document.createElement('div');
    panel.className = 'plan-multi-options';
    root.append(panel);
    const search = document.createElement('input');
    search.type = 'search';
    search.className = 'planner-field';
    search.placeholder = label + ' ara…';
    search.setAttribute('aria-label', search.placeholder);
    panel.append(search);
    const list = document.createElement('div');
    list.className = 'plan-multi-list';
    panel.append(list);
    (field.closest('label') || field).after(root);
    field.type = 'hidden';
    let shown;
    function sync() {
        const selected = planSelection(field);
        summary.textContent = label + (selected.length ? ' · ' + selected.length : '');
        if (shown === field.value) return;
        shown = field.value;
        for (const choice of list.querySelectorAll('[data-plan-choice]'))
            choice.setAttribute('aria-pressed', String(selected.includes(choice.value)));
    }
    function render() {
        const term = search.value.trim().toLocaleLowerCase('tr-TR');
        list.replaceChildren();
        for (const [value, text] of choices)
            if (text.toLocaleLowerCase('tr-TR').includes(term)) {
                const choice = document.createElement('button');
                choice.type = 'button';
                choice.value = value;
                choice.dataset.planChoice = '';
                choice.textContent = text;
                choice.setAttribute('aria-pressed', String(planSelection(field).includes(value)));
                list.append(choice);
                choice.addEventListener('click', () => {
                    const selected = new Set(planSelection(field));
                    if (selected.has(value)) selected.delete(value);
                    else selected.add(value);
                    field.value = JSON.stringify([...selected]);
                    sync();
                    field.dispatchEvent(new Event('change', { bubbles: true }));
                });
            }
        if (!list.childElementCount) list.textContent = 'Sonuç yok.';
    }
    search.addEventListener('input', render);
    root.addEventListener('toggle', () => {
        if (root.open) {
            render();
            search.focus({ preventScroll: true });
        }
    });
    field.syncPlanMulti = sync;
    sync();
    return root;
}
function planOptions(items) {
    return [...new Map(items.filter(([id]) => id)).entries()].sort((a, b) => a[1].localeCompare(b[1], 'tr'));
}

// A pinned list floats over the page, so it closes when the person goes on elsewhere. Lists inside the filter window
// are part of that window and only fold when the window itself is left; folding them earlier would move what is about
// to be clicked.
(() => {
    const opened = () => [...document.querySelectorAll('details[data-multi-widget][open]')];
    const leave = (event) => {
        for (const root of opened())
            if (!(root.closest('.team-pin') ? root : root.closest('.cell-popup') || root).contains(event.target))
                root.open = false;
    };
    document.addEventListener('pointerdown', leave, true);
    document.addEventListener('focusin', leave);
    document.addEventListener('keydown', (event) => {
        const root = event.key === 'Escape' && opened().find((item) => item.closest('.team-pin'));
        if (root) {
            root.open = false;
            root.querySelector('summary').focus({ preventScroll: true });
        }
    });
})();
