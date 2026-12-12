// DRP.DocumentForm - a full-page document: header fields plus an editable table of lines.
// Used for stock entries now and for purchase orders, quotations and invoices later.
//
//   const doc = new DRP.DocumentForm({
//       header: [ ...field list, see components/fields.js ],
//       headerValues: { entry_date: '2026-12-11' },
//       lineColumns: [
//           { name: 'item_id', label: 'Item', type: 'lookup', required: true, width: '24rem',
//             lookup: { url, labelOf, subOf, valueOf, allowFree, params: (row, header) => ({}) },
//             onSelect: (selectedRecord, row) => { row.set('unit_cost', selectedRecord.cost); } },
//           { name: 'quantity', label: 'Quantity', type: 'number', required: true, step: '0.001' },
//           { name: 'batch_number', label: 'Batch', type: 'text' },
//       ],
//       lines: [ { item_id: {id, label}, quantity: 2 } ],     // initial lines (lookup values as {id, label})
//       footer: (lines) => Node,                               // optional totals, redrawn on every change
//   });
//   container.append(doc.node);
//   const data = doc.collect();   // { header, lines } or null when something required is empty
//
// A line object passed to callbacks has: get(name), set(name, value), enable(name, boolean), data (free storage).
DRP.DocumentForm = class {
    constructor(config) {
        this.cfg = config;
        this.rows = [];
        this.header = new DRP.Fields(config.header, config.headerValues || {});

        this.body = DRP.el('tbody');
        const head = DRP.el('tr', {}, config.lineColumns.filter((c) => !c.hidden).map(
            (c) => DRP.el('th', { scope: 'col', class: c.class, style: c.width ? 'min-width:' + c.width : null, text: c.label + (c.required ? ' *' : '') })));
        if (!config.fixedLines) head.append(DRP.el('th', { scope: 'col' }, DRP.el('span', { class: 'visually-hidden', text: 'Remove line' })));

        const addBtn = config.fixedLines ? DRP.el('span') : DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary btn-sm',
            onClick: () => { this.addLine(); this._changed(); } }, [DRP.icon('plus'), ' Add line']);
        this.footerBox = DRP.el('div', { class: 'drp-doc-footer' });
        this.message = DRP.el('div', { class: 'alert alert-danger d-none mb-0', role: 'alert' });

        this.node = DRP.el('div', { class: 'd-flex flex-column gap-4' }, [
            DRP.el('div', { class: 'card' }, DRP.el('div', { class: 'card-body' }, this.header.node)),
            DRP.el('div', { class: 'card' }, [
                DRP.el('div', { class: 'drp-lines' }, DRP.el('table', { class: 'table align-middle mb-0' }, [DRP.el('thead', {}, head), this.body])),
                DRP.el('div', { class: 'd-flex align-items-start justify-content-between flex-wrap gap-3 p-3' }, [addBtn, this.footerBox]),
            ]),
            this.message,
        ]);

        (config.lines && config.lines.length ? config.lines : [{}]).forEach((values) => this.addLine(values));
        this._changed();
    }

    headerValues() { return this.header.read(); }

    addLine(values = {}) {
        const row = { cells: {}, data: Object.assign({}, values.__data || {}), node: DRP.el('tr') };
        row.get = (name) => row.cells[name].read();
        row.set = (name, value) => row.cells[name].write(value);
        row.enable = (name, enabled) => row.cells[name].enable(enabled);

        this.cfg.lineColumns.forEach((column) => {
            const cell = this._cell(column, row, values[column.name]);
            row.cells[column.name] = Object.assign({ column }, cell);
            if (!column.hidden) row.node.append(DRP.el('td', { class: column.class }, cell.node));
        });

        if (!this.cfg.fixedLines) {
            const remove = DRP.el('button', { type: 'button', class: 'btn btn-icon is-danger', 'aria-label': 'Remove line', title: 'Remove line' }, DRP.icon('x'));
            remove.addEventListener('click', () => {
                if (this.rows.length === 1) return;
                Object.values(row.cells).forEach((c) => c.destroy && c.destroy());
                row.node.remove();
                this.rows = this.rows.filter((r) => r !== row);
                this._changed();
            });
            row.node.append(DRP.el('td', { class: 'text-end' }, remove));
        }

        this.rows.push(row);
        this.body.append(row.node);
        return row;
    }

    _cell(column, row, initial) {
        const changed = () => { this._changed(); };
        const label = column.label;

        if (column.type === 'lookup') {
            const lookup = new DRP.Lookup(Object.assign({ ariaLabel: label }, column.lookup, {
                value: initial,
                params: () => (column.lookup.params ? column.lookup.params(row, this.headerValues()) : {}),
                onSelect: (record) => { row.data[column.name] = record; if (column.onSelect) column.onSelect(record, row); changed(); },
            }));
            if (initial && initial.record) row.data[column.name] = initial.record;
            return {
                node: lookup.node, input: lookup.input, read: () => lookup.value,
                write: (value) => { lookup.setValue(value); },
                enable: (enabled) => { lookup.input.disabled = !enabled; if (!enabled) lookup.setValue(null); },
                destroy: () => lookup.destroy(),
            };
        }

        if (column.type === 'select') {
            const select = DRP.el('select', { class: 'form-select', 'aria-label': label },
                [DRP.el('option', { value: '', text: column.placeholder || 'None' })].concat(
                    (column.options || []).map((o) => DRP.el('option', { value: String(o.value), text: o.label }))));
            select.value = initial === null || initial === undefined ? '' : String(initial);
            select.addEventListener('change', changed);
            return {
                node: select, input: select,
                read: () => (select.value === '' ? null : Number(select.value)),
                write: (value) => { select.value = value === null || value === undefined ? '' : String(value); changed(); },
                enable: (enabled) => { select.disabled = !enabled; },
            };
        }

        if (column.type === 'computed') {
            // Shows a value worked out from the rest of the line; it is never sent to the server.
            const output = DRP.el('span', { class: 'drp-computed' });
            const input = DRP.el('input', { type: 'hidden' });
            return {
                node: output, input, read: () => null, write: () => {}, enable: () => {},
                refresh: () => { const value = column.compute(row); output.textContent = value === null || value === undefined ? '' : value; },
            };
        }

        const input = DRP.el('input', {
            type: column.type || 'text', class: 'form-control', 'aria-label': label, autocomplete: 'off',
            step: column.step, min: column.min, maxlength: column.maxlength, placeholder: column.placeholder,
        });
        input.value = initial === undefined || initial === null ? '' : initial;
        input.addEventListener('input', changed);
        return {
            node: input, input,
            read: () => {
                if (column.type === 'number') return input.value === '' ? null : Number(input.value);
                return input.value.trim() || (column.type === 'date' ? null : '');
            },
            write: (value) => { input.value = value === null || value === undefined ? '' : value; changed(); },
            enable: (enabled) => { input.disabled = !enabled; if (!enabled) input.value = ''; },
        };
    }

    _changed() {
        this.rows.forEach((row) => Object.values(row.cells).forEach((cell) => cell.refresh && cell.refresh()));
        if (this.cfg.footer) this.footerBox.replaceChildren(this.cfg.footer(this.rows));
    }

    showError(text) {
        this.message.textContent = text;
        this.message.classList.toggle('d-none', !text);
        if (text) this.message.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    }

    // { header, lines } or null when a required header field or line value is empty.
    collect() {
        this.showError('');
        const header = this.header.collect();
        let valid = Boolean(header);
        const lines = this.rows.map((row) => {
            const values = {};
            Object.entries(row.cells).forEach(([name, cell]) => {
                const value = cell.read();
                values[name] = value;
                const missing = value === null || value === '';
                const required = cell.column.required && !cell.input.disabled && cell.column.type !== 'computed';
                if (required && missing) { valid = false; cell.input.classList.add('is-invalid'); }
                else cell.input.classList.remove('is-invalid');
            });
            return values;
        });
        if (!valid) { this.showError('Please fill in the required fields.'); return null; }
        return { header, lines };
    }
};
