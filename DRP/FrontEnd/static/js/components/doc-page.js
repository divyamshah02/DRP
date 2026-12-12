// Config-driven pages for business documents (purchase orders, quotations, invoices...).
//
//   DRP.DocumentDetail  - read a document, with its actions and related documents
//   DRP.DocumentFormPage - create or edit a draft (wraps DRP.DocumentForm)
//
// Pages are rendered into templates/document_detail.html and templates/document_form.html.

// ---- Status badges ---------------------------------------------------------
DRP.statusBadge = function (status, label, overrides) {
    const kinds = Object.assign({
        draft: null, submitted: 'warning', approved: 'primary', accepted: 'primary', ordered: 'primary',
        partially_received: 'warning', received: 'success', posted: 'success', closed: 'success',
        rejected: 'danger', cancelled: 'danger',
        sent: 'warning', confirmed: 'primary', partially_delivered: 'warning', delivered: 'success',
        issued: 'primary', partially_paid: 'warning', paid: 'success', available: 'success', assigned: 'primary', in_repair: 'warning', retired: null, lost: 'danger', credited: 'primary',
    }, overrides || {});
    return DRP.badge(label || status, kinds[status] || null);
};

// A table cell showing a document number as a link to its page.
DRP.docLink = function (text, href) {
    return DRP.el('a', { href: href, class: 'font-monospace drp-cell-title', text: text });
};

// ---- Detail page -----------------------------------------------------------
//   new DRP.DocumentDetail({
//       api: DRP.ctx.urls.proc_orders, id: 5,
//       backUrl: '/procurement/orders/', backLabel: 'Purchase orders',
//       eyebrow: (doc) => 'Purchase order', title: (doc) => doc.number,
//       status: (doc) => DRP.statusBadge(doc.status, doc.status_label),
//       facts: (doc) => [['Vendor', doc.vendor_name], ['Date', DRP.fmt.dateOnly(doc.order_date)]],
//       lineColumns: [{ label: 'Item', render: (line, doc) => Node|string, class: 'drp-num' }],   // hideLines: true leaves the table out
//       totals: (doc) => [['Subtotal', DRP.fmt.money(doc.subtotal)], ...],
//       notes: (doc) => doc.notes,
//       actions: (doc) => [{ label, icon, kind: 'primary'|'outline'|'danger', href, run: () => request,
//                            confirm: { title, message, confirmText, danger }, success: 'Done.' }],
//       related: [{ title, load: async (doc) => rows, columns: [{ label, render }] }],
//   });
DRP.DocumentDetail = class {
    constructor(config) {
        this.cfg = config;
        this.doc = null;
        document.getElementById('btn-retry').addEventListener('click', () => this.load());
        this._showNotice();
        this.load();
    }

    _showNotice() {
        const text = new URLSearchParams(window.location.search).get('notice');
        const box = document.getElementById('detail-notice');
        if (text) { box.textContent = text; box.classList.remove('d-none'); }
    }

    _state(name) {
        ['loading', 'error', 'content'].forEach((state) => {
            document.getElementById('state-' + state).classList.toggle('d-none', state !== name);
        });
    }

    async load() {
        this._state('loading');
        const [ok, result] = await DRP.request('GET', this.cfg.api + this.cfg.id + '/');
        if (!ok) { document.getElementById('error-text').textContent = DRP.errorText(result); this._state('error'); return; }
        this.doc = result.data;
        this.approval = null;
        this.render();
        this._state('content');
        this.renderRelated();
        this.loadPlatformPanels();
    }

    render() {
        const doc = this.doc;
        const cfg = this.cfg;
        document.getElementById('doc-eyebrow').textContent = cfg.eyebrow(doc);
        document.getElementById('doc-title').textContent = cfg.title(doc);
        document.getElementById('doc-status').replaceChildren(cfg.status(doc));
        document.title = cfg.title(doc) + ' | ' + document.title.split('|').pop().trim();

        document.getElementById('doc-facts').replaceChildren(...cfg.facts(doc)
            .filter(function (pair) { return pair !== null; })
            .map(function (pair) {
                return DRP.el('div', {}, [DRP.el('dt', { text: pair[0] }), DRP.el('dd', { text: pair[1] || '—' })]);
            }));

        document.getElementById('doc-lines-card').classList.toggle('d-none', Boolean(cfg.hideLines));
        if (cfg.linesTitle) document.getElementById('doc-lines-title').textContent = cfg.linesTitle;
        const lines = doc.lines || [];
        document.getElementById('doc-lines-head').replaceChildren(...cfg.lineColumns.map(function (column) {
            return DRP.el('th', { scope: 'col', class: column.class, text: column.label });
        }));
        document.getElementById('doc-lines-body').replaceChildren(...lines.map(function (line) {
            return DRP.el('tr', {}, cfg.lineColumns.map(function (column) {
                const value = column.render(line, doc);
                return DRP.el('td', { class: column.class }, value instanceof Node ? value : document.createTextNode(value === null || value === undefined || value === '' ? '—' : value));
            }));
        }));

        const totals = cfg.totals ? cfg.totals(doc) : [];
        document.getElementById('doc-totals').replaceChildren(...totals.map(function (pair, index) {
            const last = index === totals.length - 1;
            return DRP.el('div', { class: 'd-flex justify-content-between gap-4' + (last ? ' fw-semibold border-top pt-2 mt-1' : '') }, [
                DRP.el('span', { class: last ? '' : 'text-muted', text: pair[0] }), DRP.el('span', { class: 'drp-num', text: pair[1] })]);
        }));

        const notes = cfg.notes ? cfg.notes(doc) : '';
        document.getElementById('doc-notes').textContent = notes ? 'Notes: ' + notes : '';
        this.renderActions();
    }

    // The approval panel and the attachments sit under the facts and the related lists.
    async loadPlatformPanels() {
        const cfg = this.cfg;
        const reload = () => this.load();
        if (cfg.approvalType) {
            const [ok, result] = await DRP.request('GET', DRP.url(DRP.ctx.urls.core_approvals + 'for-document/', { type: cfg.approvalType, id: this.doc.id }));
            this.approval = ok ? result.data : null;
            const panel = DRP.approvalPanel(this.approval, { type: cfg.approvalType, id: this.doc.id, number: this.doc.number || cfg.title(this.doc), reload: reload });
            document.getElementById('doc-approval').replaceChildren(...(panel ? [panel] : []));
            this.renderActions();
        }
        if (cfg.attachments !== false && cfg.api && DRP.can('core.document.view')) {
            const type = cfg.api.replace(/^\/+|\/+$/g, '');
            DRP.attachments(document.getElementById('doc-attachments'), { type: type, id: this.doc.id, label: this.doc.number || cfg.title(this.doc) });
        }
    }

    renderActions() {
        const gated = this.approval && this.approval.applies;     // a workflow covers it: the direct route is closed
        const actions = (this.cfg.actions ? this.cfg.actions(this.doc) : []).filter(function (a) { return a.show !== false && !(gated && a.gated); });
        document.getElementById('doc-actions').replaceChildren(...actions.map((action) => {
            const kind = { primary: 'btn-primary', danger: 'btn-outline-danger' }[action.kind] || 'btn-outline-secondary';
            const children = [action.icon ? DRP.icon(action.icon) : null, ' ' + action.label];
            if (action.href) return DRP.el('a', { class: 'btn ' + kind, href: action.href }, children);
            return DRP.el('button', { type: 'button', class: 'btn ' + kind, onClick: () => this.perform(action) }, children);
        }));
    }

    async perform(action) {
        if (action.confirm) {
            const confirmed = await DRP.confirm(Object.assign({ confirmText: action.label }, action.confirm));
            if (!confirmed) return;
        }
        const [ok, result] = await action.run(this.doc);
        if (!ok) { if (!(result && result.cancelled)) DRP.toast(DRP.errorText(result), 'danger'); return; }
        if (action.redirect) { window.location.href = action.redirect(result.data); return; }
        if (action.success) DRP.toast(action.success);
        this.load();
    }

    async renderRelated() {
        const box = document.getElementById('doc-related');
        box.replaceChildren();
        for (const section of this.cfg.related || []) {
            if (section.show && !section.show(this.doc)) continue;
            const rows = await section.load(this.doc);
            if (!rows.length) continue;
            box.append(DRP.el('div', { class: 'card mt-4' }, [
                DRP.el('div', { class: 'card-header', text: section.title }),
                DRP.el('div', { class: 'drp-table-wrap' }, DRP.el('table', { class: 'table align-middle mb-0' }, [
                    DRP.el('thead', {}, DRP.el('tr', {}, section.columns.map(function (c) { return DRP.el('th', { scope: 'col', class: c.class, text: c.label }); }))),
                    DRP.el('tbody', {}, rows.map(function (row) {
                        return DRP.el('tr', {}, section.columns.map(function (c) {
                            const value = c.render(row);
                            return DRP.el('td', { class: c.class }, value instanceof Node ? value : document.createTextNode(value || '—'));
                        }));
                    })),
                ])),
            ]));
        }
    }
};

// ---- Form page -------------------------------------------------------------
//   new DRP.DocumentFormPage({
//       api, id, backUrl, detailUrl: (saved) => '/procurement/orders/' + saved.id + '/',
//       heading: (doc) => doc ? 'Edit ' + doc.number : 'New purchase order', subtitle: '...',
//       prepare: async (params, doc) => context,                 // options the form needs
//       header: (context) => [fields], headerValues: (doc, params, context) => ({}),
//       lineColumns: (context) => [columns], lines: (doc, params, context) => [rows],
//       toPayload: (header, lines, doc) => payload,
//       footer: (rows, context) => Node,
//       buttons: [{ label: 'Save and submit', primary: true, then: (saved) => request }],  // after the draft is saved
//   });
DRP.DocumentFormPage = class {
    constructor(config) {
        this.cfg = config;
        this.params = new URLSearchParams(window.location.search);
        this.start();
    }

    _state(name) {
        document.getElementById('state-loading').classList.toggle('d-none', name !== 'loading');
        document.getElementById('state-error').classList.toggle('d-none', name !== 'error');
        document.getElementById('doc-form').classList.toggle('d-none', name !== 'form');
        document.getElementById('form-actions').classList.toggle('d-none', name !== 'form');
    }

    async start() {
        const cfg = this.cfg;
        this._state('loading');
        this.doc = null;

        if (cfg.id) {
            const [ok, result] = await DRP.request('GET', cfg.api + cfg.id + '/');
            if (!ok) return this._fail(DRP.errorText(result));
            this.doc = result.data;
            if (cfg.editable && !cfg.editable(this.doc)) { window.location.href = cfg.detailUrl(this.doc); return; }
        }

        try {
            this.context = cfg.prepare ? await cfg.prepare(this.params, this.doc) : {};
        } catch (error) {
            return this._fail(error.message || 'Could not load this page.');
        }

        document.getElementById('form-title').textContent = cfg.heading(this.doc);
        document.getElementById('form-subtitle').textContent = cfg.subtitle || '';
        this.form = new DRP.DocumentForm({
            header: cfg.header(this.context, this.doc),
            headerValues: cfg.headerValues ? cfg.headerValues(this.doc, this.params, this.context) : {},
            lineColumns: cfg.lineColumns(this.context, this.doc),
            lines: cfg.lines ? cfg.lines(this.doc, this.params, this.context) : [],
            footer: cfg.footer ? (rows) => cfg.footer(rows, this.context) : null,
            fixedLines: Boolean(cfg.fixedLines),
        });
        document.getElementById('doc-form').replaceChildren(this.form.node);
        if (cfg.ready) cfg.ready(this.form, this.context);
        this.renderButtons();
        this._state('form');
    }

    _fail(message) {
        document.getElementById('error-text').textContent = message;
        this._state('error');
    }

    renderButtons() {
        const cfg = this.cfg;
        const cancelUrl = this.doc ? cfg.detailUrl(this.doc) : cfg.backUrl;
        const buttons = [
            DRP.el('a', { class: 'btn btn-outline-secondary', href: cancelUrl, text: 'Cancel' }),
            DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary', 'data-save': '1', onClick: () => this.save(null) }, cfg.saveLabel || 'Save draft'),
        ];
        (cfg.buttons || []).filter((b) => !b.show || b.show()).forEach((button) => {
            buttons.push(DRP.el('button', { type: 'button', class: 'btn ' + (button.primary ? 'btn-primary' : 'btn-outline-secondary'),
                'data-save': '1', onClick: () => this.save(button) }, [button.icon ? DRP.icon(button.icon) : null, ' ' + button.label]));
        });
        document.getElementById('form-actions').replaceChildren(...buttons);
    }

    _busy(busy) {
        document.querySelectorAll('#form-actions [data-save]').forEach((b) => { b.disabled = busy; });
    }

    async save(button) {
        const data = this.form.collect();
        if (!data) return;
        const payload = this.cfg.toPayload(data.header, data.lines, this.doc);

        this._busy(true);
        const [ok, result] = this.doc
            ? await DRP.request('PUT', this.cfg.api + this.doc.id + '/', payload)
            : await DRP.request('POST', this.cfg.api, payload);
        if (!ok) { this._busy(false); this.form.showError(DRP.errorText(result)); return; }

        const saved = result.data;
        let notice = this.cfg.saveLabel ? 'Saved.' : 'Draft saved.';
        if (button && button.then) {
            const [done, thenResult] = await button.then(saved);
            notice = done ? button.notice : 'Saved as a draft, but: ' + DRP.errorText(thenResult);
        }
        window.location.href = this.cfg.detailUrl(saved) + '?notice=' + encodeURIComponent(notice);
    }
};

// ---- Line helpers shared by purchase and sales documents ---------------------
// Form columns for the lines of a document.
//   priced: true adds price, discount and tax columns and a line total
//   taxRates: [{ value, label, rate }] from the tax-rate API
//   salePrices: true fills the unit price from the item's selling price
DRP.lineColumns = function (options) {
    const priced = Boolean(options.priced);
    const useItems = DRP.hasModule('inventory') && DRP.can('inventory.item.view');
    const columns = [];

    if (useItems) {
        columns.push({
            name: 'item_id', label: 'Item', type: 'lookup', width: '14rem',
            lookup: {
                url: DRP.ctx.urls.inv_items, params: function () { return { active: 'true' }; },
                labelOf: function (r) { return r.sku + ' · ' + r.name; },
                subOf: function (r) { return (r.category_name ? r.category_name + ' · ' : '') + r.unit; },
            },
            onSelect: function (record, row) {
                if (!row.get('description')) row.set('description', record.name);
                row.set('unit', record.unit);
                if (options.salePrices && Number(record.sale_price) && !row.get('unit_price')) row.set('unit_price', Number(record.sale_price));
            },
        });
    }
    columns.push({ name: 'description', label: useItems ? 'Description' : 'Item or description', type: 'text', required: !useItems, maxlength: 255, width: '13rem' });
    columns.push({ name: 'unit', label: 'Unit', type: 'text', maxlength: 20, width: '5rem' });
    columns.push({ name: 'quantity', label: 'Quantity', type: 'number', required: true, step: '0.001', min: '0.001', class: 'drp-num', width: '6rem' });

    if (priced) {
        columns.push({ name: 'unit_price', label: 'Unit price', type: 'number', step: '0.0001', min: '0', class: 'drp-num', width: '7rem' });
        columns.push({ name: 'discount_percent', label: 'Disc. %', type: 'number', step: '0.01', min: '0', max: '100', class: 'drp-num', width: '5rem' });
        columns.push({ name: 'tax_rate_id', label: 'Tax', type: 'select', options: options.taxRates || [], placeholder: 'No tax', width: '8rem' });
        columns.push({ name: 'line_total', label: 'Total', type: 'computed', class: 'drp-num text-nowrap',
            compute: function (row) { return DRP.fmt.money(DRP.lineAmounts(row, options.taxRates).total); } });
    }
    columns.push({ name: 'remarks', label: 'Remarks', type: 'text', maxlength: 255, width: '8rem' });
    return columns;
};

// Net, tax and total of one form line, worked out the same way the server does.
DRP.lineAmounts = function (row, taxRates) {
    const quantity = row.get('quantity') || 0;
    const price = row.get('unit_price') || 0;
    const discount = row.get('discount_percent') || 0;
    const rate = (taxRates || []).find(function (r) { return r.value === row.get('tax_rate_id'); });
    const net = Math.round(quantity * price * (1 - discount / 100) * 100) / 100;
    const tax = Math.round(net * (rate ? rate.rate : 0)) / 100;
    return { net: net, tax: tax, total: net + tax };
};

// Totals box under the lines of a priced document form.
DRP.pricedFooter = function (rows, taxRates) {
    let net = 0;
    let tax = 0;
    rows.forEach(function (row) { const a = DRP.lineAmounts(row, taxRates); net += a.net; tax += a.tax; });
    const line = function (label, value, strong) {
        return DRP.el('div', { class: 'd-flex justify-content-between gap-4' + (strong ? ' fw-semibold border-top pt-2 mt-1' : '') }, [
            DRP.el('span', { class: strong ? '' : 'text-muted', text: label }), DRP.el('span', { class: 'drp-num', text: DRP.fmt.money(value) })]);
    };
    return DRP.el('div', { style: 'min-width:14rem' }, [line('Subtotal', net), line('Tax', tax), line('Total', net + tax, true)]);
};

// Server lines -> values for DocumentForm rows.
DRP.linesToForm = function (lines) {
    return (lines || []).map(function (line) {
        const values = {
            description: line.description, unit: line.unit, quantity: Number(line.quantity), remarks: line.remarks,
            unit_price: line.unit_price !== undefined ? Number(line.unit_price) : undefined,
            discount_percent: line.discount_percent !== undefined ? Number(line.discount_percent) : undefined,
            tax_rate_id: line.tax_rate || null,
        };
        if (line.item) {
            const record = { id: line.item, sku: line.item_sku, name: line.description, unit: line.unit };
            values.item_id = Object.assign({ label: line.item_sku + ' · ' + line.description, record: record }, record);
        }
        return values;
    });
};

// DocumentForm lines -> API payload (empty optional values are left out).
DRP.linesToPayload = function (lines, priced) {
    return lines.map(function (line) {
        const out = { quantity: line.quantity };
        if (line.item_id) out.item_id = line.item_id;
        if (line.description) out.description = line.description;
        if (line.unit) out.unit = line.unit;
        if (line.remarks) out.remarks = line.remarks;
        if (priced) {
            out.unit_price = line.unit_price === null ? 0 : line.unit_price;
            out.discount_percent = line.discount_percent === null ? 0 : line.discount_percent;
            out.tax_rate_id = line.tax_rate_id || null;
        }
        return out;
    });
};

// Tax rates for a form: [{ value, label, rate }].
DRP.loadTaxRates = async function () {
    if (!DRP.can('core.tax.view')) return [];
    const rows = await DRP.fetchOptions(DRP.ctx.urls.tax_rates, { active: 'true' });
    return rows.map(function (r) { return { value: r.id, label: r.name + ' (' + Number(r.rate) + '%)', rate: Number(r.rate) }; });
};

// Read-only line columns for a document page.
DRP.detailLineColumns = function (priced) {
    const columns = [
        { label: 'Item', render: function (line) {
            return DRP.el('div', {}, [DRP.el('span', { class: 'drp-cell-title', text: line.description }),
                line.item_sku ? DRP.el('span', { class: 'drp-cell-sub font-monospace', text: line.item_sku }) : null]);
        } },
        { label: 'Quantity', class: 'drp-num text-nowrap', render: function (line) { return DRP.fmt.quantity(line.quantity) + (line.unit ? ' ' + line.unit : ''); } },
    ];
    if (priced) {
        columns.push({ label: 'Unit price', class: 'drp-num', render: function (line) { return DRP.fmt.cost(line.unit_price); } });
        columns.push({ label: 'Discount', class: 'drp-num', render: function (line) { return Number(line.discount_percent) ? Number(line.discount_percent) + '%' : ''; } });
        columns.push({ label: 'Tax', class: 'drp-num', render: function (line) { return Number(line.tax_percent) ? Number(line.tax_percent) + '%' : ''; } });
        columns.push({ label: 'Total', class: 'drp-num', render: function (line) { return DRP.fmt.money(line.line_total); } });
    }
    return columns;
};

DRP.pricedTotals = function (doc) {
    return [['Subtotal', DRP.fmt.money(doc.subtotal)], ['Tax', DRP.fmt.money(doc.tax_total)], ['Total', DRP.fmt.money(doc.total)]];
};

// A vendor / customer picker field for a document header.
DRP.partyField = function (name, label, url, initial) {
    return {
        name: name, label: label, type: 'lookup', required: true, col: 3,
        lookup: { url: url, params: function () { return { active: 'true' }; }, labelOf: function (r) { return r.name; }, subOf: function (r) { return r.code; } },
        value: initial,
    };
};
