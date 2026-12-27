// Hub: creating a group and setting it up. Every change is saved on its own; the parts that depend on it are redrawn.
document.addEventListener('DOMContentLoaded', () => {
    const dialog = byId('hub-dialog');
    if (dialog) {
        const form = dialog.querySelector('form'),
            error = dialog.querySelector('.hub-error');
        byId('hub-new')?.addEventListener('click', () => {
            form.reset();
            error.textContent = '';
            dialog.showModal();
        });
        dialog.addEventListener('click', (event) => {
            if (event.target === dialog || event.target.closest('[data-close]')) dialog.close();
        });
        form.addEventListener('submit', async (event) => {
            event.preventDefault();
            const button = form.querySelector('[type=submit]');
            button.disabled = true;
            try {
                location.href = (await api(form.dataset.url, Object.fromEntries(new FormData(form)))).url;
            } catch (err) {
                error.textContent = err.message;
                button.disabled = false;
            }
        });
    }

    const page = byId('hub-group');
    if (!page) return;
    const base = page.dataset.api,
        fail = (err) => showToast(err.message, 5000);
    async function send(path, payload, method) {
        if (method !== 'DELETE') return api(base + path, payload);
        const response = await fetch(base + path, { method }),
            data = await response.json().catch(() => ({}));
        if (!response.ok || !data.success) throw new Error(data.error || 'İşlem tamamlanamadı. Tekrar deneyin.');
        return data;
    }
    // Takes fresh copies of some sections and the menu from the server; the rest of the page keeps its state.
    async function redraw(...ids) {
        const fresh = await fetchCurrentPage();
        for (const id of [...ids, 'hub-steps'])
            byId(id)?.replaceChildren(...(fresh.getElementById(id)?.childNodes || []));
        document.querySelector('.sidebar-nav').replaceChildren(...fresh.querySelector('.sidebar-nav').childNodes);
        if (ids.includes('hub-members')) mountPicker();
    }

    // ---- name, description, colour
    const head = page.querySelector('[data-hub-head]');
    head?.addEventListener('input', (event) => {
        if (event.target.name === 'color') page.style.setProperty('--group', event.target.value);
    });
    head?.addEventListener('change', async (event) => {
        const field = event.target;
        try {
            await send('', { [field.name]: field.value });
            field.defaultValue = field.value = field.value.trim().replace(/\s+/g, ' ');
            if (field.name === 'name') {
                document.querySelector('.page-title').lastChild.textContent = field.value;
                head.querySelector('.hub-mark span').textContent = field.value[0].toLocaleUpperCase('tr-TR');
            }
            await redraw();
        } catch (err) {
            field.value = field.defaultValue;
            page.style.setProperty('--group', head.querySelector('[name=color]').value);
            fail(err);
        }
    });
    head?.addEventListener('keydown', (event) => {
        if (event.key === 'Enter') event.target.blur();
        if (event.key === 'Escape') {
            event.target.value = event.target.defaultValue;
            event.target.blur();
        }
    });

    // ---- statuses and tags
    const palette = ['#5c5c5c', '#145ba1', '#e0a100', '#d04a02', '#70438f', '#1f7a8c', '#2e7d4f', '#a32020'];
    page.querySelectorAll('[data-hub-list]').forEach((list) => {
        const kind = list.dataset.hubList,
            name = (row) => row.querySelector('[type=text]').value.trim(),
            rows = () => [...list.children];
        let running = Promise.resolve();
        // One save at a time, always with what is on screen; rows without a name are not saved yet.
        const save = () =>
            (running = running
                .catch(() => {})
                .then(async () => {
                    const now = rows().filter(name);
                    const { ids } = await send('/list/' + kind, {
                        items: now.map((row) => ({
                            id: row.dataset.sortId ? Number(row.dataset.sortId) : null,
                            name: name(row),
                            color: row.querySelector('[type=color]').value,
                            icon: row.querySelector('[data-icon]')?.dataset.icon,
                            outcome: row.querySelector('[data-outcome]')
                                ? row.querySelector('[data-outcome][aria-pressed=true]')?.dataset.outcome || ''
                                : undefined,
                        })),
                    });
                    now.forEach((row, i) => {
                        row.dataset.sortId = ids[i];
                    });
                    list.dispatchEvent(new Event('sort-reset'));
                    // Subhubs are also choices in the member and engagement lists.
                    await redraw(...(kind === 'subs' ? ['hub-members', 'hub-engagements'] : []));
                }));
        makeSortable(list, save);
        list.addEventListener('change', (event) => {
            const row = event.target.closest('.hub-row');
            if (name(row)) save().catch(fail);
            else if (row.dataset.sortId) fail(new Error('Ad boş olamaz. Kaldırmak için sil düğmesini basılı tut.'));
        });
        list.addEventListener('icon-change', (event) => {
            if (name(event.detail)) save().catch(fail);
        });
        list.addEventListener('keydown', (event) => {
            if (event.key === 'Enter' && event.target.matches('[type=text]')) {
                event.preventDefault();
                if (event.target.closest('.hub-row') === list.lastElementChild && event.target.value.trim()) add();
                else event.target.blur();
            }
        });
        list.addEventListener('click', (event) => {
            const pill = event.target.closest('[data-outcome]');
            if (pill) {
                // Bitti or İptal, never both; pressing the chosen one again clears it.
                const row = pill.closest('.hub-row'),
                    before = [...row.querySelectorAll('[data-outcome]')].map((item) =>
                        item.getAttribute('aria-pressed'),
                    ),
                    on = pill.getAttribute('aria-pressed') !== 'true';
                row.querySelectorAll('[data-outcome]').forEach((item) =>
                    item.setAttribute('aria-pressed', String(on && item === pill)),
                );
                if (name(row))
                    save().catch((err) => {
                        row.querySelectorAll('[data-outcome]').forEach((item, i) =>
                            item.setAttribute('aria-pressed', before[i]),
                        );
                        fail(err);
                    });
                return;
            }
            const button = event.target.closest('[data-remove-row]');
            if (!button) return;
            const row = button.closest('.hub-row'),
                next = row.nextElementSibling;
            row.remove();
            if (row.dataset.sortId)
                save().catch((err) => {
                    list.insertBefore(row, next);
                    fail(err);
                });
        });
        function add() {
            const row = page.querySelector(`template[data-row="${kind}"]`).content.firstElementChild.cloneNode(true);
            row.querySelector('[type=color]').value = palette[list.children.length % palette.length];
            list.append(row);
            list.dispatchEvent(new Event('sort-reset'));
            row.querySelector('[type=text]').focus();
        }
        page.querySelector(`[data-add-row="${kind}"]`).addEventListener('click', add);
    });

    // ---- subhub icons, from the same list as units
    const iconPopup = document.createElement('div');
    iconPopup.className = 'cell-popup hub-icons';
    iconPopup.setAttribute('role', 'dialog');
    iconPopup.setAttribute('aria-label', 'İkon seç');
    iconPopup.innerHTML =
        '<input type="search" class="planner-field" placeholder="İkon ara…" aria-label="İkon ara"><div class="hub-icon-grid"></div>';
    document.body.append(iconPopup);
    const iconSearch = iconPopup.firstElementChild,
        iconGrid = iconPopup.lastElementChild;
    let iconButton = null;
    for (const { icon, label } of ICON_LIST) {
        const node = document.createElement('button');
        node.type = 'button';
        node.dataset.pick = icon;
        node.title = label;
        node.setAttribute('aria-label', label);
        node.append(Object.assign(document.createElement('i'), { className: icon }));
        iconGrid.append(node);
    }
    const closeIcons = (focus) => {
        if (!iconButton) return;
        iconPopup.style.display = 'none';
        if (focus) iconButton.focus();
        iconButton = null;
    };
    const searchIcons = () => {
        const text = iconSearch.value.trim().toLocaleLowerCase('tr-TR');
        for (const node of iconGrid.children)
            node.hidden = !(node.title.toLocaleLowerCase('tr-TR') + ' ' + node.dataset.pick).includes(text);
    };
    iconSearch.addEventListener('input', searchIcons);
    page.addEventListener('click', (event) => {
        const button = event.target.closest('.hub-icon');
        if (!button) return;
        if (iconButton === button) {
            closeIcons(true);
            return;
        }
        iconButton = button;
        iconSearch.value = '';
        searchIcons();
        for (const node of iconGrid.children)
            node.setAttribute('aria-pressed', String(node.dataset.pick === button.dataset.icon));
        positionCellPopup(iconPopup, button);
        iconSearch.focus({ preventScroll: true });
    });
    iconGrid.addEventListener('click', (event) => {
        const node = event.target.closest('[data-pick]');
        if (!node || !iconButton) return;
        const button = iconButton,
            list = button.closest('[data-hub-list]');
        button.dataset.icon = node.dataset.pick;
        button.firstElementChild.className = node.dataset.pick;
        closeIcons(true);
        list.dispatchEvent(new CustomEvent('icon-change', { detail: button.closest('.hub-row') }));
    });
    document.addEventListener('pointerdown', (event) => {
        if (iconButton && !iconPopup.contains(event.target) && !iconButton.contains(event.target)) closeIcons();
    });
    iconPopup.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') {
            event.stopPropagation();
            closeIcons(true);
        }
        if (event.key === 'Enter' && event.target === iconSearch) {
            event.preventDefault();
            iconGrid.querySelector('button:not([hidden])')?.click();
        }
    });

    // ---- layout of the task table
    byId('hub-kind').addEventListener('change', async (event) => {
        try {
            await send('', { layout: event.target.value });
        } catch (err) {
            showToast(err.message, 5000);
            setTimeout(() => location.reload(), 1500);
        }
    });

    // ---- task fields
    byId('hub-fields')?.addEventListener('change', async (event) => {
        try {
            await send('', {
                fields: [...byId('hub-fields').querySelectorAll('[name=field]:checked')].map((box) => box.value),
            });
            await redrawMembers();
        } catch (err) {
            event.target.checked = !event.target.checked;
            fail(err);
        }
    });

    // ---- members
    const addSubs = () => (byId('hub-add-sub')?.value ? [Number(byId('hub-add-sub').value)] : []);
    // Redrawing resets the select; people are often added to the same subhub one after another.
    const addRoles = () =>
            [...page.querySelectorAll('[data-new-role][aria-pressed=true]')].map((b) => b.dataset.newRole),
        plannerList = page.dataset.people + '?role=planner';
    const redrawMembers = async () => {
        const sub = byId('hub-add-sub')?.value,
            roles = addRoles();
        forgetPeople(plannerList);
        await redraw('hub-members');
        if (sub) byId('hub-add-sub').value = sub;
        page.querySelectorAll('[data-new-role]').forEach((b) =>
            b.setAttribute('aria-pressed', String(roles.includes(b.dataset.newRole))),
        );
    };
    function mountPicker() {
        const host = byId('hub-person');
        if (!host) return;
        const picker = personPicker(host, async () => {
            if (!picker.value) return;
            const person_ids = [Number(picker.value)],
                text = picker.text;
            picker.clear();
            try {
                await send('/members', { person_ids, sub_ids: addSubs(), roles: addRoles() });
                showToast(`${text} gruba eklendi.`);
                await redrawMembers();
                byId('hub-person').querySelector('input').focus();
            } catch (err) {
                fail(err);
            }
        });
        host.querySelector('input').placeholder = 'Kişi ara ve ekle…';
    }
    mountPicker();
    byId('hub-members').addEventListener('change', async (event) => {
        const box = event.target;
        if (box.id === 'hub-unit' && box.value) {
            const unit = box.value;
            box.disabled = true;
            try {
                if (await askConfirm(`${unit} içindeki bütün aktif kişiler gruba eklenecek.`, { ok: 'Hepsini ekle' })) {
                    const { added } = await send('/members', { unit, sub_ids: addSubs(), roles: addRoles() });
                    showToast(`${added} kişi gruba eklendi.`);
                    await redrawMembers();
                }
            } catch (err) {
                fail(err);
            } finally {
                box.disabled = false;
                box.value = '';
            }
        }
    });
    byId('hub-members').addEventListener('click', async (event) => {
        const button = event.target.closest('[data-role],[data-new-role]');
        if (!button || button.disabled) return;
        const on = button.getAttribute('aria-pressed') !== 'true';
        button.setAttribute('aria-pressed', String(on));
        if (button.dataset.newRole) return;
        button.disabled = true;
        try {
            await send('/member/' + button.closest('[data-person]').dataset.person, { role: button.dataset.role, on });
            forgetPeople(plannerList);
        } catch (err) {
            button.setAttribute('aria-pressed', String(!on));
            fail(err);
        } finally {
            button.disabled = false;
            button.focus({ preventScroll: true });
        }
    });
    byId('hub-members').addEventListener('input', (event) => {
        if (!event.target.matches('[data-hub-filter]')) return;
        const words = event.target.value.toLocaleLowerCase('tr-TR').trim();
        for (const row of byId('hub-members').querySelectorAll('.hub-person'))
            row.hidden = !row.textContent.toLocaleLowerCase('tr-TR').includes(words);
    });
    page.addEventListener('click', async (event) => {
        const button = event.target.closest('[data-remove-member],[data-remove-engagement],#hub-leave,#hub-delete');
        if (!button) return;
        const row = button.closest('.hub-person');
        try {
            if (button.id === 'hub-delete') {
                location.href = (await send('', null, 'DELETE')).url;
                return;
            }
            const link = button.matches('[data-remove-engagement]')
                ? '/engagement/' + row.dataset.engagement
                : '/member/' + (row || button).dataset.person;
            const { url } = await send(link, null, 'DELETE');
            if (url || button.id === 'hub-leave') {
                location.href = url || location.href;
                return;
            }
            // Removing a member also removes them as planner.
            if (button.matches('[data-remove-engagement]')) await redraw('hub-engagements');
            else {
                await redrawMembers();
                await redraw('hub-engagements');
            }
        } catch (err) {
            fail(err);
        }
    });

    // ---- engagements
    byId('hub-engagements').addEventListener('change', async (event) => {
        if (event.target.id !== 'hub-engagement') return;
        const option = [...byId('hub-engagement-options').options].find((item) => item.value === event.target.value);
        if (!option) {
            fail(new Error('Listeden bir engagement seç.'));
            return;
        }
        try {
            const { id } = await send('/engagements', { engagement_id: Number(option.dataset.id) });
            await redraw('hub-engagements');
            askPlanner(page.querySelector(`[data-engagement="${id}"]`));
        } catch (err) {
            fail(err);
        }
    });
    const plannersOf = (row) => [...row.querySelectorAll('[data-planner]')].map((chip) => Number(chip.dataset.planner));
    async function setPlanners(row, planner_ids) {
        try {
            await send('/engagement/' + row.dataset.engagement, { planner_ids });
            await redraw('hub-engagements');
            return page.querySelector(`[data-engagement="${row.dataset.engagement}"]`);
        } catch (err) {
            fail(err);
        }
    }
    // A search field over the group's members takes the place of the "+ Planner" button.
    function askPlanner(row) {
        const button = row?.querySelector('[data-add-planner]');
        if (!button) return;
        const host = document.createElement('span');
        host.className = 'person-picker hub-planner-picker';
        host.dataset.url = plannerList;
        host.dataset.empty = 'Planner rolünde üye yok. Üyeler bölümünde birine Planner rolü ver.';
        button.hidden = true;
        button.after(host);
        const picker = personPicker(host, async () => {
            if (picker.value)
                (await setPlanners(row, [...plannersOf(row), Number(picker.value)]))
                    ?.querySelector('[data-add-planner]')
                    .focus();
        });
        host.addEventListener('focusout', (event) => {
            if (!host.contains(event.relatedTarget)) {
                host.remove();
                button.hidden = false;
            }
        });
        const input = host.querySelector('input');
        input.placeholder = 'Planner seç…';
        input.setAttribute('aria-label', 'Planner seç');
        input.focus();
    }
    page.addEventListener('click', (event) => {
        const row = event.target.closest('[data-engagement]');
        if (event.target.closest('[data-add-planner]')) askPlanner(row);
        const gone = event.target.closest('[data-remove-planner]');
        if (gone)
            setPlanners(
                row,
                plannersOf(row).filter((id) => id !== Number(gone.closest('[data-planner]').dataset.planner)),
            );
    });

    // ---- subhubs of a member or an engagement: saved when the list closes
    page.addEventListener(
        'toggle',
        async (event) => {
            const pick = event.target;
            if (!pick.matches?.('[data-sub-pick]')) return;
            const chosen = () => [...pick.querySelectorAll(':checked')].map((box) => Number(box.value));
            if (pick.open) {
                page.querySelectorAll('[data-sub-pick][open]').forEach((other) => {
                    if (other !== pick) other.open = false;
                });
                pick.before_ = chosen().join();
                return;
            }
            if (pick.before_ === undefined || pick.before_ === chosen().join()) return;
            const row = pick.closest('.hub-person'),
                engagement = pick.dataset.subPick === 'engagement';
            try {
                await send(engagement ? '/engagement/' + row.dataset.engagement : '/member/' + row.dataset.person, {
                    sub_ids: chosen(),
                });
                const chips = [...pick.querySelectorAll('label')]
                    .filter((label) => label.querySelector('input').checked)
                    .map((label) => {
                        const chip = document.createElement('span');
                        chip.className = 'hub-chip';
                        chip.style.setProperty('--chip', label.querySelector('i').style.background);
                        chip.textContent = label.textContent.trim();
                        return chip;
                    });
                if (!chips.length) {
                    const none = document.createElement('span');
                    none.className = 'hub-none';
                    none.textContent = 'Subhub seç';
                    chips.push(none);
                }
                pick.querySelector('summary').replaceChildren(...chips);
            } catch (err) {
                fail(err);
                await redraw(engagement ? 'hub-engagements' : 'hub-members');
            }
        },
        true,
    );
    document.addEventListener('pointerdown', (event) =>
        page.querySelectorAll('[data-sub-pick][open]').forEach((pick) => {
            if (!pick.contains(event.target)) pick.open = false;
        }),
    );
    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape')
            page.querySelectorAll('[data-sub-pick][open]').forEach((pick) => {
                pick.open = false;
                pick.querySelector('summary').focus();
            });
    });
});
