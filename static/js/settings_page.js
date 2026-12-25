// Month cards: a bar per month, a summary, and a save button that wakes up only when something changed.
document.querySelectorAll('[data-month-form]').forEach(form => {
    const inputs = [...form.querySelectorAll('.month-tile input')], button = form.querySelector('[type=submit]'), summary = form.querySelector('.month-summary');
    const hours = value => formatHours(Math.round(value * 100) / 100);
    function paint() {
        const values = inputs.map(input => input.value === '' ? null : Number(input.value)), known = values.filter(value => value !== null), top = Math.max(1, ...known);
        const sum = known.reduce((total, value) => total + value, 0);
        inputs.forEach((input, i) => {
            const tile = input.closest('.month-tile');
            tile.querySelector('b').style.width = 100 * (values[i] || 0) / top + '%';
            tile.classList.toggle('month-changed', input.value !== input.defaultValue); tile.classList.toggle('month-empty', values[i] === null);
        });
        summary.textContent = !known.length ? 'Henüz ay girilmedi' : form.dataset.monthForm === 'total' ? `Yıl toplamı ${hours(sum)} sa · ${known.length}/12 ay girildi` :
            `Yıl ortalaması ${hours(sum / known.length)} sa · en yüksek ${hours(top)} sa`;
        button.disabled = !inputs.some(input => input.value !== input.defaultValue);
    }
    form.addEventListener('input', paint);
    form.addEventListener('month-saved', () => { inputs.forEach(input => { input.defaultValue = input.value; }); paint(); });
    paint();
});

// Drag a row by its grip: it lifts, the others make room, and the order is saved on drop. Arrow keys do the same.
document.querySelectorAll('[data-sort-list]').forEach(list => {
    const rows = () => [...list.querySelectorAll('[data-sort-id]')];
    let saved = rows();
    async function save() {
        const now = rows();
        if (now.every((row, i) => row === saved[i])) return;
        try { await api('/api/order/' + list.dataset.sortList, {ids:now.map(row => Number(row.dataset.sortId))}); saved = now; showToast('Sıralama kaydedildi.'); }
        catch (err) { list.append(...saved); showToast(err.message, 5000); }
    }
    list.addEventListener('keydown', event => {
        const row = event.target.closest('.sort-grip')?.closest('[data-sort-id]'), step = {ArrowUp:-1, ArrowDown:1}[event.key];
        if (!row || !step) return;
        event.preventDefault();
        const all = rows(), other = all[all.indexOf(row) + step];
        if (!other) return;
        if (step < 0) other.before(row); else other.after(row);
        event.target.focus(); clearTimeout(list.saveTimer); list.saveTimer = setTimeout(save, 700);
    });
    list.addEventListener('pointerdown', event => {
        const grip = event.target.closest('.sort-grip'), row = grip?.closest('[data-sort-id]');
        if (!row || event.button !== 0 || list.classList.contains('sorting')) return;
        event.preventDefault(); grip.focus({preventScroll:true});
        // Rects are in screen pixels, transforms in page pixels: the interface scale lies between them.
        const all = rows(), from = all.indexOf(row), zoom = row.getBoundingClientRect().height / row.offsetHeight || 1;
        const tops = all.map(item => item.offsetTop), size = row.offsetHeight, start = event.clientY + scrollY;
        let to = from, pointer = event.clientY, frame = 0;
        list.classList.add('sorting'); row.classList.add('sort-lift');
        function move() {
            const limit = [tops[0] - tops[from], tops.at(-1) + all.at(-1).offsetHeight - size - tops[from]];
            const shift = Math.max(limit[0], Math.min(limit[1], (pointer + scrollY - start) / zoom)), middle = tops[from] + shift + size / 2;
            row.style.transform = `translateY(${shift}px) scale(1.015)`;
            to = all.filter((item, i) => i !== from && tops[i] + item.offsetHeight / 2 < middle).length;
            all.forEach((item, i) => { if (i !== from) item.style.transform = i > from && i <= to ? `translateY(${-size}px)` : i < from && i >= to ? `translateY(${size}px)` : ''; });
        }
        function edge() {
            const speed = pointer < 90 ? -9 : pointer > innerHeight - 60 ? 9 : 0;
            if (speed) { scrollBy(0, speed); move(); }
            frame = requestAnimationFrame(edge);
        }
        const track = ev => { if (!(ev.buttons & 1)) { finish(ev); return; } pointer = ev.clientY; move(); };
        function finish(ev) {
            cancelAnimationFrame(frame);
            for (const [type, handler] of listeners) window.removeEventListener(type, handler, true);
            if (ev.type !== 'pointerup' && ev.type !== 'pointermove') { to = from; all.forEach(item => { if (item !== row) item.style.transform = ''; }); }
            const order = all.filter(item => item !== row); order.splice(to, 0, row);
            const target = to > from ? tops[to] + all[to].offsetHeight - size : tops[to];
            row.classList.replace('sort-lift', 'sort-drop'); row.style.transform = `translateY(${target - tops[from]}px)`;
            setTimeout(() => {
                list.classList.remove('sorting'); row.classList.remove('sort-drop');
                for (const item of all) { item.style.transition = 'none'; item.style.transform = ''; }
                if (to !== from) { list.append(...order); grip.focus({preventScroll:true}); }
                list.offsetHeight; for (const item of all) item.style.transition = '';
                if (to !== from) save();
            }, 190);
        }
        const cancel = ev => { if (ev.key === 'Escape') { ev.preventDefault(); finish(ev); } };
        // On the window, so the drag also ends when the pointer is released outside the row.
        const listeners = [['pointermove',track], ['pointerup',finish], ['pointercancel',finish], ['blur',ev => { if (ev.target === window) finish(ev); }], ['keydown',cancel]];
        for (const [type, handler] of listeners) window.addEventListener(type, handler, true);
        frame = requestAnimationFrame(edge);
    });
});
