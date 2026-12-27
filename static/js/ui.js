// Page-wide touches: the wait between pages, our own confirmation window and the Ctrl+K search.
(() => {
    let card = null,
        outline = null,
        timer = 0;
    const forget = () => {
        try {
            sessionStorage.removeItem('planner.pageWait');
        } catch (_) {}
    };
    forget();
    window.hidePageWait = () => {
        clearTimeout(timer);
        document.body.classList.remove('page-leaving');
        card?.remove();
        card = null;
        outline?.remove();
        outline = null;
    };
    window.showPageWait = (label = 'Sayfa açılıyor…', kind = '') => {
        if (dailyDirty.size) return; // The browser is about to ask about unsaved hours.
        hidePageWait();
        card = document.createElement('div');
        card.className = 'wait-card';
        card.setAttribute('role', 'status');
        try {
            sessionStorage.setItem('planner.pageWait', JSON.stringify({ label, at: Date.now() }));
        } catch (_) {} // The next page goes on with it.
        const ring = document.createElement('i');
        ring.setAttribute('aria-hidden', 'true');
        ring.style.animationDelay = -(Date.now() % 800) + 'ms';
        card.append(ring, label);
        document.body.append(card);
        document.body.classList.add('page-leaving');
        if (kind) {
            outline = pageSkeleton.make(kind);
            outline.classList.add('sk-entering');
            document.body.append(outline);
        }
        timer = setTimeout(hidePageWait, 30000);
    };
    window.addEventListener('pageshow', (event) => {
        if (event.persisted) {
            forget();
            hidePageWait();
        }
    });
    document.addEventListener('click', (event) => {
        const link = event.target.closest?.('a[href]');
        if (
            !link ||
            event.button ||
            event.ctrlKey ||
            event.metaKey ||
            event.shiftKey ||
            event.altKey ||
            link.target ||
            link.hasAttribute('download')
        )
            return;
        const url = new URL(link.href, location.href);
        if (
            url.origin !== location.origin ||
            !/^http/.test(url.protocol) ||
            /^\/static\/|\/template$/.test(url.pathname) ||
            (url.pathname === location.pathname && url.search === location.search && url.hash)
        )
            return;
        const name = (link.querySelector('span')?.textContent || link.textContent).replace(/\s+/g, ' ').trim();
        // Other handlers may still turn this click into something else.
        setTimeout(() => {
            if (!event.defaultPrevented) {
                const leaving = link.matches('.sidebar-logout');
                showPageWait(
                    leaving ? 'Çıkış yapılıyor…' : name && name.length <= 45 ? `${name} açılıyor…` : undefined,
                    leaving ? '' : pageSkeleton.kind(url.pathname),
                );
            }
        });
    });
    document.addEventListener('submit', (event) => {
        const form = event.target;
        setTimeout(() => {
            if (!event.defaultPrevented && !form.target && form.method !== 'dialog') showPageWait('Yükleniyor…');
        });
    });

    window.askConfirm = (message, { ok = 'Devam et', cancel = 'Vazgeç', danger = false } = {}) =>
        new Promise((resolve) => {
            const dialog = document.createElement('dialog'),
                text = document.createElement('p'),
                actions = document.createElement('div');
            dialog.className = 'confirm-dialog';
            text.textContent = message;
            text.id = 'confirm-text';
            dialog.setAttribute('aria-labelledby', 'confirm-text');
            actions.className = 'cell-popup-actions';
            const button = (label, value, cls) => {
                const node = document.createElement('button');
                node.type = 'button';
                node.className = 'btn ' + cls;
                node.textContent = label;
                node.addEventListener('click', () => finish(value));
                actions.append(node);
                return node;
            };
            // Answers at once; the close event is only for Escape, because browsers hold it back while the page is not
            // drawn.
            const finish = (value) => {
                if (dialog.open) dialog.close();
                dialog.remove();
                resolve(value === 'yes');
            };
            const no = button(cancel, '', 'btn-outline'),
                yes = button(ok, 'yes', danger ? 'btn-danger' : 'btn-primary');
            dialog.append(text, actions);
            document.body.append(dialog);
            dialog.addEventListener('click', (event) => {
                if (event.target === dialog) finish('');
            });
            dialog.addEventListener('close', () => finish(''));
            dialog.showModal();
            (danger ? no : yes).focus();
        });

    document.addEventListener('submit', async (event) => {
        const form = event.target;
        if (form.id !== 'password-form') return;
        event.preventDefault();
        const { old, new: next, again } = form.elements,
            status = form.querySelector('[role=status]'),
            button = form.querySelector('[type=submit]');
        if (next.value !== again.value) {
            status.textContent = 'Yeni şifreler aynı değil.';
            return;
        }
        button.disabled = true;
        status.textContent = '';
        try {
            await api('/api/password', { old: old.value, new: next.value });
            form.reset();
            form.closest('details').open = false;
            showToast('Şifren değişti.');
        } catch (err) {
            status.textContent = err.message;
        } finally {
            button.disabled = false;
        }
    });
    document.addEventListener('DOMContentLoaded', () => {
        const palette = byId('quick-palette'),
            input = byId('quick-search'),
            results = byId('quick-results');
        if (!palette) return;
        const fold = (text) =>
            text
                .replace(/[ıIİ]/g, 'i')
                .toLocaleLowerCase('tr-TR')
                .normalize('NFKD')
                .replace(/[\u0300-\u036f]/g, '');
        let options = [],
            active = 0,
            token = 0,
            wait = 0;
        function mark(index) {
            if (!options.length) return;
            active = (index + options.length) % options.length;
            options.forEach((node, i) => {
                node.classList.toggle('active', i === active);
                node.setAttribute('aria-selected', String(i === active));
            });
            input.setAttribute('aria-activedescendant', options[active].id);
            options[active].scrollIntoView({ block: 'nearest' });
        }
        function render(groups) {
            results.replaceChildren();
            options = [];
            for (const [title, icon, rows] of groups) {
                if (!rows.length) continue;
                const head = document.createElement('div');
                head.className = 'palette-group';
                head.textContent = title;
                results.append(head);
                for (const row of rows) {
                    const link = document.createElement('a'),
                        mark = document.createElement('i'),
                        name = document.createElement('span'),
                        detail = document.createElement('small');
                    link.href = row.url;
                    link.id = 'quick-option-' + options.length;
                    link.setAttribute('role', 'option');
                    link.tabIndex = -1;
                    mark.className = row.icon || icon;
                    mark.setAttribute('aria-hidden', 'true');
                    name.textContent = row.name;
                    detail.textContent = row.detail || '';
                    link.append(mark, name, detail);
                    results.append(link);
                    options.push(link);
                }
            }
            if (!options.length) {
                const none = document.createElement('p');
                none.textContent = 'Sonuç yok. Yazımı kontrol et veya daha kısa ara.';
                results.append(none);
            }
            input.removeAttribute('aria-activedescendant');
            active = 0;
            mark(0);
        }
        const pages = (query) =>
            [...document.querySelectorAll('.sidebar-nav a')]
                .map((link) => ({
                    name: link.querySelector('span').textContent.trim(),
                    url: link.href,
                    icon: link.querySelector('i').className,
                }))
                .filter((page) => fold(page.name).includes(fold(query)));
        async function update() {
            const query = input.value.trim(),
                mine = ++token;
            if (!query) {
                render([['Sayfalar', '', pages('')]]);
                return;
            }
            try {
                const data = await api(palette.dataset.url + '?' + new URLSearchParams({ q: query }));
                if (mine !== token) return;
                const all = {
                    name: `“${query}” için bütün sonuçlar`,
                    url: palette.dataset.search + '?' + new URLSearchParams({ q: query }),
                };
                const found = data.people.length || data.engagements.length;
                render([
                    ['Sayfalar', '', pages(query)],
                    ['Kişiler', 'fas fa-user', data.people],
                    ['Engagement’lar', 'fas fa-briefcase', data.engagements],
                    ['Arama', 'fas fa-search', found ? [all] : []],
                ]);
            } catch (error) {
                if (mine === token) results.textContent = error.message;
            }
        }
        function open() {
            if (palette.open) return;
            closeAssign();
            closeCellPopup();
            input.value = '';
            palette.showModal();
            update();
            input.focus();
        }
        byId('quick-search-toggle').addEventListener('click', open);
        document.addEventListener('keydown', (event) => {
            if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
                event.preventDefault();
                open();
            }
        });
        input.addEventListener('input', () => {
            clearTimeout(wait);
            wait = setTimeout(update, 90);
        });
        input.addEventListener('keydown', (event) => {
            if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
                event.preventDefault();
                mark(active + (event.key === 'ArrowDown' ? 1 : -1));
            }
            if (event.key === 'Enter') {
                event.preventDefault();
                options[active]?.click();
            }
        });
        results.addEventListener('pointermove', (event) => {
            const index = options.indexOf(event.target.closest('a'));
            if (index >= 0 && index !== active) mark(index);
        });
        palette.addEventListener('click', (event) => {
            if (event.target === palette) palette.close();
            else if (event.target.closest('a') && !event.ctrlKey && !event.metaKey) palette.close();
        });
    });
})();

// Delete buttons work by holding: <button data-hold="what happens" data-hold-ms="1100">. The normal click handler runs
// when the hold completes.
(() => {
    let active = null,
        allowed = null,
        pressed = -Infinity;
    const holdable = (target) => target.closest?.('[data-hold]:not(:disabled)');
    function begin(button) {
        cancel();
        pressed = performance.now();
        const time = Number(button.dataset.holdMs) || 1000;
        button.style.setProperty('--hold', time + 'ms');
        button.classList.add('holding');
        active = {
            button,
            timer: setTimeout(() => {
                cancel();
                allowed = button;
                button.classList.add('held');
                setTimeout(() => button.classList.remove('held'), 300);
                button.click();
                allowed = null;
            }, time),
        };
    }
    function cancel(hint) {
        if (!active) return;
        const { button, timer } = active;
        active = null;
        clearTimeout(timer);
        button.classList.remove('holding');
        if (hint) showToast('Silmek için basılı tut. ' + button.dataset.hold, 4500);
    }
    document.addEventListener(
        'pointerdown',
        (event) => {
            const button = holdable(event.target);
            if (button && event.button === 0) begin(button);
        },
        true,
    );
    document.addEventListener('pointerup', () => cancel(true), true);
    document.addEventListener('pointercancel', () => cancel(), true);
    document.addEventListener(
        'pointerout',
        (event) => {
            if (active && !active.button.contains(event.relatedTarget) && active.button.contains(event.target))
                cancel();
        },
        true,
    );
    document.addEventListener(
        'keydown',
        (event) => {
            const button = holdable(event.target);
            if (button && [' ', 'Enter'].includes(event.key)) {
                event.preventDefault();
                if (!event.repeat) begin(button);
            }
        },
        true,
    );
    document.addEventListener(
        'keyup',
        (event) => {
            if ([' ', 'Enter'].includes(event.key)) cancel(true);
        },
        true,
    );
    window.addEventListener('blur', () => cancel());
    document.addEventListener(
        'contextmenu',
        (event) => {
            if (active && holdable(event.target)) event.preventDefault();
        },
        true,
    );
    // Ordinary clicks never delete. A click without any press comes from assistive technology and gets a question
    // instead.
    document.addEventListener(
        'click',
        (event) => {
            const button = holdable(event.target);
            if (!button || allowed === button) return;
            event.preventDefault();
            event.stopImmediatePropagation();
            if (event.detail === 0 && performance.now() - pressed > 1500)
                askConfirm(button.dataset.hold, { ok: 'Sil', danger: true }).then((yes) => {
                    if (yes) {
                        allowed = button;
                        button.click();
                        allowed = null;
                    }
                });
        },
        true,
    );
})();

// The knob squashes on its way only after someone moved it, not when a page opens.
document.addEventListener('change', (event) =>
    event.target.closest?.('.planner-switch')?.querySelector('.switch-track')?.classList.add('switch-moved'),
);
function setStatusSwitch(button, on) {
    button.classList.toggle('status-active', on);
    button.classList.toggle('status-inactive', !on);
    button.setAttribute('aria-checked', String(on));
    button.querySelector('.switch-track').classList.add('switch-moved');
}
