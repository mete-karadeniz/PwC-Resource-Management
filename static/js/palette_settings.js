(() => {
    const options = document.getElementById('planner-palette-options');
    if (!options) return;
    const root = document.documentElement;
    const controls = options.closest('.palette-settings').querySelectorAll('input[name="palette-mode"]');
    const buttons = [...options.querySelectorAll('[data-palette-option]')];
    function sync() {
        for (const control of controls) control.checked = control.value === root.dataset.theme;
        for (const button of buttons) button.setAttribute('aria-pressed', String(button.dataset.paletteOption === root.dataset.palette));
    }
    options.addEventListener('click', event => {
        const button = event.target.closest('[data-palette-option]');
        if (!button) return;
        const saved = window.applyPlannerPalette(button.dataset.paletteOption);
        sync();
        document.getElementById('planner-palette-status').textContent = button.querySelector('strong').textContent + (saved ? ' teması seçildi.' : ' teması uygulandı; tarayıcı tercihi saklanamadı.');
    });
    for (const control of controls) control.addEventListener('change', () => { if (control.checked) setTheme(control.value); });
    new MutationObserver(sync).observe(root,{attributes:true,attributeFilter:['data-theme','data-palette']});
    sync();
})();