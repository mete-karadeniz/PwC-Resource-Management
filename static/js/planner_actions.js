function showBookingUndo(token, label = 'Kaydedildi.') {
    if (!token) return;
    document.getElementById('booking-undo')?.remove();
    const bar = document.createElement('div'); bar.id = 'booking-undo'; bar.className = 'toast booking-undo';
    const message = document.createElement('span'); message.setAttribute('role','status'); message.textContent = label;
    const button = document.createElement('button'); button.type = 'button'; button.className = 'btn btn-outline btn-sm'; button.textContent = 'Geri al';
    bar.append(message, button); document.body.append(bar);
    const timer = setTimeout(() => bar.remove(), 60000);
    button.addEventListener('click', async () => {
        if (saving || dailySaving || dailyDirty.size) { message.textContent = 'Önce açık değişiklikleri bitir.'; return; }
        button.disabled = true;
        try {
            await api('/api/booking/undo', {token});
            clearTimeout(timer); bar.remove();
            rememberExpandedDays(); refreshGrid();
        } catch (err) { message.textContent = err.message; }
    });
}

document.addEventListener('DOMContentLoaded', () => {
    const search = byId('quick-search-toggle'), searchForm = byId('quick-search-form');
    function isSearchOpen() { return search.getAttribute('aria-expanded') === 'true'; }
    function setSearch(open, refocus = false) {
        search.setAttribute('aria-expanded', String(open)); searchForm.hidden = !open;
        if (open) byId('quick-search').focus({preventScroll:true});
        else if (refocus) search.focus({preventScroll:true});
    }
    search?.addEventListener('click', () => setSearch(!isSearchOpen()));
    document.addEventListener('keydown', event => {
        if (!search) return;
        if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); setSearch(true); }
        if (event.key === 'Escape' && isSearchOpen()) setSearch(false, true);
    });
    document.addEventListener('pointerdown', event => {
        if (search && isSearchOpen() && !event.target.closest('.quick-search-wrap')) setSearch(false);
    });
    function bindPopup(anchorId, popupId) {
        const anchor = byId(anchorId), popup = byId(popupId);
        if (!anchor || !popup) return;
        anchor.setAttribute('aria-haspopup','dialog'); anchor.setAttribute('aria-expanded','false');
        const opened = () => anchor.getAttribute('aria-expanded') === 'true';
        const close = (focus = false) => {
            popup.style.display = 'none'; anchor.setAttribute('aria-expanded','false');
            if (focus) anchor.focus({preventScroll:true});
        };
        anchor.addEventListener('click', () => {
            if (opened()) { close(true); return; }
            closeAssign(); closeCellPopup(); positionCellPopup(popup,anchor); anchor.setAttribute('aria-expanded','true');
            popup.querySelector('input:not([type=checkbox]), select')?.focus({preventScroll:true});
        });
        popup.querySelector('[data-close]').addEventListener('click', () => close(true));
        document.addEventListener('pointerdown', event => { if (opened() && !popup.contains(event.target) && !anchor.contains(event.target)) close(); });
        document.addEventListener('keydown', event => { if (opened() && event.key === 'Escape') close(true); });
        if (typeof ResizeObserver !== 'undefined') new ResizeObserver(() => { if (opened()) positionCellPopup(popup,anchor); }).observe(popup);
    }
    bindPopup('profile-edit','profile-popup');
    byId('profile-form')?.addEventListener('submit', async event => {
        event.preventDefault();
        if (dailyDirty.size || dailySaving || saving) { showToast('Önce açık booking değişikliklerini bitir.'); return; }
        const form = event.currentTarget, data = new FormData(form), payload = Object.fromEntries(data);
        const button = form.querySelector('button[type=submit]'), status = form.querySelector('[role=status]');
        if (button.disabled) return;
        payload.units = data.getAll('units'); button.disabled = true;
        try { await api(form.dataset.url, payload); rememberExpandedDays(); refreshGrid(); }
        catch (err) { status.textContent = err.message; }
        finally { button.disabled = false; }
    });
});
