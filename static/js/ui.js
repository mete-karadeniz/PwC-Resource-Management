// Page-wide touches: the wait between pages, our own confirmation window and the Ctrl+K search.
(() => {
    let card = null, timer = 0;
    window.hidePageWait = () => { clearTimeout(timer); document.body.classList.remove('page-leaving'); card?.remove(); card = null; };
    window.showPageWait = (label = 'Sayfa açılıyor…') => {
        if (dailyDirty.size) return; // The browser is about to ask about unsaved hours.
        hidePageWait();
        card = document.createElement('div'); card.className = 'wait-card'; card.setAttribute('role','status');
        const ring = document.createElement('i'); ring.setAttribute('aria-hidden','true'); card.append(ring, label);
        document.body.append(card); document.body.classList.add('page-leaving');
        timer = setTimeout(hidePageWait, 30000);
    };
    window.addEventListener('pageshow', event => { if (event.persisted) hidePageWait(); });
    document.addEventListener('click', event => {
        const link = event.target.closest?.('a[href]');
        if (!link || event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || link.target || link.hasAttribute('download')) return;
        const url = new URL(link.href, location.href);
        if (url.origin !== location.origin || !/^http/.test(url.protocol) || /^\/static\/|\/template$/.test(url.pathname) || (url.pathname === location.pathname && url.search === location.search && url.hash)) return;
        const name = (link.querySelector('span')?.textContent || link.textContent).replace(/\s+/g,' ').trim();
        // Other handlers may still turn this click into something else.
        setTimeout(() => { if (!event.defaultPrevented) showPageWait(link.matches('.sidebar-logout') ? 'Çıkış yapılıyor…' : name && name.length <= 45 ? `${name} açılıyor…` : undefined); });
    });
    document.addEventListener('submit', event => { const form = event.target; setTimeout(() => { if (!event.defaultPrevented && !form.target && form.method !== 'dialog') showPageWait('Yükleniyor…'); }); });

    window.askConfirm = (message, {ok = 'Devam et', cancel = 'Vazgeç', danger = false} = {}) => new Promise(resolve => {
        const dialog = document.createElement('dialog'), text = document.createElement('p'), actions = document.createElement('div');
        dialog.className = 'confirm-dialog'; text.textContent = message; text.id = 'confirm-text'; dialog.setAttribute('aria-labelledby','confirm-text'); actions.className = 'cell-popup-actions';
        const button = (label, value, cls) => { const node = document.createElement('button'); node.type = 'button'; node.className = 'btn ' + cls; node.textContent = label; node.addEventListener('click', () => dialog.close(value)); actions.append(node); return node; };
        const no = button(cancel,'','btn-outline'), yes = button(ok,'yes',danger ? 'btn-danger' : 'btn-primary');
        dialog.append(text, actions); document.body.append(dialog);
        dialog.addEventListener('click', event => { if (event.target === dialog) dialog.close(''); });
        dialog.addEventListener('close', () => { dialog.remove(); resolve(dialog.returnValue === 'yes'); });
        dialog.showModal(); (danger ? no : yes).focus();
    });

    document.addEventListener('DOMContentLoaded', () => {
        const palette = byId('quick-palette'), input = byId('quick-search'), results = byId('quick-results');
        if (!palette) return;
        const fold = text => text.replace(/[ıIİ]/g,'i').toLocaleLowerCase('tr-TR').normalize('NFKD').replace(/[\u0300-\u036f]/g,'');
        let options = [], active = 0, token = 0, wait = 0;
        function mark(index) {
            if (!options.length) return;
            active = (index + options.length) % options.length;
            options.forEach((node, i) => { node.classList.toggle('active', i === active); node.setAttribute('aria-selected', String(i === active)); });
            input.setAttribute('aria-activedescendant', options[active].id); options[active].scrollIntoView({block:'nearest'});
        }
        function render(groups) {
            results.replaceChildren(); options = [];
            for (const [title, icon, rows] of groups) {
                if (!rows.length) continue;
                const head = document.createElement('div'); head.className = 'palette-group'; head.textContent = title; results.append(head);
                for (const row of rows) {
                    const link = document.createElement('a'), mark = document.createElement('i'), name = document.createElement('span'), detail = document.createElement('small');
                    link.href = row.url; link.id = 'quick-option-' + options.length; link.setAttribute('role','option'); link.tabIndex = -1;
                    mark.className = row.icon || icon; mark.setAttribute('aria-hidden','true'); name.textContent = row.name; detail.textContent = row.detail || '';
                    link.append(mark, name, detail); results.append(link); options.push(link);
                }
            }
            if (!options.length) { const none = document.createElement('p'); none.textContent = 'Sonuç yok. Yazımı kontrol et veya daha kısa ara.'; results.append(none); }
            input.removeAttribute('aria-activedescendant'); active = 0; mark(0);
        }
        const pages = query => [...document.querySelectorAll('.sidebar-nav a')].map(link => ({name:link.querySelector('span').textContent.trim(), url:link.href, icon:link.querySelector('i').className})).filter(page => fold(page.name).includes(fold(query)));
        async function update() {
            const query = input.value.trim(), mine = ++token;
            if (!query) { render([['Sayfalar','',pages('')]]); return; }
            try {
                const data = await api(palette.dataset.url + '?' + new URLSearchParams({q:query}));
                if (mine !== token) return;
                const all = {name:`“${query}” için bütün sonuçlar`, url:palette.dataset.search + '?' + new URLSearchParams({q:query})};
                const found = data.people.length || data.engagements.length;
                render([['Sayfalar','',pages(query)], ['Kişiler','fas fa-user',data.people], ['Engagement’lar','fas fa-briefcase',data.engagements], ['Arama','fas fa-search',found ? [all] : []]]);
            } catch (error) { if (mine === token) results.textContent = error.message; }
        }
        function open() { if (palette.open) return; closeAssign(); closeCellPopup(); input.value = ''; palette.showModal(); update(); input.focus(); }
        byId('quick-search-toggle').addEventListener('click', open);
        document.addEventListener('keydown', event => { if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); open(); } });
        input.addEventListener('input', () => { clearTimeout(wait); wait = setTimeout(update, 90); });
        input.addEventListener('keydown', event => {
            if (event.key === 'ArrowDown' || event.key === 'ArrowUp') { event.preventDefault(); mark(active + (event.key === 'ArrowDown' ? 1 : -1)); }
            if (event.key === 'Enter') { event.preventDefault(); options[active]?.click(); }
        });
        results.addEventListener('pointermove', event => { const index = options.indexOf(event.target.closest('a')); if (index >= 0 && index !== active) mark(index); });
        palette.addEventListener('click', event => { if (event.target === palette) palette.close(); else if (event.target.closest('a') && !event.ctrlKey && !event.metaKey) palette.close(); });
    });
})();
