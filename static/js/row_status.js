// The Status column of a Hub group: one status per engagement, from the list in the setup of the group.
document.addEventListener('DOMContentLoaded', () => {
    const source = byId('status-options');
    if (!source) return;
    const options = JSON.parse(source.textContent),
        menu = byId('status-menu');
    let anchor = null;
    // The same engagement can be on screen more than once: in several subhubs and in the month or year view.
    const twins = (key) => document.querySelectorAll(`button.row-status[data-status="${CSS.escape(key)}"]`);
    function show(key, item) {
        for (const button of twins(key)) {
            button.textContent = item?.name || 'Seç';
            button.dataset.value = item?.id || '';
            button.classList.toggle('row-status-none', !item);
            button.style.setProperty('--c', item?.color || 'var(--border-color)');
            button.closest('.col-status').dataset.exportText = item?.name || '';
        }
    }
    const find = (id) => options.find((item) => String(item.id) === String(id));
    async function choose(button, id) {
        const eid = button.dataset.status,
            before = find(button.dataset.value);
        show(eid, find(id));
        try {
            await api(`/api/status/${eid}`, { status_id: id ? Number(id) : null });
            window.refreshStatusFilter?.();
        } catch (err) {
            show(eid, before);
            showToast(err.message, 5000);
        }
    }

    function close(focus = false) {
        if (!anchor) return;
        menu.style.display = 'none';
        anchor.removeAttribute('aria-expanded');
        if (focus) anchor.focus({ preventScroll: true });
        anchor = null;
    }
    function open(button) {
        closeCellPopup();
        closeAssign();
        close();
        const now = button.dataset.value;
        const option = (text, value, color) => {
            const node = document.createElement('button');
            node.type = 'button';
            node.className = 'status-option';
            node.setAttribute('role', 'menuitem');
            node.dataset.choose = value;
            const dot = document.createElement('i');
            if (color) dot.style.background = color;
            node.append(dot, text);
            if (value === now) node.setAttribute('aria-current', 'true');
            return node;
        };
        const setup = Object.assign(document.createElement(menu.dataset.setup ? 'a' : 'p'), {
            className: 'status-option status-setup',
            textContent: menu.dataset.setup
                ? options.length
                    ? 'Listeyi Kurulum’da düzenle'
                    : 'Kurulum’da status ekle'
                : 'Grup yöneticisi henüz status eklemedi.',
        });
        if (menu.dataset.setup) {
            setup.href = menu.dataset.setup;
            setup.setAttribute('role', 'menuitem');
        } else setup.tabIndex = -1;
        menu.replaceChildren(
            ...options.map((item) => option(item.name, String(item.id), item.color)),
            ...(now ? [option('Boş bırak', '')] : []),
            ...(menu.dataset.setup || !options.length ? [setup] : []),
        );
        anchor = button;
        button.setAttribute('aria-expanded', 'true');
        positionCellPopup(menu, button);
        menu.firstElementChild.focus({ preventScroll: true });
    }
    document.addEventListener('click', (event) => {
        const button = event.target.closest?.('button.row-status');
        if (button) {
            if (anchor === button) close(true);
            else open(button);
            return;
        }
        const option = event.target.closest?.('[data-choose]');
        if (!option || !anchor) return;
        const from = anchor,
            value = option.dataset.choose;
        close(true);
        choose(from, value);
    });
    document.addEventListener('pointerdown', (event) => {
        if (anchor && !menu.contains(event.target) && !anchor.contains(event.target)) close();
    });
    document.addEventListener(
        'scroll',
        (event) => {
            if (anchor && event.target !== menu) close();
        },
        true,
    );
    menu.addEventListener('keydown', (event) => {
        const all = [...menu.children],
            step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
        if (step) {
            event.preventDefault();
            all[(all.indexOf(document.activeElement) + step + all.length) % all.length].focus();
        }
        if (event.key === 'Escape' || event.key === 'Tab') {
            event.preventDefault();
            event.stopPropagation();
            close(true);
        }
    });
});
