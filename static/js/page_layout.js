// Plan tables fill the window, and their identity columns can be resized.
(() => {
    const COLUMNS = {
        'col-engagement-single': ['--col-engagement-solo', 220],
        'col-person-single': ['--col-person-solo', 150],
        'col-title-single': ['--col-title-solo', 132],
        'col-engagement': ['--sticky-eng-w', 180],
        'col-person': ['--sticky-person-w', 130],
        'col-title': ['--sticky-title-w', 128],
        'col-status': ['--sticky-status-w', 118],
        'col-task': ['--col-task-w', 190],
        'col-people': ['--col-people-w', 150],
        'col-budget': ['--col-budget-w', 84, 56],
        'col-note': ['--col-note-w', 48, 40],
        'jobly-person': ['--col-jobly-person', 170],
    };
    for (const name of window.planColumns?.names || []) COLUMNS['col-x-' + name] = ['--col-x-' + name, 120];
    const MIN = 80,
        MAX = 600,
        KEY = 'planner.columns',
        root = document.documentElement;
    const zoomOf = (el) => (el.offsetWidth ? el.getBoundingClientRect().width / el.offsetWidth : 1);
    const columnOf = (th) => COLUMNS[Object.keys(COLUMNS).find((name) => th.classList.contains(name))];
    const markNarrow = () =>
        root.classList.toggle(
            'cols-narrow',
            Object.values(COLUMNS).some(([name, width]) => parseFloat(root.style.getPropertyValue(name)) < width),
        );
    function save(change) {
        let widths = {};
        try {
            widths = JSON.parse(localStorage.getItem(KEY)) || {};
        } catch (_) {}
        for (const [name, width] of Object.entries(change)) {
            if (width === null) {
                delete widths[name];
                root.style.removeProperty(name);
            } else {
                widths[name] = width;
                root.style.setProperty(name, width + 'px');
            }
        }
        try {
            localStorage.setItem(KEY, JSON.stringify(widths));
        } catch (_) {}
        markNarrow();
        requestAnimationFrame(fit);
    }
    function setWidth(th, width) {
        const value = Math.round(Math.max(columnOf(th)[2] || MIN, Math.min(MAX, width)));
        save({ [columnOf(th)[0]]: value });
        th.querySelector('.col-resizer')?.setAttribute('aria-valuenow', value);
    }

    window.addColumnTools = (table) => {
        window.planColumns?.decorate(table);
        for (const th of table.querySelectorAll('thead th')) {
            const column = columnOf(th);
            if (!column) continue;
            const label = (th.querySelector('.col-sort') || th).textContent.trim();
            if (!th.querySelector('.col-resizer')) {
                const grip = document.createElement('span');
                grip.className = 'col-resizer';
                grip.tabIndex = 0;
                grip.setAttribute('role', 'separator');
                grip.setAttribute('aria-orientation', 'vertical');
                grip.setAttribute('aria-label', label + ' sütununun genişliği');
                grip.title = 'Genişletmek için sürükle · çift tıkla sıfırla';
                grip.setAttribute('aria-valuemin', column[2] || MIN);
                grip.setAttribute('aria-valuemax', MAX);
                grip.setAttribute('aria-valuenow', th.offsetWidth || column[1]);
                th.append(grip);
            }
        }
        // The button stands in the last of these columns, also after one was added.
        const last =
            [...table.querySelectorAll('thead .col-extra')].at(-1) ||
            table.querySelector('thead :is(.col-title, .col-title-single)');
        if (!window.planColumns || !last) return;
        let plus = table.querySelector('thead .col-add');
        if (!plus) {
            plus = document.createElement('button');
            plus.type = 'button';
            plus.className = 'col-add';
            plus.textContent = '+';
            plus.title = 'Sütun ekle veya kaldır';
            plus.setAttribute('aria-label', 'Sütun ekle veya kaldır');
            plus.setAttribute('aria-haspopup', 'dialog');
        }
        if (plus.parentElement !== last) last.append(plus);
    };

    // Moving only a guide line keeps dragging smooth on very large plans; the table is laid out once, on release.
    document.addEventListener('pointerdown', (event) => {
        const grip = event.target.closest?.('.col-resizer');
        if (!grip || event.button !== 0) return;
        event.preventDefault();
        event.stopPropagation();
        const th = grip.closest('th'),
            zoom = zoomOf(th),
            box = th.closest('.gantt-table-container').getBoundingClientRect();
        const start = th.offsetWidth,
            left = th.getBoundingClientRect().left,
            line = document.createElement('div');
        let width = start;
        line.className = 'col-guide';
        line.style.top = box.top / zoom + 'px';
        line.style.height = box.height / zoom + 'px';
        const place = () => {
            line.style.left = left / zoom + width + 'px';
        };
        place();
        document.body.append(line);
        document.body.classList.add('col-resizing');
        grip.setPointerCapture(event.pointerId);
        const least = columnOf(th)[2] || MIN,
            move = (e) => {
                width = Math.max(least, Math.min(MAX, start + (e.clientX - event.clientX) / zoom));
                place();
            };
        const stop = (e) => {
            grip.removeEventListener('pointermove', move);
            grip.removeEventListener('pointerup', stop);
            grip.removeEventListener('pointercancel', stop);
            line.remove();
            document.body.classList.remove('col-resizing');
            if (e.type === 'pointerup' && Math.round(width) !== start) setWidth(th, width);
        };
        grip.addEventListener('pointermove', move);
        grip.addEventListener('pointerup', stop);
        grip.addEventListener('pointercancel', stop);
    });
    document.addEventListener('dblclick', (event) => {
        const th = event.target.closest?.('.col-resizer')?.closest('th');
        if (th) save({ [columnOf(th)[0]]: null });
    });
    document.addEventListener('keydown', (event) => {
        const grip = event.target.closest?.('.col-resizer');
        if (!grip || !['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
        event.preventDefault();
        const th = grip.closest('th');
        setWidth(th, th.offsetWidth + (event.key === 'ArrowRight' ? 10 : -10));
    });

    // Which columns there are is in plan_columns.js.
    let popup = null,
        anchor = null;
    const closeColumns = () => {
        if (popup) popup.style.display = 'none';
        anchor = null;
    };
    function openColumns(button) {
        if (!popup) {
            popup = document.createElement('div');
            popup.className = 'cell-popup planner-settings-popup';
            popup.id = 'column-popup';
            popup.setAttribute('role', 'dialog');
            popup.setAttribute('aria-label', 'Sütunlar');
            popup.innerHTML =
                '<div class="cell-popup-header"><span>Sütunlar</span><button type="button" class="cell-popup-close" data-close aria-label="Kapat">&times;</button></div>' +
                '<div class="cell-popup-body"><div data-columns></div>' +
                '<div class="cell-popup-actions"><button type="button" class="btn btn-outline btn-sm" data-reset>Sütun genişliklerini sıfırla</button></div></div>';
            document.body.append(popup);
            popup.querySelector('[data-close]').addEventListener('click', () => {
                const back = anchor;
                closeColumns();
                back?.focus({ preventScroll: true });
            });
            popup.querySelector('[data-reset]').addEventListener('click', () => {
                save(Object.fromEntries(Object.values(COLUMNS).map(([name]) => [name, null])));
                closeColumns();
            });
        }
        if (anchor === button) {
            closeColumns();
            return;
        }
        // Adding or removing a column moves the button, and the window goes with it.
        const draw = () => {
            window.planColumns.fill(popup.querySelector('[data-columns]'), () => {
                draw();
                anchor = table.querySelector('thead .col-add');
                positionCellPopup(popup, anchor);
                popup.querySelector('[data-close]').focus({ preventScroll: true });
            });
        };
        const table = button.closest('table');
        draw();
        closeAssign();
        closeCellPopup();
        anchor = button;
        positionCellPopup(popup, button);
        popup.querySelector('[data-close]').focus({ preventScroll: true });
    }
    document.addEventListener('click', (event) => {
        const plus = event.target.closest?.('.col-add');
        if (plus) openColumns(plus);
    });
    document.addEventListener('pointerdown', (event) => {
        if (anchor && !popup.contains(event.target) && !anchor.contains(event.target)) closeColumns();
    });
    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape' && anchor) {
            const back = anchor;
            closeColumns();
            back.focus({ preventScroll: true });
        }
    });

    // One table fills the rest of the window. With several, each fills it but leaves the next heading in view to scroll
    // the page from.
    function fit() {
        const boxes = [...document.querySelectorAll('.gantt-table-container')].filter(
            (box) => box.getClientRects().length,
        );
        if (!boxes.length) return;
        const zoom = zoomOf(boxes[0]),
            page = innerHeight / zoom,
            bar = document.querySelector('.top-bar').offsetHeight;
        boxes.forEach((box, i) => {
            const top = (box.getBoundingClientRect().top + scrollY) / zoom,
                header = box.closest('.category-section')?.querySelector('.category-header');
            const start = i ? bar + (header?.offsetHeight || 0) + 8 : top;
            const below = i < boxes.length - 1 ? 84 : boxes.length > 1 ? 30 : 22 + (header ? 28 : 0);
            const height = Math.max(300, Math.floor(page - start - below)) + 'px';
            if (box.style.maxHeight !== height) box.style.maxHeight = height;
            const head = box.querySelector('thead');
            if (head) box.style.setProperty('--thead-h', head.offsetHeight + 'px'); // Engagement names stop below the headings.
        });
    }
    window.fitPlanTables = fit;
    document.addEventListener('DOMContentLoaded', () => {
        document.querySelectorAll('.gantt-table').forEach(window.addColumnTools);
        markNarrow();
        fit();
        window.addEventListener('resize', fit);
        const watch = new ResizeObserver(() => requestAnimationFrame(fit));
        document
            .querySelectorAll('.content-area, .gantt-controls, .gantt-table thead')
            .forEach((el) => watch.observe(el));
        document.getElementById('interface-scale-apply')?.addEventListener('click', fit);
    });
})();
