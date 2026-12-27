// Settings: bookings from Excel. The file is checked first; only the answer to that check can be written.
(() => {
    const form = document.getElementById('booking-import-form');
    if (!form) return;
    const box = document.getElementById('booking-import-result'),
        status = form.querySelector('[role=status]'),
        check = form.querySelector('[type=submit]');
    const number = (value) => value.toLocaleString('tr-TR');
    const add = (parent, tag, text = '', css = '') => {
        const node = document.createElement(tag);
        node.textContent = text;
        node.className = css;
        parent.append(node);
        return node;
    };
    let turn = 0;
    function forget() {
        turn++;
        box.hidden = true;
        box.replaceChildren();
        status.textContent = '';
    }
    async function send(proof) {
        const data = new FormData(form);
        if (proof) data.set('proof', proof);
        const response = await fetch(form.dataset.url, { method: 'POST', body: data });
        const answer = await response.json().catch(() => ({}));
        if (!response.ok || !answer.success)
            throw Object.assign(new Error(answer.error || 'Dosya işlenemedi. Tekrar dene.'), answer);
        return answer;
    }
    function showErrors(err) {
        add(box, 'strong', err.message);
        const list = add(box, 'ul');
        for (const { text, lines, count } of err.errors) {
            const item = add(list, 'li', text);
            const rest = count > lines.length ? ` ve ${count - lines.length} satır daha` : '';
            add(item, 'small', ` · satır ${lines.join(', ')}${rest}`);
        }
        if (err.more) add(box, 'p', `${err.more} farklı sorun daha var.`);
        add(box, 'p', 'Dosyada düzeltip yeniden seç.');
    }
    function showPreview(answer) {
        const plan = form.elements.target.value === 'plan';
        add(
            box,
            'strong',
            answer.weeks
                ? `${number(answer.weeks)} haftalık booking yazılacak · ${number(answer.hours)} saat`
                : 'Yazılacak yeni bir şey yok',
        );
        const list = add(box, 'ul');
        add(
            list,
            'li',
            `Dosyada ${number(answer.rows)} satır; yazılacaklarda ${number(answer.people)} kişi, ${number(answer.engagements)} engagement`,
        );
        add(list, 'li', `${number(answer.new)} yeni hafta`);
        if (answer.changed) add(list, 'li', `${number(answer.changed)} haftanın mevcut booking’i değişecek`);
        if (answer.kept) add(list, 'li', `${number(answer.kept)} haftada booking zaten var, olduğu gibi kalacak`);
        if (answer.same) add(list, 'li', `${number(answer.same)} hafta planda zaten aynı`);
        if (answer.outside)
            add(list, 'li', `${number(answer.outside)} hafta plan aralığının dışında, yazılmayacak`, 'import-warn');
        if (answer.over) {
            const item = add(
                list,
                'li',
                `${number(answer.over_people)} kişi toplam ${number(answer.over)} haftada kapasitesini aşacak`,
                'import-warn',
            );
            const some = answer.examples.map(
                (e) => `${e.person} ${gridDay(e.week)}: ${formatHours(e.hours)} / ${formatHours(e.capacity)} sa`,
            );
            add(item, 'small', ' · ' + some.join(' · ') + (answer.over > some.length ? ' …' : ''));
        }
        if (!answer.weeks) return;
        const write = add(box, 'button', plan ? 'Plana yaz' : 'Senaryo oluştur', 'btn btn-primary btn-sm');
        write.type = 'button';
        write.addEventListener('click', async () => {
            const question = `${number(answer.weeks)} haftalık booking gerçek plana yazılacak. Devam edilsin mi?`;
            if (plan && !(await askConfirm(question, { ok: 'Plana yaz' }))) return;
            const done = busyButton(write, plan ? 'Yazılıyor…' : 'Hazırlanıyor…');
            try {
                const result = await send(answer.proof);
                if (!plan) {
                    location.assign(result.url);
                    return;
                }
                forget();
                form.reset();
                showBookingUndo(result.undo_token, `${number(result.weeks)} haftalık booking plana yazıldı.`);
            } catch (err) {
                done();
                write.disabled = !!err.stale;
                status.textContent = err.message;
            }
        });
    }
    form.addEventListener('change', forget);
    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        forget();
        const mine = turn,
            done = busyButton(check, 'Kontrol ediliyor…');
        try {
            const answer = await send();
            if (mine === turn) showPreview(answer);
        } catch (err) {
            if (mine === turn && err.errors) showErrors(err);
            else if (mine === turn) status.textContent = err.message;
        } finally {
            done();
            check.disabled = false;
            box.hidden = !box.childElementCount;
        }
    });
})();
