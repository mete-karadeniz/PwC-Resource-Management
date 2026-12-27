let lastUndo = null;
function showBookingUndo(token, label = 'Kaydedildi.') {
    if (!token) return;
    // Only the latest change can be undone, so the previous card loses its button and leaves soon.
    if (lastUndo) {
        lastUndo.bar.id = '';
        lastUndo.button.remove();
        lastUndo.toast.expire(2500);
    }
    const bar = document.createElement('div');
    bar.id = 'booking-undo';
    bar.className = 'booking-undo';
    const message = document.createElement('span');
    message.textContent = label;
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'btn btn-outline btn-sm';
    button.textContent = 'Geri al';
    bar.append(message, button);
    const toast = toastStack.add(bar, 60000),
        mine = (lastUndo = { bar, button, toast });
    const dismiss = () => {
        toast.remove();
        if (lastUndo === mine) lastUndo = null;
    };
    button.addEventListener('click', async () => {
        if (afterDays(() => button.click())) return;
        if (saving) {
            message.textContent = 'Önce açık değişiklikleri bitir.';
            return;
        }
        const done = busyButton(button, 'Geri alınıyor');
        try {
            const undone = await api('/api/booking/undo', { token });
            dismiss();
            if (await syncPeople(undone.people).catch(() => false)) {
                showToast('Geri alındı.');
                return;
            }
            await refreshAfterChange('Geri alındı.', null, undone);
        } catch (err) {
            done();
            message.textContent = err.message;
        }
    });
}

document.addEventListener('DOMContentLoaded', () => {
    function bindPopup(anchorId, popupId) {
        const anchor = byId(anchorId),
            popup = byId(popupId);
        if (!anchor || !popup) return;
        anchor.setAttribute('aria-haspopup', 'dialog');
        anchor.setAttribute('aria-expanded', 'false');
        const opened = () => anchor.getAttribute('aria-expanded') === 'true';
        const close = (focus = false) => {
            popup.style.display = 'none';
            anchor.setAttribute('aria-expanded', 'false');
            if (focus) anchor.focus({ preventScroll: true });
        };
        anchor.addEventListener('click', () => {
            if (opened()) {
                close(true);
                return;
            }
            closeAssign();
            closeCellPopup();
            positionCellPopup(popup, anchor);
            anchor.setAttribute('aria-expanded', 'true');
            popup.querySelector('input:not([type=checkbox]), select')?.focus({ preventScroll: true });
        });
        popup.querySelector('[data-close]').addEventListener('click', () => close(true));
        document.addEventListener('pointerdown', (event) => {
            if (opened() && !popup.contains(event.target) && !anchor.contains(event.target)) close();
        });
        document.addEventListener('keydown', (event) => {
            if (opened() && event.key === 'Escape') close(true);
        });
        if (typeof ResizeObserver !== 'undefined')
            new ResizeObserver(() => {
                if (opened()) positionCellPopup(popup, anchor);
            }).observe(popup);
    }
    bindPopup('profile-edit', 'profile-popup');
    const ownLimits = (value) => {
        for (const field of document.querySelectorAll('[data-own-limit]')) field.value = value;
    };
    byId('own-limits-all')?.addEventListener('input', (event) => {
        if (event.target.checkValidity()) ownLimits(event.target.value);
    });
    byId('own-limits-clear')?.addEventListener('click', () => {
        byId('own-limits-all').value = '';
        ownLimits('');
    });
    byId('profile-form')?.addEventListener('submit', async (event) => {
        event.preventDefault();
        const form = event.currentTarget,
            data = new FormData(form),
            payload = Object.fromEntries(data);
        const button = form.querySelector('button[type=submit]'),
            status = form.querySelector('[role=status]');
        if (button.disabled) return;
        const loose = typeof unpickedPerson === 'function' && unpickedPerson(form);
        if (loose) {
            status.textContent = loose;
            return;
        }
        payload.units = data.getAll('units');
        delete payload.skills;
        if (form.querySelector('[data-skills]')) payload.skills = data.getAll('skills');
        const own = [...form.querySelectorAll('[data-own-limit]')];
        if (own.length) payload.own_limits = own.map((field) => field.value);
        button.disabled = true;
        try {
            await api(form.dataset.url, payload);
            rememberExpandedDays();
            refreshGrid();
        } catch (err) {
            status.textContent = err.message;
        } finally {
            button.disabled = false;
        }
    });
});
