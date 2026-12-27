// Searchable person field: <div data-name="field"> becomes a text input plus a hidden input with the person's id.
const requestNode = (tag, cls, text) => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
};
const pickerSources = new Map(); // One request per address, shared by all pickers on the page.
function forgetPeople(url) {
    pickerSources.delete(url);
} // The list behind this address changed.
function personPicker(host, onChange = () => {}) {
    const input = requestNode('input', 'planner-field'),
        hidden = document.createElement('input'),
        list = requestNode('div', 'person-options');
    input.type = 'search';
    input.autocomplete = 'off';
    input.placeholder = 'İsim ara…';
    input.id = host.dataset.id || '';
    input.setAttribute('role', 'combobox');
    input.setAttribute('aria-expanded', 'false');
    if (!input.id) input.setAttribute('aria-label', 'Kişi');
    hidden.type = 'hidden';
    hidden.name = host.dataset.name || '';
    hidden.value = host.dataset.value || '';
    input.value = host.dataset.text || '';
    list.hidden = true;
    host.append(input, hidden, list);
    const close = () => {
        list.hidden = true;
        input.setAttribute('aria-expanded', 'false');
    };
    function choose(person) {
        input.value = person.name;
        hidden.value = person.id;
        close();
        onChange();
    }
    async function show() {
        const source = host.dataset.url || '/api/staffing/people';
        try {
            if (!pickerSources.has(source)) pickerSources.set(source, api(source));
            var { people } = await pickerSources.get(source);
        } catch (error) {
            pickerSources.delete(source);
            showToast(error.message);
            return;
        }
        const words = input.value.trim().toLocaleLowerCase('tr-TR').split(/\s+/);
        const found = people.filter((p) => {
            const text = `${p.name} ${p.title} ${p.units.join(' ')}`.toLocaleLowerCase('tr-TR');
            return words.every((word) => text.includes(word));
        });
        list.replaceChildren(
            ...found.slice(0, 30).map((p) => {
                const option = requestNode(
                    'button',
                    'planner-pick-option',
                    `${p.name} — ${p.title}${p.units.length ? ' · ' + p.units.join(', ') : ''}`,
                );
                option.type = 'button';
                option.addEventListener('click', () => choose(p));
                return option;
            }),
        );
        if (!found.length) list.textContent = (!input.value.trim() && host.dataset.empty) || 'Kişi bulunamadı.';
        else if (found.length > 30)
            list.append(requestNode('small', 'text-muted', `${found.length - 30} kişi daha var, yazarak daralt.`));
        list.hidden = false;
        input.setAttribute('aria-expanded', 'true');
    }
    input.addEventListener('focus', show);
    input.addEventListener('input', () => {
        const had = hidden.value;
        hidden.value = '';
        show();
        if (had) onChange();
    });
    input.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') close();
        if (event.key === 'Enter' && !list.hidden) {
            event.preventDefault();
            list.querySelector('button')?.click();
        }
        if (event.key === 'ArrowDown') {
            event.preventDefault();
            list.querySelector('button')?.focus();
        }
    });
    host.addEventListener('focusout', (event) => {
        if (!host.contains(event.relatedTarget)) close();
    });
    return {
        get value() {
            return hidden.value;
        },
        get text() {
            return input.value;
        },
        clear() {
            input.value = hidden.value = '';
        },
    };
}
// A typed name that was never picked from the list would be saved as empty; returns the warning to show instead.
function unpickedPerson(form) {
    const host = [...form.querySelectorAll('[data-person-picker]')].find(
        (node) => node.querySelector('[type=search]').value.trim() && !node.querySelector('[type=hidden]').value,
    );
    return host
        ? `"${host.querySelector('[type=search]').value.trim()}" listeden seçilmedi. Kişiyi listeden seç veya alanı boşalt.`
        : '';
}
document.addEventListener('DOMContentLoaded', () =>
    document.querySelectorAll('[data-person-picker]').forEach((host) => personPicker(host)),
);
