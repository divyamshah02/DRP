const CN_API = () => DRP.ctx.urls.sales_credit_notes;

function CreditNotesListInit() {
    new DRP.DataTable({
        el: '#credit-notes-table',
        url: CN_API(),
        searchPlaceholder: 'Search number, invoice, customer or reason',
        defaultOrdering: '-date',
        toolbarActions: [],
        filters: [
            { key: 'status', label: 'All statuses', options: [{ value: 'draft', label: 'Draft' }, { value: 'issued', label: 'Issued' }, { value: 'cancelled', label: 'Cancelled' }] },
            { key: 'date_from', label: 'From', type: 'date' },
            { key: 'date_to', label: 'To', type: 'date' },
        ],
        columns: [
            { key: 'number', label: 'Number', sort: 'number', class: 'text-nowrap', render: function (row) { return DRP.docLink(row.number, '/sales/credit-notes/' + row.id + '/'); } },
            { key: 'invoice_number', label: 'Invoice', class: 'text-nowrap', render: function (row) { return DRP.docLink(row.invoice_number, '/sales/invoices/' + row.invoice + '/'); } },
            { key: 'customer_name', label: 'Customer' },
            { key: 'credit_date', label: 'Date', sort: 'date', class: 'text-nowrap', render: function (row) { return DRP.fmt.dateOnly(row.credit_date); } },
            { key: 'reason', label: 'Reason', render: function (row) { return row.reason || '—'; } },
            { key: 'total', label: 'Total', class: 'drp-num', render: function (row) { return DRP.fmt.money(row.total); } },
            { key: 'status', label: 'Status', render: function (row) { return DRP.statusBadge(row.status, row.status_label); } },
        ],
        empty: { title: 'No credit notes yet', text: 'Open an issued invoice and choose Issue credit note to reduce what a customer owes.' },
    });
}

function CreditNoteDetailInit(id) {
    const post = function (action) { return function () { return DRP.request('POST', CN_API() + id + '/' + action + '/', {}); }; };
    new DRP.DocumentDetail({
        api: CN_API(), id: id, backUrl: '/sales/credit-notes/', backLabel: 'Credit notes',
        eyebrow: function () { return 'Credit note'; },
        title: function (doc) { return doc.number; },
        status: function (doc) { return DRP.statusBadge(doc.status, doc.status_label); },
        facts: function (doc) {
            return [
                ['Customer', doc.customer_name], ['Invoice', doc.invoice_number], ['Date', DRP.fmt.dateOnly(doc.credit_date)],
                ['Reason', doc.reason], doc.return_number ? ['Sales return', doc.return_number] : null,
                doc.issued_by_name ? ['Issued by', doc.issued_by_name + ' on ' + DRP.fmt.date(doc.issued_at)] : ['Created by', doc.created_by_name],
            ];
        },
        lineColumns: DRP.detailLineColumns(true),
        totals: DRP.pricedTotals,
        notes: function (doc) { return doc.notes; },
        actions: function (doc) {
            return [
                { label: 'Edit', icon: 'edit', href: '/sales/credit-note-form/?id=' + doc.id, show: doc.status === 'draft' && DRP.can('sales.creditnote.manage') },
                { label: 'Issue credit note', icon: 'check', kind: 'primary', show: doc.status === 'draft' && DRP.can('sales.creditnote.issue'),
                  run: post('issue'), success: 'Credit note issued.',
                  confirm: { title: 'Issue ' + doc.number + '?', message: DRP.fmt.money(doc.total) + ' comes off what the customer owes on ' + doc.invoice_number + '. It can no longer be edited.', confirmText: 'Issue credit note' } },
                { label: 'View invoice', icon: 'receipt', href: '/sales/invoices/' + doc.invoice + '/', show: DRP.can('sales.invoice.view') },
                { label: 'Print', icon: 'printer', run: function () { DRP.printDocument('sales.creditnote', doc.id); return Promise.resolve([false, { cancelled: true }]); } },
                { label: doc.status === 'draft' ? 'Discard draft' : 'Cancel credit note', icon: 'x', kind: 'danger',
                  show: ['draft', 'issued'].includes(doc.status) && DRP.can('sales.creditnote.issue'),
                  run: post('cancel'), success: 'Credit note cancelled.',
                  confirm: { title: 'Cancel ' + doc.number + '?', message: doc.status === 'draft' ? 'The draft is discarded.' : 'The amount is added back to what the customer owes on the invoice.', danger: true } },
            ];
        },
    });
}

// What a credit line adds up to, worked out as the server does.
function creditLineAmounts(line, quantity) {
    const net = Math.round(quantity * Number(line.unit_price) * (1 - Number(line.discount_percent) / 100) * 100) / 100;
    const tax = Math.round(net * Number(line.tax_percent)) / 100;
    return { net: net, tax: tax, total: net + tax };
}

function CreditNoteFormInit(id) {
    new DRP.DocumentFormPage({
        api: CN_API(), id: id, backUrl: '/sales/credit-notes/',
        detailUrl: function (doc) { return '/sales/credit-notes/' + doc.id + '/'; },
        editable: function (doc) { return doc.status === 'draft'; },
        heading: function (doc) { return doc ? 'Edit ' + doc.number : 'New credit note'; },
        subtitle: 'Credit a customer for goods returned or for a price adjustment.',
        prepare: async function (params, doc) {
            const invoiceId = doc ? doc.invoice : params.get('invoice');
            if (!invoiceId || !/^\d+$/.test(String(invoiceId))) throw new Error('Open an issued invoice and choose Issue credit note.');
            const [ok, result] = await DRP.request('GET', DRP.ctx.urls.sales_invoices + invoiceId + '/');
            if (!ok) throw new Error(DRP.errorText(result));
            const invoice = result.data;
            if (!doc && !['issued', 'partially_paid', 'paid'].includes(invoice.status)) {
                throw new Error(invoice.number + ' is ' + invoice.status_label.toLowerCase() + ' and cannot be credited.');
            }
            // A sales return, when given, suggests how much of each line to credit.
            const returnId = doc ? doc.sales_return : params.get('return');
            const returned = {};
            if (returnId && /^\d+$/.test(String(returnId)) && DRP.can('sales.return.view')) {
                const [rOk, rResult] = await DRP.request('GET', DRP.ctx.urls.sales_returns + returnId + '/');
                if (rOk) rResult.data.lines.forEach(function (l) { returned[l.order_line] = (returned[l.order_line] || 0) + Number(l.quantity); });
            }
            return { invoice: invoice, returnId: returnId ? Number(returnId) : null, returned: returned };
        },
        header: function (context) {
            return [
                { type: 'heading', label: 'Crediting ' + context.invoice.customer_name + ' on ' + context.invoice.number },
                { name: 'credit_date', label: 'Credit date', type: 'date', required: true, col: 3 },
                { name: 'reason', label: 'Reason', type: 'text', maxlength: 255, col: 6, placeholder: 'Goods returned, wrong price...' },
                { name: 'notes', label: 'Notes', type: 'textarea', col: 12, maxlength: 2000 },
            ];
        },
        headerValues: function (doc) {
            return doc ? { credit_date: doc.credit_date, reason: doc.reason, notes: doc.notes }
                       : { credit_date: new Date().toLocaleDateString('en-CA'), reason: '' };
        },
        lineColumns: function () {
            return [
                { name: 'invoice_line_id', label: 'Line', type: 'text', hidden: true },
                { name: 'description', label: 'Item', type: 'computed', width: '14rem', compute: function (row) { return row.data.line.description; } },
                { name: 'invoiced', label: 'Invoiced', type: 'computed', class: 'drp-num text-nowrap', compute: function (row) { return DRP.fmt.quantity(row.data.line.quantity) + ' ' + row.data.line.unit; } },
                { name: 'credited', label: 'Already credited', type: 'computed', class: 'drp-num', compute: function (row) { return DRP.fmt.quantity(row.data.line.credited_quantity); } },
                { name: 'price', label: 'Unit price', type: 'computed', class: 'drp-num', compute: function (row) { return DRP.fmt.cost(row.data.line.unit_price); } },
                { name: 'quantity', label: 'Credit now', type: 'number', step: '0.001', min: '0', class: 'drp-num', width: '7rem' },
                { name: 'line_total', label: 'Total', type: 'computed', class: 'drp-num text-nowrap', compute: function (row) { return DRP.fmt.money(creditLineAmounts(row.data.line, row.get('quantity') || 0).total); } },
            ];
        },
        lines: function (doc, params, context) {
            const existing = {};
            if (doc) doc.lines.forEach(function (l) { existing[l.invoice_line] = l; });
            return context.invoice.lines.map(function (line) {
                const left = Number(line.quantity) - Number(line.credited_quantity);
                const returned = line.order_line ? context.returned[line.order_line] : 0;
                const saved = existing[line.id];
                return { invoice_line_id: line.id, __data: { line: line }, quantity: saved ? Number(saved.quantity) : (doc ? '' : Math.min(returned || 0, left) || '') };
            });
        },
        fixedLines: true,
        footer: function (rows) {
            let net = 0;
            let tax = 0;
            rows.forEach(function (row) { const a = creditLineAmounts(row.data.line, row.get('quantity') || 0); net += a.net; tax += a.tax; });
            const line = function (label, value, strong) {
                return DRP.el('div', { class: 'd-flex justify-content-between gap-4' + (strong ? ' fw-semibold border-top pt-2 mt-1' : '') }, [
                    DRP.el('span', { class: strong ? '' : 'text-muted', text: label }), DRP.el('span', { class: 'drp-num', text: DRP.fmt.money(value) })]);
            };
            return DRP.el('div', { style: 'min-width:14rem' }, [line('Subtotal', net), line('Tax', tax), line('Total', net + tax, true)]);
        },
        toPayload: function (header, lines, doc, context) {
            const params = new URLSearchParams(window.location.search);
            const payload = {
                credit_date: header.credit_date, reason: header.reason, notes: header.notes,
                lines: lines.filter(function (l) { return l.quantity > 0; }).map(function (l) {
                    return { invoice_line_id: Number(l.invoice_line_id), quantity: l.quantity };
                }),
            };
            if (!doc) {
                payload.invoice_id = Number(params.get('invoice'));
                if (params.get('return')) payload.sales_return_id = Number(params.get('return'));
            }
            return payload;
        },
        buttons: [{ label: 'Save and issue', icon: 'check', primary: true, show: function () { return DRP.can('sales.creditnote.issue'); },
                    then: function (saved) { return DRP.request('POST', CN_API() + saved.id + '/issue/', {}); }, notice: 'Credit note issued.' }],
    });
}
