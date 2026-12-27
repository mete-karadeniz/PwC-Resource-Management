function setPlannerReadonly(extra = false) {
    const mark = byId('planner-readonly-mark');
    if (mark) mark.hidden = !extra && mark.parentElement.dataset.readonlyBase !== 'true';
}
function bindPlanPopover(button, popup) {
    const open = () => button.getAttribute('aria-expanded') === 'true';
    function close(focus = false) {
        popup.style.display = 'none';
        button.setAttribute('aria-expanded', 'false');
        if (focus) button.focus({ preventScroll: true });
    }
    function adjust() {
        if (open()) positionCellPopup(popup, button);
    }
    button.addEventListener('click', () => {
        if (open()) {
            close(true);
            return;
        }
        closeAssign();
        closeCellPopup();
        button.setAttribute('aria-expanded', 'true');
        adjust();
        popup.querySelector('[data-popover-focus], input, select, button')?.focus({ preventScroll: true });
    });
    popup.querySelector('[data-popover-close]')?.addEventListener('click', () => close(true));
    document.addEventListener('pointerdown', (e) => {
        if (open() && !popup.contains(e.target) && !button.contains(e.target)) close();
    });
    document.addEventListener('keydown', (e) => {
        if (open() && e.key === 'Escape') close(true);
    });
    window.addEventListener('resize', adjust);
    popup.addEventListener('toggle', adjust, true); // A section that opens makes the window taller.
    return { close, adjust };
}

// Filters survive reloads the app itself starts (time scale, booking types, saved changes). A fresh visit only brings
// them back when the person asked for that in the personal settings, and never over a link that points at someone.
const planFilters = (() => {
    const key = 'planner.filters:' + location.pathname,
        flag = 'planner.rememberFilters',
        kept = 'planner.keptFilters:';
    let current = null;
    const enabled = () => {
        try {
            return localStorage.getItem(flag) === 'true';
        } catch (_) {
            return false;
        }
    };
    const keep = () => {
        try {
            if (current && enabled()) localStorage.setItem(kept + location.pathname, JSON.stringify(current()));
        } catch (_) {}
    };
    window.addEventListener('pagehide', keep);
    return {
        track(read) {
            current = read;
        },
        carry() {
            try {
                if (current) sessionStorage.setItem(key, JSON.stringify(current()));
            } catch (_) {}
        },
        take() {
            try {
                const saved = JSON.parse(sessionStorage.getItem(key));
                sessionStorage.removeItem(key);
                if (saved) return saved;
                return enabled() && !new URLSearchParams(location.search).has('focus_week')
                    ? JSON.parse(localStorage.getItem(kept + location.pathname))
                    : null;
            } catch (_) {
                return null;
            }
        },
        enabled,
        remember(on) {
            try {
                localStorage.setItem(flag, String(on));
                if (on) keep();
                else
                    Object.keys(localStorage)
                        .filter((name) => name.startsWith(kept))
                        .forEach((name) => localStorage.removeItem(name));
            } catch (_) {}
        },
    };
})();

// This is a browser preference, not a workspace-wide setting.
const teamFormatPreferences = (() => {
    const flag = 'planner.team.rememberFormat',
        key = 'planner.team.format';
    const enabled = () => {
        try {
            return localStorage.getItem(flag) === 'true';
        } catch (_) {
            return false;
        }
    };
    return {
        enabled,
        read() {
            try {
                return enabled() ? localStorage.getItem(key) : null;
            } catch (_) {
                return null;
            }
        },
        remember(value) {
            try {
                if (enabled()) localStorage.setItem(key, value);
            } catch (_) {}
        },
        set(on) {
            try {
                localStorage.setItem(flag, String(on));
                if (!on) localStorage.removeItem(key);
            } catch (_) {}
        },
    };
})();
document.addEventListener('DOMContentLoaded', () => {
    const field = byId('remember-team-format');
    if (!field) return;
    bindPlanPopover(byId('personal-settings'), byId('personal-settings-popup'));
    // The server writes most dates, so the page is loaded again with the new choice.
    byId('date-style')?.addEventListener('click', (event) => {
        const button = event.target.closest('button[data-dates]');
        if (!button || button.getAttribute('aria-pressed') === 'true') return;
        if (afterDays(() => button.click())) return;
        if (saving || assignSaving) {
            showToast('Önce açık booking değişikliklerini bitir.');
            return;
        }
        document.cookie = `planner_dates=${button.dataset.dates}; path=/; max-age=${365 * 86400}; samesite=lax`;
        planFilters.carry();
        location.reload();
    });
    const filters = byId('remember-filters');
    filters.addEventListener('change', () => planFilters.remember(filters.checked));
    const sync = () => {
        field.checked = teamFormatPreferences.enabled();
        filters.checked = planFilters.enabled();
    };
    sync();
    window.addEventListener('pageshow', sync);
    field.addEventListener('change', () => teamFormatPreferences.set(field.checked));
});

document.addEventListener('DOMContentLoaded', () => {
    const group = document.querySelector('[data-plan-type-switches]');
    if (!group) return;
    const switches = [...group.querySelectorAll('[data-plan-booking-type]')];
    const selected = () => switches.filter((field) => field.checked).map((field) => field.dataset.planBookingType);
    let initial = selected();
    window.planVisibleBookingTypes = () => initial.slice();
    group.addEventListener('change', (event) => {
        if (!event.target.matches('[data-plan-booking-type]')) return;
        if (afterDays(() => event.target.dispatchEvent(new Event('change', { bubbles: true })))) return;
        if (saving || assignSaving) {
            event.target.checked = initial.includes(event.target.dataset.planBookingType);
            showToast('Önce açık booking değişikliklerini bitir.');
            return;
        }
        const kinds = selected(),
            url = new URL(location.href);
        if (kinds.length === switches.length) url.searchParams.delete('types');
        else url.searchParams.set('types', kinds.join(','));
        const mode = byId('team-view-mode');
        if (mode)
            try {
                sessionStorage.setItem(
                    'planner.typeFilterTeamView',
                    JSON.stringify({ path: url.pathname + url.search, value: mode.value }),
                );
            } catch (_) {}
        try {
            sessionStorage.setItem(
                'grid-scroll:' + url.pathname + url.search,
                JSON.stringify({
                    left: [...document.querySelectorAll('.gantt-table-container')].map((node) => node.scrollLeft),
                    vertical: [...document.querySelectorAll('.gantt-table-container')].map((node) => node.scrollTop),
                    top: window.scrollY,
                }),
            );
        } catch (_) {}
        planFilters.carry();
        location.assign(url.href);
    });
    window.addEventListener('pageshow', (event) => {
        if (event.persisted)
            for (const field of switches) field.checked = initial.includes(field.dataset.planBookingType);
    });
});
