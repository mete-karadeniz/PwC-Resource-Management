// Settings: the optional parts of the app, and the list of skills.
(() => {
    const form = document.getElementById('feature-form'),
        skills = document.getElementById('skills');
    form.addEventListener('change', async () => {
        const status = form.querySelector('[role=status]');
        status.textContent = '';
        try {
            await api('/api/features', { on: [...form.querySelectorAll('[name=on]:checked')].map((box) => box.value) });
            showToast('Ek özellikler kaydedildi.');
            location.hash = 'features';
            location.reload();
        } catch (err) {
            status.textContent = err.message;
        }
    });
    document.getElementById('warning-form').addEventListener('submit', async (event) => {
        event.preventDefault();
        const rules = event.currentTarget,
            status = rules.querySelector('[role=status]');
        status.textContent = '';
        try {
            await api(
                '/api/warning-rules',
                Object.fromEntries(
                    [...rules.querySelectorAll('input')].map((field) => [field.name, Number(field.value)]),
                ),
            );
            showToast('Uyarı eşikleri kaydedildi.');
        } catch (err) {
            status.textContent = err.message;
        }
    });
    if (!skills) return;
    const reload = () => {
            location.hash = 'skills';
            location.reload();
        },
        add = document.getElementById('skill-form');
    add.addEventListener('submit', async (event) => {
        event.preventDefault();
        const status = add.querySelector('[role=status]');
        status.textContent = '';
        try {
            await api('/api/skill', { name: add.elements.name.value });
            reload();
        } catch (err) {
            status.textContent = err.message;
        }
    });
    skills.addEventListener('change', async (event) => {
        const field = event.target.closest('.skill-name');
        if (!field) return;
        try {
            await api('/api/skill/' + field.closest('[data-sort-id]').dataset.sortId, { name: field.value });
            field.defaultValue = field.value;
            showToast('Yetkinliğin adı değişti.');
        } catch (err) {
            field.value = field.defaultValue;
            showToast(err.message, 5000);
        }
    });
    skills.addEventListener('click', async (event) => {
        const button = event.target.closest('[data-skill-delete]');
        if (!button) return;
        try {
            const response = await fetch('/api/skill/' + button.dataset.skillDelete, { method: 'DELETE' });
            if (!response.ok) throw new Error('Silinemedi. Sayfayı yenileyip tekrar dene.');
            reload();
        } catch (err) {
            showToast(err.message, 5000);
        }
    });
})();
