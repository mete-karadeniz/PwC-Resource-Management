document.addEventListener('DOMContentLoaded', () => {
    const editable =
        '.gantt-table:not([data-read-only]) :is(.gantt-row,.team-detail-job) .gantt-cell[data-person-id][data-engagement-id][data-week]';
    if (!document.querySelector(editable) && !byId('team-detail-scroll')) return; // Hourly Detail is drawn later.
    let source = null,
        gesture = null,
        marked = [],
        busy = false;
    const ctrl = (e) => e.ctrlKey || e.metaKey;
    const cellAt = (e) => e.target.closest(editable);
    const intercept = (e) => {
        e.preventDefault();
        e.stopImmediatePropagation();
    };
    const sameRow = (a, b) =>
        Boolean(a && b) && ['personId', 'engagementId'].every((key) => a.dataset[key] === b.dataset[key]);
    const dates = (cells) => cells.map((cell) => cell.dataset.week);
    function mark(cells) {
        marked.forEach((cell) => cell.classList.remove('grid-copy-target'));
        marked = cells;
        marked.forEach((cell) => cell.classList.add('grid-copy-target'));
    }
    function clear() {
        mark([]);
        source?.cell.classList.remove('grid-copy-source');
        source = null;
        gesture = null;
    }
    window.restoreGridCopyHighlight = () => {
        if (!source) return;
        // Hourly Detail draws its rows again after a change.
        if (!source.cell.isConnected)
            source.cell =
                document.querySelector(
                    `.gantt-cell[data-person-id="${source.person}"][data-engagement-id="${source.engagement}"][data-week="${source.week}"]`,
                ) || source.cell;
        source.cell.classList.add('grid-copy-source');
    };
    function blocked() {
        return busy || saving || dailySaving || assignSaving || dailyDirty.size > 0;
    }
    function pick(cell) {
        if (blocked()) {
            showToast('Önce açık booking değişikliklerini bitir.');
            return;
        }
        closeCellPopup();
        clear();
        if (!(Number(cell.dataset.hours) > 0)) {
            showToast('Bu haftada kopyalanacak saat yok.');
            return;
        }
        source = {
            cell,
            person: Number(cell.dataset.personId),
            engagement: Number(cell.dataset.engagementId),
            week: cell.dataset.week,
        };
        const picked = source;
        cell.classList.add('grid-copy-source');
        const table = cell.closest('table');
        const cached = dailyExpanded.get(table)?.get(picked.week)?.data.rows?.[picked.person + ':' + picked.engagement];
        picked.snapshot = cached
            ? Promise.resolve(cached)
            : api('/api/booking/grid-days?week=' + encodeURIComponent(picked.week))
                  .then((data) => data.rows[picked.person + ':' + picked.engagement] || null)
                  .catch(() => null);
    }
    async function paste(cells) {
        if (!source || !cells.length || !cells.every((cell) => sameRow(cell, source.cell))) return;
        if (blocked()) {
            showToast('Önce açık booking değişikliklerini bitir.');
            return;
        }
        const picked = source;
        busy = true;
        try {
            const original = await picked.snapshot;
            if (source !== picked) return;
            if (!original?.weekly) {
                showToast('Kaynak yüklenemedi. Haftayı yeniden kopyala.');
                return;
            }
            if (saving || dailySaving || dailyDirty.size || assignSaving) {
                showToast('Önce açık booking değişikliklerini bitir.');
                return;
            }
            const result = await api('/api/booking/paste-weeks', {
                person_id: picked.person,
                engagement_id: picked.engagement,
                week_start: picked.week,
                original,
                targets: dates(cells),
            });
            const msg =
                `${result.pasted.length} hafta yapıştırıldı` +
                (result.skipped.length ? ` · ${result.skipped.length} hafta atlandı` : '') +
                (result.over.length ? ` · ${result.over.length} haftada kapasite aşımı` : '') +
                '.';
            if (result.undo_token) showBookingUndo(result.undo_token, msg);
            else showToast(msg);
            if (result.pasted.length) {
                for (const [table, weeks] of dailyExpanded)
                    for (const week of result.pasted) {
                        const view = weeks.get(week);
                        if (!view?.data.rows) continue;
                        view.data.rows[picked.person + ':' + picked.engagement] = result.snapshot;
                        refreshDailyRow(
                            table,
                            week,
                            dayKey(picked.person, picked.engagement, week),
                            result.snapshot.daily,
                        );
                    }
                try {
                    await syncAfterSave([picked.person]);
                } catch (_) {
                    showToast('Kaydedildi. Güncel tablo için sayfayı yenile.');
                }
            }
        } catch (err) {
            showToast(err.message, 5000);
        } finally {
            busy = false;
        }
    }
    function range(end) {
        const start = gesture.start;
        // Weeks inside a collapsed month (Free scale) are not on screen, so they are never a paste target.
        const cells = [...start.closest('tr').querySelectorAll('.gantt-cell[data-week]')].filter(
            (cell) => cell.getClientRects().length,
        );
        const i = cells.indexOf(start),
            j = cells.indexOf(end);
        return cells.slice(Math.min(i, j), Math.max(i, j) + 1);
    }
    // Capture modifier gestures before the ordinary weekly/day editing handlers.
    document.addEventListener(
        'mousedown',
        (e) => {
            const cell = cellAt(e);
            if (!ctrl(e) || !cell) return;
            if (e.button === 0) {
                intercept(e);
            } else if (e.button === 2 && source) {
                intercept(e);
                if (!sameRow(cell, source.cell)) {
                    showToast('Aynı kişi ve engagement satırından bir hafta seç.');
                    return;
                }
                if (blocked()) {
                    showToast('Önce açık booking değişikliklerini bitir.');
                    return;
                }
                closeCellPopup();
                gesture = { start: cell };
                mark([cell]);
            }
        },
        true,
    );
    document.addEventListener(
        'click',
        (e) => {
            if (e.button === 0 && ctrl(e) && cellAt(e)) {
                intercept(e);
                pick(cellAt(e));
            }
        },
        true,
    );
    document.addEventListener(
        'contextmenu',
        (e) => {
            if (source && (gesture || (ctrl(e) && cellAt(e)))) intercept(e);
        },
        true,
    );
    document.addEventListener('mouseover', (e) => {
        const cell = cellAt(e);
        if (gesture && e.buttons & 2 && cell && sameRow(cell, gesture.start)) mark(range(cell));
    });
    document.addEventListener(
        'mouseup',
        (e) => {
            if (e.button !== 2 || !gesture) return;
            intercept(e);
            const end = cellAt(e);
            const targets = end && sameRow(end, gesture.start) ? range(end) : [];
            gesture = null;
            mark([]);
            if (ctrl(e)) paste(targets);
        },
        true,
    );
    document.addEventListener(
        'keydown',
        (e) => {
            if (e.key === 'Escape' && source) clear();
        },
        true,
    );
    window.addEventListener('blur', () => {
        gesture = null;
        mark([]);
    });
    window.addEventListener('pagehide', clear);
});
