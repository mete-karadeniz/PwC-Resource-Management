// Rolls every digit of a number up to its value, then puts the plain text back.
function rollNumber(node, delay) {
    const text = node.textContent,
        height = parseFloat(getComputedStyle(node).lineHeight),
        strips = [];
    node.setAttribute('aria-label', text);
    node.replaceChildren();
    for (const char of text) {
        if (!/\d/.test(char)) {
            node.append(char);
            continue;
        }
        const column = document.createElement('span'),
            strip = document.createElement('span'),
            turns = (strips.length % 3) + 1;
        column.className = 'odo-digit';
        column.setAttribute('aria-hidden', 'true');
        column.style.height = strip.style.lineHeight = height + 'px';
        strip.textContent = Array.from({ length: turns * 10 + Number(char) + 1 }, (_, i) => i % 10).join('\n');
        column.append(strip);
        node.append(column);
        strips.push(strip);
    }
    const runs = strips.map(
        (strip, i) =>
            strip.animate([{ transform: 'translateY(0)' }, { transform: `translateY(calc(${height}px - 100%))` }], {
                duration: 1100 + i * 170,
                delay,
                easing: 'cubic-bezier(.16,.84,.3,1)',
                fill: 'both',
            }).finished,
    );
    return Promise.all(runs)
        .catch(() => {})
        .then(() => {
            node.textContent = text;
            node.removeAttribute('aria-label');
        });
}
document.addEventListener('DOMContentLoaded', () => {
    const top = document.querySelector('.exec-top.odometer-wait');
    if (!top) return;
    top.classList.remove('odometer-wait');
    top.querySelectorAll('.exec-hero > strong, .exec-tile > strong').forEach((node, i) => rollNumber(node, i * 90));
});
// Charts are drawn from the page's own data; every value is also in a label or the table under the chart.
document.addEventListener('DOMContentLoaded', () => {
    document.querySelector('.exec-filters')?.addEventListener('change', (event) => event.currentTarget.requestSubmit());
    const source = byId('exec-data');
    if (!source) return;
    const data = JSON.parse(source.textContent),
        kinds = data.kinds || ['final', 'ghost', 'stock'],
        paint = (kind) => ['final', 'ghost', 'stock'][kinds.indexOf(kind)];
    const number = (value) => formatHours(Math.round(value)),
        compact = (value) => (value >= 10000 ? formatHours(value / 1000) + ' bin' : number(value));
    const svgNode = (tag, attributes = {}, text) => {
        const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
        for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
        if (text !== undefined) node.textContent = text;
        return node;
    };
    const tip = document.createElement('div');
    tip.className = 'exec-tip';
    tip.hidden = true;
    document.body.append(tip);
    function showTip(anchor, title, rows) {
        tip.replaceChildren();
        if (title) {
            const head = document.createElement('div');
            head.className = 'exec-tip-title';
            head.textContent = title;
            tip.append(head);
        }
        for (const [value, label, key] of rows) {
            const line = document.createElement('div'),
                strong = document.createElement('strong');
            if (key) {
                const mark = document.createElement('i');
                mark.className = 'k-' + key;
                line.append(mark);
            }
            strong.textContent = value;
            line.append(strong, ' ' + label);
            tip.append(line);
        }
        tip.hidden = false;
        const box = anchor.getBoundingClientRect(),
            size = tip.getBoundingClientRect(),
            zoom = size.width / tip.offsetWidth || 1;
        tip.style.left =
            Math.max(8, Math.min(innerWidth - size.width - 8, box.left + box.width / 2 - size.width / 2)) / zoom + 'px';
        tip.style.top = (box.top - size.height - 8 > 0 ? box.top - size.height - 8 : box.bottom + 8) / zoom + 'px';
    }
    const hideTip = () => {
        tip.hidden = true;
    };
    function interactive(node, title, rows) {
        node.addEventListener('pointerenter', () => showTip(node, title, rows));
        node.addEventListener('focus', () => showTip(node, title, rows));
        node.addEventListener('pointerleave', hideTip);
        node.addEventListener('blur', hideTip);
    }
    const niceStep = (max, ticks) => {
        const raw = max / ticks,
            unit = 10 ** Math.floor(Math.log10(raw || 1));
        return unit * [1, 2, 2.5, 5, 10].find((n) => n * unit >= raw);
    };
    // Square at the baseline, rounded only at the data end.
    const column = (x, y, w, h, r) => {
        r = Math.min(r, h, w / 2);
        return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
    };

    function weekly(host) {
        const rows = data.weekly,
            width = host.clientWidth,
            height = 290,
            left = 52,
            right = 14,
            top = 30,
            bottom = 28;
        const max = Math.max(
                ...rows.map((r) =>
                    Math.max(
                        r.cap,
                        kinds.reduce((sum, kind) => sum + r[kind], 0),
                    ),
                ),
                1,
            ),
            step = niceStep(max, 4),
            limit = Math.ceil(max / step) * step;
        const y = (value) => top + (height - top - bottom) * (1 - value / limit),
            slot = (width - left - right) / rows.length,
            bar = Math.min(24, slot * 0.68);
        const svg = svgNode('svg', { width, height, viewBox: `0 0 ${width} ${height}` });
        for (let value = 0; value <= limit; value += step)
            svg.append(
                svgNode('line', {
                    x1: left,
                    x2: width - right,
                    y1: y(value),
                    y2: y(value),
                    class: value ? 'grid' : 'base',
                }),
                svgNode('text', { x: left - 8, y: y(value) + 4, 'text-anchor': 'end' }, compact(value)),
            );
        const every = Math.ceil(rows.length / Math.max(1, Math.floor((width - left - right) / 58)));
        rows.forEach((row, i) => {
            const center = left + slot * (i + 0.5),
                present = kinds.filter((kind) => row[kind]),
                group = svgNode('g', { class: 'week', tabindex: 0, role: 'img' });
            const total = kinds.reduce((sum, kind) => sum + row[kind], 0);
            let level = 0;
            present.forEach((kind, k) => {
                const y0 = y(level),
                    y1 = y(level + row[kind]),
                    gap = k ? 2 : 0;
                level += row[kind];
                if (y0 - y1 - gap > 0.5)
                    group.append(
                        svgNode('path', {
                            d: column(center - bar / 2, y1, bar, y0 - y1 - gap, k === present.length - 1 ? 4 : 0),
                            class: 'f-' + paint(kind),
                        }),
                    );
            });
            group.append(
                svgNode('rect', {
                    x: left + slot * i,
                    y: top,
                    width: slot,
                    height: height - top - bottom,
                    class: 'hit',
                }),
            );
            const share = row.cap ? Math.round((100 * total) / row.cap) : 0;
            group.setAttribute('aria-label', `${row.full}: ${number(total)} saat, kapasitenin yüzde ${share}`);
            interactive(group, row.full, [
                ['%' + share, 'doluluk'],
                ...present.map((kind) => [number(row[kind]) + ' sa', data.types[kind], paint(kind)]),
                [number(row.cap) + ' sa', 'Kapasite', 'cap'],
            ]);
            svg.append(group);
            if (i % every === 0)
                svg.append(svgNode('text', { x: center, y: height - 8, 'text-anchor': 'middle' }, row.label));
        });
        // Capacity follows the seasonal weekly limits, so it is a stepped line.
        let path = '';
        rows.forEach((row, i) => {
            path += `${i ? 'V' + y(row.cap) : 'M' + left + ',' + y(row.cap)}H${left + slot * (i + 1)}`;
        });
        const last = rows.at(-1).cap;
        svg.append(
            svgNode('path', { d: path, class: 'cap' }),
            svgNode(
                'text',
                { x: width - right, y: y(last) - 7, 'text-anchor': 'end', class: 'strong' },
                `Kapasite ${number(last)} sa`,
            ),
        );
        host.replaceChildren(svg);
    }
    function spread(host) {
        const rows = data.spread,
            width = host.clientWidth,
            height = 236,
            top = 24,
            bottom = 44,
            max = Math.max(...rows.map((r) => r.value), 1),
            slot = width / rows.length,
            all = rows.reduce((sum, r) => sum + r.value, 0);
        const svg = svgNode('svg', { width, height, viewBox: `0 0 ${width} ${height}` });
        svg.append(svgNode('line', { x1: 0, x2: width, y1: height - bottom, y2: height - bottom, class: 'base' }));
        rows.forEach((row, i) => {
            const center = slot * (i + 0.5),
                bar = 24,
                h = ((height - top - bottom) * row.value) / max,
                y = height - bottom - h,
                group = svgNode('g', {
                    tabindex: 0,
                    role: 'img',
                    'aria-label': `${row.name}: ${number(row.value)} kişi`,
                });
            if (h)
                group.append(
                    svgNode('path', {
                        d: column(center - bar / 2, y, bar, h, 4),
                        class: i === rows.length - 1 ? 'f-over' : 'f-final',
                    }),
                );
            group.append(
                svgNode('text', { x: center, y: y - 7, 'text-anchor': 'middle', class: 'strong' }, number(row.value)),
                svgNode('rect', { x: slot * i, y: 0, width: slot, height: height - bottom, class: 'hit' }),
            );
            const words = row.name.split(' '),
                lines = slot < 105 && words.length > 1 ? [words[0], words.slice(1).join(' ')] : [row.name];
            lines.forEach((text, k) =>
                group.append(
                    svgNode(
                        'text',
                        { x: center, y: height - bottom + 17 + k * 14, 'text-anchor': 'middle' },
                        (i === rows.length - 1 && !k ? '▲ ' : '') + text,
                    ),
                ),
            );
            interactive(group, row.name, [
                [number(row.value), 'kişi'],
                ['%' + Math.round((100 * row.value) / (all || 1)), 'ekibin payı'],
            ]);
            svg.append(group);
        });
        host.replaceChildren(svg);
    }
    for (const item of document.querySelectorAll('[data-tip]'))
        interactive(item, item.dataset.tipMore, [[item.dataset.tip, '']]);
    for (const [id, draw] of [
        ['exec-weekly', weekly],
        ['exec-spread', spread],
    ]) {
        const host = byId(id);
        let width = 0;
        new ResizeObserver(() => {
            if (host.clientWidth && host.clientWidth !== width) {
                width = host.clientWidth;
                draw(host);
            }
        }).observe(host);
    }
    addEventListener('scroll', hideTip, { passive: true, capture: true });
});
