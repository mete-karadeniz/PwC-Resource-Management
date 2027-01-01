// The icon of the workspace: a file is sent as soon as it is chosen, and the page shows the result.
document.querySelectorAll('[data-icon-theme]').forEach((tile) => {
    const input = tile.querySelector('input[type=file]'),
        address = `${appRoot}/api/settings/icon/${tile.dataset.iconTheme}`;
    async function send(options) {
        tile.setAttribute('aria-busy', 'true');
        try {
            const response = await fetch(address, options),
                data = await response.json().catch(() => ({}));
            if (!response.ok || !data.success) throw new Error(data.error || 'İkon kaydedilemedi. Tekrar dene.');
            location.reload();
        } catch (error) {
            tile.removeAttribute('aria-busy');
            input.value = '';
            showToast(error.message, 5000);
        }
    }
    tile.querySelector('[data-icon-pick]').addEventListener('click', () => input.click());
    tile.querySelector('[data-icon-remove]')?.addEventListener('click', () => send({ method: 'DELETE' }));
    input.addEventListener('change', () => {
        if (!input.files.length) return;
        if (input.files[0].size > 1024 * 1024) {
            input.value = '';
            showToast('İkon en fazla 1 MB olmalı.', 5000);
            return;
        }
        const body = new FormData();
        body.append('file', input.files[0]);
        send({ method: 'POST', body });
    });
});
