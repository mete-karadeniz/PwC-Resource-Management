(() => {
    const key = 'planner.interfaceScale';
    const normalize = (value) => Math.max(50, Math.min(150, Math.round(Number(value) || 100)));
    let applied = 100;
    try {
        applied = normalize(localStorage.getItem(key));
    } catch (_) {}
    // Viewport units shrink with the zoom, so the stylesheet divides it back out (--page-h).
    const paint = () => {
        document.documentElement.style.zoom = String(applied / 100);
        document.documentElement.style.setProperty('--ui-zoom', String(applied / 100));
    };
    paint();
    try {
        for (const [name, width] of Object.entries(JSON.parse(localStorage.getItem('planner.columns')) || {}))
            if (/^--[a-z0-9-]+$/.test(name) && width >= 80 && width <= 600)
                document.documentElement.style.setProperty(name, width + 'px');
    } catch (_) {}
    document.addEventListener('DOMContentLoaded', () => {
        const field = document.getElementById('interface-scale');
        if (!field) return;
        const output = document.getElementById('interface-scale-value');
        const apply = document.getElementById('interface-scale-apply');
        function preview() {
            const draft = normalize(field.value);
            output.value = '%' + draft;
            field.setAttribute('aria-valuetext', 'Yüzde ' + draft);
            apply.disabled = draft === applied;
        }
        function commit(value) {
            applied = normalize(value);
            paint();
            try {
                localStorage.setItem(key, String(applied));
            } catch (_) {}
            field.value = String(applied);
            preview();
            window.dispatchEvent(new Event('resize')); // Tables and open popups follow the new scale.
        }
        field.value = String(applied);
        field.addEventListener('input', preview);
        apply.addEventListener('click', () => commit(field.value));
        document.getElementById('interface-scale-reset').addEventListener('click', () => commit(100));
        preview();
    });
})();
