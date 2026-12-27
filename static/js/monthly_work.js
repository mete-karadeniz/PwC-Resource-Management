document.getElementById('monthly-work-form')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.currentTarget,
        button = form.querySelector('button'),
        status = form.querySelector('[role=status]');
    if (button.disabled) return;
    const hours = [...form.querySelectorAll('input')].map((field) => (field.value === '' ? null : Number(field.value)));
    button.disabled = true;
    status.textContent = '';
    try {
        await api(form.dataset.url, { year: Number(form.dataset.year), hours });
        form.dispatchEvent(new Event('month-saved'));
        showToast(`${form.dataset.year} aylık saatleri kaydedildi.`);
    } catch (err) {
        status.textContent = err.message;
        button.disabled = false;
    }
});
