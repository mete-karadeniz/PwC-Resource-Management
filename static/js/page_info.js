document.addEventListener('DOMContentLoaded', () => {
    const trigger = byId('page-info-toggle'),
        panel = byId('page-info-popup');
    if (!trigger || !panel) return;
    const info = bindPlanPopover(trigger, panel);
    const search = byId('quick-search-toggle');
    search?.addEventListener('click', () => info.close());
    document.addEventListener('keydown', (e) => {
        if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') info.close();
    });
});
