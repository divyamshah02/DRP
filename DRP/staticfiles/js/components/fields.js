// DRP.Fields - turns a field list into form controls. Used by DRP.openForm (dialogs) and
// DRP.DocumentForm (full-page documents).
//
//   const fields = new DRP.Fields([
//       { name: 'name', label: 'Name', type: 'text', required: true, col: 6 },
//       { name: 'category', label: 'Category', type: 'select', options: [{ value: 1, label: 'Raw' }] },
//       { name: 'roles', label: 'Roles', type: 'checklist', options: [...] },
//       { name: 'vendor', label: 'Vendor', type: 'lookup', lookup: { url, labelOf } },
//       { type: 'heading', label: 'Access' },
//   ], { name: 'Initial value' });
//   container.append(fields.node);
//   const values = fields.collect();   // null when a required field is empty (and marks it)
//
// Types: content (a node from field.render()), text, email, password, tel, number, date, time, textarea, select, checkbox, checklist, lookup, file, heading.
// A file field reads as the chosen File (or null); send it with DRP.upload().
// Select options may carry any value type; '' means "none" and is read as null.
DRP.Fields = class {
    constructor(fields, values = {}) {
        this.controls = {};
        this.node = DRP.el('div', { class: 'row g-3' });
        const uid = 'f' + Math.random().toString(36).slice(2, 8);

        fields.forEach((field, index) => {
            if (field.hidden) return;
            const id = uid + '-' + index;

            if (field.type === 'content') {
                this.node.append(DRP.el('div', { class: 'col-12' }, field.render()));
                return;
            }

            if (field.type === 'heading') {
                this.node.append(DRP.el('div', { class: 'col-12' }, DRP.el('p', { class: 'drp-form-section', text: field.label })));
                return;
            }

            const initial = values[field.name] !== undefined ? values[field.name] : field.value;
            const wrapper = DRP.el('div', { class: 'col-md-' + (field.col || 6) + ' col-12' });
            const control = this._build(field, id, initial, wrapper);
            if (field.help) wrapper.append(DRP.el('div', { class: 'form-text', text: field.help }));
            this.node.append(wrapper);
            this.controls[field.name] = Object.assign({ field }, control);
        });
    }

    _build(field, id, initial, wrapper) {
        const label = field.label + (field.required ? ' *' : '');
        const feedback = DRP.el('div', { class: 'invalid-feedback', text: 'This field is required.' });

        if (field.type === 'checkbox') {
            const input = DRP.el('input', { type: 'checkbox', class: 'form-check-input', id: id, disabled: field.disabled });
            input.checked = Boolean(initial);
            wrapper.append(DRP.el('div', { class: 'form-check' }, [input, DRP.el('label', { class: 'form-check-label', for: id, text: field.label })]));
            return { input, read: () => input.checked };
        }

        if (field.type === 'checklist') {
            const chosen = new Set((initial || []).map(String));
            const boxes = (field.options || []).map(function (option, i) {
                const boxId = id + '-' + i;
                const box = DRP.el('input', { type: 'checkbox', class: 'form-check-input', id: boxId });
                box.checked = chosen.has(String(option.value));
                return { option, box, node: DRP.el('div', { class: 'form-check' }, [box, DRP.el('label', { class: 'form-check-label', for: boxId, text: option.label })]) };
            });
            const input = DRP.el('div', { class: 'drp-checklist', role: 'group', 'aria-labelledby': id + '-label' },
                boxes.length ? boxes.map((b) => b.node) : DRP.el('span', { class: 'text-muted small', text: 'Nothing to choose from yet.' }));
            wrapper.append(DRP.el('span', { class: 'form-label d-block', id: id + '-label', text: field.label }), input);
            return { input, read: () => boxes.filter((b) => b.box.checked).map((b) => b.option.value) };
        }

        wrapper.append(DRP.el('label', { class: 'form-label', for: id, text: label }));

        if (field.type === 'lookup') {
            const lookup = new DRP.Lookup(Object.assign({ id: id, placeholder: field.placeholder }, field.lookup, { value: initial }));
            wrapper.append(lookup.node, feedback);
            return { input: lookup.input, read: () => lookup.value, lookup };
        }

        // A dropdown with a search box for choosing several options (people, branches...). Chosen ones show as removable chips.
        if (field.type === 'multiselect') {
            const options = field.options || [];
            const chosen = new Map(options.filter((o) => (initial || []).map(String).includes(String(o.value))).map((o) => [String(o.value), o]));
            const chips = DRP.el('span', { class: 'd-contents' });
            const search = DRP.el('input', { type: 'text', class: 'drp-ms-search', id: id, placeholder: field.placeholder || 'Search and choose', autocomplete: 'off',
                role: 'combobox', 'aria-expanded': 'false', 'aria-controls': id + '-list', 'aria-autocomplete': 'list' });
            const list = DRP.el('div', { class: 'drp-ms-panel', id: id + '-list', role: 'listbox', 'aria-multiselectable': 'true', hidden: true });
            const box = DRP.el('div', { class: 'form-control drp-ms-box', onClick: () => search.focus() }, [chips, search]);
            const holder = DRP.el('div', { class: 'drp-ms position-relative' }, [box, list]);

            const open = (state) => { list.hidden = !state; search.setAttribute('aria-expanded', state ? 'true' : 'false'); };
            const drawChips = () => {
                chips.replaceChildren(...Array.from(chosen.values()).map((o) => DRP.el('span', { class: 'drp-badge drp-badge-primary drp-ms-chip' }, [
                    o.label,
                    DRP.el('button', { type: 'button', class: 'btn-close btn-close-sm', 'aria-label': 'Remove ' + o.label, onClick: (event) => { event.stopPropagation(); chosen.delete(String(o.value)); drawChips(); drawList(); } }),
                ])));
            };
            const drawList = () => {
                const text = search.value.trim().toLowerCase();
                const shown = options.filter((o) => !text || o.label.toLowerCase().includes(text));
                list.replaceChildren(...(shown.length ? shown.map((o) => {
                    const on = chosen.has(String(o.value));
                    return DRP.el('button', { type: 'button', class: 'drp-ms-option' + (on ? ' is-on' : ''), role: 'option', 'aria-selected': on ? 'true' : 'false', onClick: () => {
                        if (on) chosen.delete(String(o.value)); else chosen.set(String(o.value), o);
                        drawChips(); drawList(); search.focus();
                    } }, [DRP.icon(on ? 'check' : 'plus'), o.label]);
                }) : [DRP.el('div', { class: 'drp-ms-empty text-muted small', text: options.length ? 'No match.' : 'Nothing to choose from yet.' })]));
            };
            search.addEventListener('focus', () => { drawList(); open(true); });
            search.addEventListener('input', () => { drawList(); open(true); });
            search.addEventListener('keydown', (event) => {
                if (event.key === 'Escape' && !list.hidden) { event.stopPropagation(); open(false); }
                if (event.key === 'Backspace' && !search.value && chosen.size) { chosen.delete(Array.from(chosen.keys()).pop()); drawChips(); drawList(); }
                if (event.key === 'Enter') { event.preventDefault(); const first = list.querySelector('.drp-ms-option'); if (first && search.value.trim()) first.click(); }
            });
            document.addEventListener('click', (event) => { if (!holder.contains(event.target)) open(false); });
            drawChips();
            wrapper.append(holder, feedback);
            return { input: search, read: () => Array.from(chosen.values()).map((o) => o.value) };
        }

        if (field.type === 'select') {
            const input = DRP.el('select', { class: 'form-select', id: id, disabled: field.disabled },
                [DRP.el('option', { value: '', text: field.placeholder || 'None' })].concat(
                    (field.options || []).map((o) => DRP.el('option', { value: String(o.value), text: o.label }))));
            input.value = initial === null || initial === undefined ? '' : String(initial);
            wrapper.append(input, feedback);
            return {
                input,
                read: function () {
                    if (input.value === '') return null;
                    const match = (field.options || []).find((o) => String(o.value) === input.value);
                    return match ? match.value : input.value;
                },
            };
        }

        if (field.type === 'textarea') {
            const input = DRP.el('textarea', { class: 'form-control', id: id, rows: 3, disabled: field.disabled, maxlength: field.maxlength });
            input.value = initial || '';
            wrapper.append(input, feedback);
            return { input, read: () => input.value.trim() };
        }

        if (field.type === 'file') {
            const input = DRP.el('input', { type: 'file', class: 'form-control', id: id, accept: field.accept, disabled: field.disabled });
            wrapper.append(input, feedback);
            return { input, read: () => (input.files && input.files.length ? input.files[0] : null) };
        }

        const type = field.type || 'text';
        const input = DRP.el('input', {
            type: type, class: 'form-control', id: id, placeholder: field.placeholder,
            autocomplete: field.autocomplete || (type === 'password' ? 'new-password' : 'off'),
            disabled: field.disabled, maxlength: field.maxlength, step: field.step, min: field.min,
        });
        input.value = initial === null || initial === undefined ? '' : initial;
        wrapper.append(input, feedback);
        return {
            input,
            read: function () {
                if (type === 'password') return input.value;
                if (type === 'number') return input.value === '' ? null : Number(input.value);
                if (type === 'date') return input.value === '' ? null : input.value;
                return input.value.trim();
            },
        };
    }

    // Current values, without validation.
    read() {
        const values = {};
        Object.entries(this.controls).forEach(([name, control]) => { values[name] = control.read(); });
        return values;
    }

    // Values, or null when a required field is empty (those fields are marked).
    collect() {
        const values = this.read();
        let valid = true;
        Object.entries(this.controls).forEach(([name, control]) => {
            const empty = values[name] === null || values[name] === '';
            if (control.field.required && empty) { valid = false; control.input.classList.add('is-invalid'); }
            else if (control.input.classList) control.input.classList.remove('is-invalid');
        });
        return valid ? values : null;
    }
};
