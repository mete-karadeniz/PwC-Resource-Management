// The list of scenarios, and choosing which changes go to the real plan.
document.addEventListener('DOMContentLoaded', () => {
    const form = byId('scenario-form'),
        apply = byId('scenario-apply');
    if (form) {
        const status = form.querySelector('[role=status]'),
            draft = byId('scenario-draft'),
            buttons = [...form.querySelectorAll('button')],
            idle = draft?.disabled;
        async function create(asDraft) {
            status.textContent = '';
            buttons.forEach((b) => {
                b.disabled = true;
            });
            showPageWait(asDraft ? 'Taslak plan hazırlanıyor…' : 'Plan kopyalanıyor…');
            try {
                const { url } = await api('/api/scenarios', {
                    name: form.elements.name.value.trim() || (asDraft ? 'Taslak plan' : ''),
                    draft: asDraft,
                });
                location.assign(url);
            } catch (err) {
                hidePageWait();
                status.textContent = err.message;
                buttons.forEach((b) => {
                    b.disabled = b === draft && idle;
                });
            }
        }
        form.addEventListener('submit', (event) => {
            event.preventDefault();
            create(false);
        });
        draft?.addEventListener('click', () => create(true));
        document.addEventListener('click', async (event) => {
            const button = event.target.closest('[data-delete-scenario]');
            if (!button) return;
            const card = button.closest('[data-scenario]');
            button.disabled = true;
            try {
                const response = await fetch('/api/scenario/' + card.dataset.scenario, { method: 'DELETE' });
                if (!response.ok) throw new Error('Silinemedi. Sayfayı yenileyip tekrar dene.');
                card.remove();
                showToast('Senaryo silindi.');
            } catch (err) {
                button.disabled = false;
                showToast(err.message, 5000);
            }
        });
    }
    if (!apply) return;
    const boxes = [...apply.querySelectorAll('[name=row]')],
        all = byId('scenario-all'),
        submit = apply.querySelector('[type=submit]'),
        status = apply.querySelector('[role=status]');
    function paint() {
        const count = boxes.filter((box) => box.checked).length;
        submit.textContent = count ? `${count} değişikliği plana uygula` : 'Değişiklik seç';
        submit.disabled = !count;
        all.checked = count === boxes.length;
        all.indeterminate = count > 0 && count < boxes.length;
    }
    all.addEventListener('change', () => {
        boxes.forEach((box) => {
            box.checked = all.checked;
        });
        paint();
    });
    apply.addEventListener('change', (event) => {
        if (event.target !== all) paint();
    });
    paint();
    apply.addEventListener('submit', async (event) => {
        event.preventDefault();
        const chosen = boxes.filter((box) => box.checked);
        if (
            !chosen.length ||
            !(await askConfirm(`${chosen.length} değişiklik gerçek plana yazılacak. Devam edilsin mi?`, {
                ok: 'Plana uygula',
            }))
        )
            return;
        submit.disabled = true;
        status.textContent = '';
        try {
            const result = await api(`/api/scenario/${apply.dataset.id}/apply`, {
                rows: Object.fromEntries(chosen.map((box) => [box.value, box.dataset.now])),
            });
            chosen.forEach((box) => {
                box.closest('tr').remove();
                boxes.splice(boxes.indexOf(box), 1);
            });
            paint();
            showBookingUndo(result.undo_token, `${result.done} değişiklik plana uygulandı.`);
            if (!boxes.length) {
                apply.querySelector('.util-table-card')?.remove();
                submit.remove();
                status.textContent = 'Hepsi plana uygulandı.';
            }
        } catch (err) {
            status.textContent = err.message;
            paint();
        }
    });
});
