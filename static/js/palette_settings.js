(() => {
    const options = document.getElementById('planner-palette-options');
    if (!options) return;
    const root = document.documentElement;
    const night = document.getElementById('night-mode');
    const buttons = [...options.querySelectorAll('[data-palette-option]')];
    function sync() {
        night.checked = root.dataset.theme === 'dark';
        for (const button of buttons)
            button.setAttribute('aria-pressed', String(button.dataset.paletteOption === root.dataset.palette));
    }
    options.addEventListener('click', (event) => {
        const button = event.target.closest('[data-palette-option]');
        if (!button) return;
        const saved = window.applyPlannerPalette(button.dataset.paletteOption);
        sync();
        document.getElementById('planner-palette-status').textContent =
            button.querySelector('strong').textContent +
            (saved ? ' teması seçildi.' : ' teması uygulandı; tarayıcı tercihi saklanamadı.');
    });
    night.addEventListener('change', () => setTheme(night.checked ? 'dark' : 'light'));
    new MutationObserver(sync).observe(root, { attributes: true, attributeFilter: ['data-theme', 'data-palette'] });
    sync();
})();
