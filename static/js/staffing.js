document.addEventListener('DOMContentLoaded', () => {
    let busy = false;
    document.addEventListener('click', async (event) => {
        const button = event.target.closest('[data-assign]'),
            table = button?.closest('.staff-table[data-engagement]');
        if (!table || busy) return;
        const row = button.closest('tr'),
            info = table.dataset,
            banner = byId('find-demand');
        const payload = {
            person_id: Number(row.dataset.person),
            engagement_id: Number(info.engagement),
            start: info.start,
            weeks: Number(info.weeks),
            hours: Number(info.hours),
            booking_type: info.type,
            ...(banner ? { demand_id: Number(banner.dataset.demand) } : {}),
        };
        busy = true;
        button.disabled = true;
        try {
            let result;
            try {
                result = await api('/api/staffing/assign', payload);
            } catch (error) {
                if (!error.over || !(await askConfirm(error.message + ' Yine de atansın mı?', { ok: 'Yine de ata' })))
                    throw error;
                result = await api('/api/staffing/assign', { ...payload, allow_over: true });
            }
            const done = document.createElement('span');
            done.className = 'badge badge-success';
            done.textContent = 'Atandı';
            button.replaceWith(done);
            showBookingUndo(
                result.undo_token,
                `${result.name}, ${result.engagement} işine atandı.${result.shortened ? ' Resmi tatil olan haftalara kapasite kadar saat yazıldı.' : ''}`,
            );
            if (result.remaining !== null) {
                byId('find-remaining').textContent = result.remaining;
                if (!result.remaining)
                    table.querySelectorAll('[data-assign]').forEach((other) => {
                        other.disabled = true;
                        other.title = 'Talep doldu';
                    });
            }
        } catch (error) {
            button.disabled = false;
            if (!error.over) showToast(error.message, 5000);
        } finally {
            busy = false;
        }
    });
});
