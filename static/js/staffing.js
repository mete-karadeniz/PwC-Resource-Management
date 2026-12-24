document.addEventListener('DOMContentLoaded', () => {
    const table = document.querySelector('.staff-table[data-engagement]'), banner = byId('find-demand');
    let busy = false;
    table?.addEventListener('click', async event => {
        const button = event.target.closest('[data-assign]');
        if (!button || busy) return;
        const row = button.closest('tr'), info = table.dataset;
        const payload = {person_id:Number(row.dataset.person), engagement_id:Number(info.engagement), start:info.start, weeks:Number(info.weeks),
            hours:Number(info.hours), booking_type:info.type, ...(banner ? {demand_id:Number(banner.dataset.demand)} : {})};
        busy = true; button.disabled = true;
        try {
            let result;
            try { result = await api('/api/staffing/assign', payload); }
            catch (error) {
                if (!error.over || !confirm(error.message + ' Yine de atansın mı?')) throw error;
                result = await api('/api/staffing/assign', {...payload, allow_over:true});
            }
            const done = document.createElement('span'); done.className = 'badge badge-success'; done.textContent = 'Atandı';
            button.replaceWith(done);
            showBookingUndo(result.undo_token, `${result.name}, ${result.engagement} işine atandı.`);
            if (result.remaining !== null) {
                byId('find-remaining').textContent = result.remaining;
                if (!result.remaining) table.querySelectorAll('[data-assign]').forEach(other => { other.disabled = true; other.title = 'Talep doldu'; });
            }
        } catch (error) { button.disabled = false; if (!error.over) showToast(error.message, 5000); }
        finally { busy = false; }
    });
});
