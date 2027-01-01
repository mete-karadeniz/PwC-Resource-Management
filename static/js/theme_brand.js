(() => {
    const root = document.documentElement;
    // Colours change in one step: transitions are off while the new theme or palette is applied, before the next paint.
    new MutationObserver(() => {
        root.classList.add('theme-switching');
        getComputedStyle(root).color;
        requestAnimationFrame(() => requestAnimationFrame(() => root.classList.remove('theme-switching')));
    }).observe(root, { attributes: true, attributeFilter: ['data-theme', 'data-palette'] });
    const allowed = new Set([
        'momentum',
        'classic',
        'graphite',
        'ocean',
        'teal',
        'plum',
        'contrast',
        'ember',
        'ocean-momentum',
    ]);
    let palette = 'momentum';
    try {
        const saved = localStorage.getItem('planner.palette');
        if (allowed.has(saved)) palette = saved;
    } catch (_) {}
    root.dataset.palette = palette;
    window.applyPlannerPalette = (id) => {
        if (!allowed.has(id)) return false;
        root.dataset.palette = id;
        try {
            localStorage.setItem('planner.palette', id);
            return true;
        } catch (_) {
            return false;
        }
    };
    const icon = document.getElementById('app-favicon');
    if (!icon) return;
    const fallback = icon.getAttribute('href');
    let generation = 0;
    try {
        root.dataset.theme = localStorage.getItem('theme') === 'dark' ? 'dark' : 'light';
    } catch (_) {}
    function syncBrand() {
        const version = ++generation;
        const url = root.dataset.theme === 'dark' ? icon.dataset.dark : icon.dataset.light;
        const brand = document.getElementById('app-brand-mark');
        const probe = new Image();
        if (brand && version === 1) brand.hidden = true; // Later switches keep the old logo until the new one is ready.
        probe.onload = () => {
            if (version !== generation) return;
            icon.removeAttribute('type');
            icon.href = url;
            const img = document.getElementById('app-brand-mark');
            if (img) {
                img.src = url;
                img.hidden = false;
            }
        };
        probe.onerror = () => {
            if (version !== generation) return;
            icon.removeAttribute('type');
            icon.href = fallback;
            const img = document.getElementById('app-brand-mark');
            if (img) {
                img.src = fallback;
                img.hidden = false;
            }
        };
        probe.src = url;
    }
    new MutationObserver(syncBrand).observe(root, { attributes: true, attributeFilter: ['data-theme'] });
    document.addEventListener('DOMContentLoaded', syncBrand, { once: true });
    syncBrand();
    for (const url of [icon.dataset.light, icon.dataset.dark]) new Image().src = url;
})();
