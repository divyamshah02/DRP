const INV_API = () => DRP.ctx.urls.sales_invoices;
const PAYMENT_METHODS = [{ value: 'bank', label: 'Bank transfer' }, { value: 'cash', label: 'Cash' }, { value: 'card', label: 'Card' },
                         { value: 'cheque', label: 'Cheque' }, { value: 'other', label: 'Other' }];

function invoiceStatusBadge(invoice) {
    const badges = [DRP.statusBadge(invoice.status, invoice.status_label)];
    if (invoice.is_overdue) badges.push(DRP.badge('Overdue', 'danger'));
    return DRP.el('span', { class: 'd-inline-flex gap-1 flex-wrap' }, badges);
}

function InvoicesListInit() {
    const canManage = DRP.can('sales.invoice.manage');
    new DRP.DataTable({
        el: '#invoices-table',
        url: INV_API(),
        searchPlaceholder: 'Search number, customer, order or reference',
        defaultOrdering: '-date',
        toolbarActions: canManage ? [DRP.el('a', { class: 'btn btn-primary', href: '/sales/invoice-form/' }, [DRP.icon('plus'), ' New invoice'])] : [],
        filters: [
            { key: 'status', label: 'All statuses', options: [
                { value: 'draft', label: 'Draft' }, { value: 'issued', label: 'Issued' }, { value: 'partially_paid', label: 'Partially paid' },
                { value: 'paid', label: 'Paid' }, { value: 'credited', label: 'Fully credited' }, { value: 'cancelled', label: 'Cancelled' }] },
            { key: 'overdue', label: 'All due dates', options: [{ value: 'true', label: 'Overdue only' }] },
            { key: 'date_from', label: 'From', type: 'date' },
            { key: 'date_to', label: 'To', type: 'date' },
        ],
        columns: [
            { key: 'number', label: 'Number', sort: 'number', class: 'text-nowrap', render: function (row) { return DRP.docLink(row.number, '/sales/invoices/' + row.id + '/'); } },
            { key: 'customer_name', label: 'Customer' },
            { key: 'invoice_date', label: 'Date', sort: 'date', class: 'text-nowrap', render: function (row) { return DRP.fmt.dateOnly(row.invoice_date); } },
            { key: 'due_date', label: 'Due', class: 'text-nowrap', render: function (row) { return row.due_date ? DRP.fmt.dateOnly(row.due_date) : '—'; } },
            { key: 'total', label: 'Total', class: 'drp-num', render: function (row) { return DRP.fmt.money(row.total); } },
            { key: 'balance', label: 'Balance', class: 'drp-num', render: function (row) {
                if (row.refund_due) return DRP.el('span', { class: 'text-danger', text: DRP.fmt.money(row.refund_due) + ' to refund' });
                return ['issued', 'partially_paid'].includes(row.status) ? DRP.fmt.money(row.balance) : '—';
            } },
            { key: 'status', label: 'Status', render: invoiceStatusBadge },
        ],
        empty: { title: 'No invoices yet', text: 'Invoice a sales order, or raise a stand-alone invoice.',
                 actionLabel: canManage ? 'New invoice' : null, onAction: function () { window.location.href = '/sales/invoice-form/'; } },
    });
}

function InvoiceDetailInit(id) {
    const post = function (action) { return function () { return DRP.request('POST', INV_API() + id + '/' + action + '/', {}); }; };
    let page = null;

    const removePayment = async function (payment) {
        const confirmed = await DRP.confirm({ title: payment.is_refund ? 'Remove this refund?' : 'Remove this payment?', message: DRP.fmt.money(Math.abs(payment.amount)) + (payment.is_refund ? ' refunded on ' : ' paid on ') + DRP.fmt.dateOnly(payment.payment_date) + ' is taken off the invoice.', confirmText: 'Remove', danger: true });
        if (!confirmed) return;
        const [ok, result] = await DRP.request('DELETE', INV_API() + id + '/payments/' + payment.id + '/');
        if (ok) { DRP.toast('Payment removed.'); page.load(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
    };

    const openPaymentForm = function (doc) {
        DRP.openForm({
            title: 'Record payment for ' + doc.number, submitText: 'Record payment', size: 'md',
            values: { amount: Number(doc.balance), payment_date: new Date().toLocaleDateString('en-CA'), method: 'bank' },
            fields: [
                { name: 'amount', label: 'Amount', type: 'number', step: '0.01', min: '0.01', required: true, col: 6, help: 'Up to ' + DRP.fmt.money(doc.balance) + ' is still owed.' },
                { name: 'payment_date', label: 'Date received', type: 'date', required: true, col: 6 },
                { name: 'method', label: 'Method', type: 'select', options: PAYMENT_METHODS, required: true, col: 6 },
                { name: 'reference', label: 'Reference', type: 'text', maxlength: 100, col: 6, placeholder: 'Cheque or transfer number' },
            ],
            onSubmit: function (values) { return DRP.request('POST', INV_API() + id + '/payments/', values); },
            onSuccess: function () { DRP.toast('Payment recorded.'); page.load(); },
        });
    };

    const openRefundForm = function (doc) {
        DRP.openForm({
            title: 'Record refund for ' + doc.number, submitText: 'Record refund', size: 'md',
            values: { amount: Number(doc.refund_due), payment_date: new Date().toLocaleDateString('en-CA'), method: 'bank' },
            fields: [
                { name: 'amount', label: 'Amount refunded', type: 'number', step: '0.01', min: '0.01', required: true, col: 6, help: 'Up to ' + DRP.fmt.money(doc.refund_due) + ' is owed back.' },
                { name: 'payment_date', label: 'Date paid', type: 'date', required: true, col: 6 },
                { name: 'method', label: 'Method', type: 'select', options: PAYMENT_METHODS, required: true, col: 6 },
                { name: 'reference', label: 'Reference', type: 'text', maxlength: 100, col: 6 },
            ],
            onSubmit: function (values) { return DRP.request('POST', INV_API() + id + '/refunds/', values); },
            onSuccess: function () { DRP.toast('Refund recorded.'); page.load(); },
        });
    };

    page = new DRP.DocumentDetail({
        api: INV_API(), id: id, backUrl: '/sales/invoices/', backLabel: 'Invoices',
        eyebrow: function () { return 'Invoice'; },
        title: function (doc) { return doc.number; },
        status: invoiceStatusBadge,
        facts: function (doc) {
            return [
                ['Customer', doc.customer_name], ['Billing address', doc.customer_address], ['Customer tax number', doc.customer_tax_number],
                ['Invoice date', DRP.fmt.dateOnly(doc.invoice_date)], ['Due date', doc.due_date ? DRP.fmt.dateOnly(doc.due_date) : ''],
                ['Payment terms', doc.payment_terms_days ? doc.payment_terms_days + ' days' : 'Immediate'],
                doc.order_number ? ['Sales order', doc.order_number] : null, ['Reference', doc.reference],
                doc.issued_by_name ? ['Issued by', doc.issued_by_name + ' on ' + DRP.fmt.date(doc.issued_at)] : ['Created by', doc.created_by_name],
            ];
        },
        lineColumns: DRP.detailLineColumns(true),
        totals: function (doc) {
            const totals = DRP.pricedTotals(doc);
            if (Number(doc.credited_amount)) totals.push(['Credited', DRP.fmt.money(-doc.credited_amount)]);
            if (['issued', 'partially_paid', 'paid', 'credited'].includes(doc.status)) {
                totals.push(['Paid', DRP.fmt.money(doc.paid_amount)]);
                totals.push(doc.refund_due ? ['Refund due to customer', DRP.fmt.money(doc.refund_due)] : ['Balance due', DRP.fmt.money(doc.balance)]);
            }
            return totals;
        },
        notes: function (doc) { return doc.notes; },
        actions: function (doc) {
            return [
                { label: 'Edit', icon: 'edit', href: '/sales/invoice-form/?id=' + doc.id, show: doc.status === 'draft' && DRP.can('sales.invoice.manage') },
                { label: 'Issue invoice', icon: 'check', kind: 'primary', show: doc.status === 'draft' && DRP.can('sales.invoice.issue'),
                  run: post('issue'), success: 'Invoice issued.',
                  confirm: { title: 'Issue ' + doc.number + '?', message: 'Total ' + DRP.fmt.money(doc.total) + '. Once issued it can no longer be edited.', confirmText: 'Issue invoice' } },
                { label: 'Record payment', icon: 'wallet', kind: 'primary', show: ['issued', 'partially_paid'].includes(doc.status) && DRP.can('sales.payment.manage'),
                  run: function () { openPaymentForm(doc); return Promise.resolve([false, { cancelled: true }]); } },
                { label: 'Record refund', icon: 'wallet', kind: 'primary', show: Boolean(doc.refund_due) && DRP.can('sales.payment.manage'),
                  run: function () { openRefundForm(doc); return Promise.resolve([false, { cancelled: true }]); } },
                { label: 'Issue credit note', icon: 'file-text', href: '/sales/credit-note-form/?invoice=' + doc.id,
                  show: ['issued', 'partially_paid', 'paid'].includes(doc.status) && DRP.can('sales.creditnote.manage') },
                { label: 'Print', icon: 'printer', run: function () { DRP.printDocument('sales.invoice', doc.id); return Promise.resolve([false, { cancelled: true }]); } },
                { label: doc.status === 'draft' ? 'Discard draft' : 'Cancel invoice', icon: 'x', kind: 'danger',
                  show: ['draft', 'issued'].includes(doc.status) && DRP.can('sales.invoice.issue'),
                  run: post('cancel'), success: 'Invoice cancelled.',
                  confirm: { title: 'Cancel ' + doc.number + '?', message: doc.status === 'draft' ? 'The draft is discarded.' : 'The billed quantities go back to the order so they can be invoiced again.', danger: true } },
            ];
        },
        related: [{
            title: 'Credit notes', show: function () { return DRP.can('sales.creditnote.view'); },
            load: function (doc) { return DRP.fetchOptions(DRP.ctx.urls.sales_credit_notes, { invoice: doc.id }); },
            columns: [
                { label: 'Credit note', render: function (r) { return DRP.docLink(r.number, '/sales/credit-notes/' + r.id + '/'); } },
                { label: 'Date', render: function (r) { return DRP.fmt.dateOnly(r.credit_date); } },
                { label: 'Reason', render: function (r) { return r.reason; } },
                { label: 'Total', class: 'drp-num', render: function (r) { return DRP.fmt.money(r.total); } },
                { label: 'Status', render: function (r) { return DRP.statusBadge(r.status, r.status_label); } },
            ],
        }, {
            title: 'Payments', show: function (doc) { return doc.status !== 'draft'; },
            load: async function (doc) { return doc.payments.map(function (p) { return Object.assign({ cancelled: doc.status === 'cancelled' }, p); }); },
            columns: [
                { label: 'Date', render: function (p) { return DRP.fmt.dateOnly(p.payment_date); } },
                { label: 'Method', render: function (p) { return p.is_refund ? DRP.el('span', {}, [p.method_label, ' ', DRP.badge('Refund', 'warning')]) : p.method_label; } },
                { label: 'Reference', render: function (p) { return p.reference; } },
                { label: 'Recorded by', render: function (p) { return p.created_by_name; } },
                { label: 'Amount', class: 'drp-num', render: function (p) { return DRP.fmt.money(p.amount); } },
                { label: '', class: 'text-end', render: function (p) {
                    if (!DRP.can('sales.payment.manage') || p.cancelled) return DRP.el('span');
                    return DRP.el('button', { type: 'button', class: 'btn btn-icon is-danger', 'aria-label': 'Remove payment of ' + DRP.fmt.money(p.amount), title: 'Remove', onClick: function () { removePayment(p); } }, DRP.icon('x'));
                } },
            ],
        }],
    });
}

// What the lines of an invoice for an order add up to, worked out as the server does.
function orderLineAmounts(line, quantity) {
    const net = Math.round(quantity * Number(line.unit_price) * (1 - Number(line.discount_percent) / 100) * 100) / 100;
    const tax = Math.round(net * Number(line.tax_percent)) / 100;
    return { net: net, tax: tax, total: net + tax };
}

function InvoiceFormInit(id) {
    new DRP.DocumentFormPage({
        api: INV_API(), id: id, backUrl: '/sales/invoices/',
        detailUrl: function (doc) { return '/sales/invoices/' + doc.id + '/'; },
        editable: function (doc) { return doc.status === 'draft'; },
        heading: function (doc) { return doc ? 'Edit ' + doc.number : 'New invoice'; },
        subtitle: 'Bill a sales order, or raise a stand-alone invoice.',
        prepare: async function (params, doc) {
            const orderId = doc ? doc.sales_order : params.get('order');
            if (!orderId) return { order: null, taxRates: await DRP.loadTaxRates() };
            if (!/^\d+$/.test(String(orderId))) throw new Error('That sales order could not be found.');
            const [ok, result] = await DRP.request('GET', DRP.ctx.urls.sales_orders + orderId + '/');
            if (!ok) throw new Error(DRP.errorText(result));
            const order = result.data;
            if (['draft', 'cancelled'].includes(order.status)) throw new Error(order.number + ' is ' + order.status_label.toLowerCase() + ' and cannot be invoiced.');
            return { order: order, taxRates: [] };
        },
        header: function (context, doc) {
            const order = context.order;
            const fields = order
                ? [{ type: 'heading', label: 'Billing ' + order.customer_name + ' for ' + order.number }]
                : [DRP.partyField('customer_id', 'Customer', DRP.ctx.urls.sales_customers, doc ? { id: doc.customer, label: doc.customer_name } : null)];
            return fields.concat([
                { name: 'invoice_date', label: 'Invoice date', type: 'date', required: true, col: 3 },
                { name: 'payment_terms_days', label: 'Payment terms (days)', type: 'number', min: '0', col: 3, help: 'The due date is the invoice date plus this.' },
                { name: 'reference', label: 'Reference', type: 'text', maxlength: 100, col: 3 },
                { name: 'notes', label: 'Notes', type: 'textarea', col: 12, maxlength: 2000 },
            ]);
        },
        headerValues: function (doc, params, context) {
            if (doc) return { invoice_date: doc.invoice_date, payment_terms_days: doc.payment_terms_days, reference: doc.reference, notes: doc.notes };
            const order = context.order;
            return { invoice_date: new Date().toLocaleDateString('en-CA'), payment_terms_days: order ? order.payment_terms_days : null, reference: order ? order.reference : '' };
        },
        lineColumns: function (context) {
            if (!context.order) return DRP.lineColumns({ priced: true, taxRates: context.taxRates, salePrices: true });
            return [
                { name: 'order_line_id', label: 'Line', type: 'text', hidden: true },
                { name: 'description', label: 'Item', type: 'computed', width: '14rem', compute: function (row) { return row.data.line.description; } },
                { name: 'ordered', label: 'Ordered', type: 'computed', class: 'drp-num text-nowrap', compute: function (row) { return DRP.fmt.quantity(row.data.line.quantity) + ' ' + row.data.line.unit; } },
                { name: 'delivered', label: 'Delivered', type: 'computed', class: 'drp-num', compute: function (row) { return DRP.fmt.quantity(row.data.line.delivered_quantity); } },
                { name: 'invoiced', label: 'Invoiced', type: 'computed', class: 'drp-num', compute: function (row) { return DRP.fmt.quantity(row.data.line.invoiced_quantity); } },
                { name: 'price', label: 'Unit price', type: 'computed', class: 'drp-num', compute: function (row) { return DRP.fmt.cost(row.data.line.unit_price); } },
                { name: 'quantity', label: 'Invoice now', type: 'number', step: '0.001', min: '0', class: 'drp-num', width: '7rem' },
                { name: 'line_total', label: 'Total', type: 'computed', class: 'drp-num text-nowrap', compute: function (row) { return DRP.fmt.money(orderLineAmounts(row.data.line, row.get('quantity') || 0).total); } },
            ];
        },
        lines: function (doc, params, context) {
            if (!context.order) return doc ? DRP.linesToForm(doc.lines) : [];
            const existing = {};
            if (doc) doc.lines.forEach(function (l) { existing[l.order_line] = l; });
            return context.order.lines.map(function (line) {
                const delivered = Number(line.delivered_quantity);
                // Bill what has gone out when anything has, otherwise what is left on the order.
                const suggested = delivered > 0 ? Math.max(delivered - Number(line.invoiced_quantity), 0) : Number(line.to_invoice);
                const saved = existing[line.id];
                return { order_line_id: line.id, __data: { line: line }, quantity: saved ? Number(saved.quantity) : (doc ? '' : suggested || '') };
            });
        },
        fixedLines: true,
        footer: function (rows, context) {
            if (!context.order) return DRP.pricedFooter(rows, context.taxRates);
            let net = 0;
            let tax = 0;
            rows.forEach(function (row) { const a = orderLineAmounts(row.data.line, row.get('quantity') || 0); net += a.net; tax += a.tax; });
            const line = function (label, value, strong) {
                return DRP.el('div', { class: 'd-flex justify-content-between gap-4' + (strong ? ' fw-semibold border-top pt-2 mt-1' : '') }, [
                    DRP.el('span', { class: strong ? '' : 'text-muted', text: label }), DRP.el('span', { class: 'drp-num', text: DRP.fmt.money(value) })]);
            };
            return DRP.el('div', { style: 'min-width:14rem' }, [line('Subtotal', net), line('Tax', tax), line('Total', net + tax, true)]);
        },
        toPayload: function (header, lines, doc) {
            const order = doc ? doc.sales_order : new URLSearchParams(window.location.search).get('order');
            const payload = { invoice_date: header.invoice_date, reference: header.reference, notes: header.notes };
            if (header.payment_terms_days !== null) payload.payment_terms_days = header.payment_terms_days;
            if (order) {
                payload.lines = lines.filter(function (l) { return l.quantity > 0; }).map(function (l) {
                    return { order_line_id: Number(l.order_line_id), quantity: l.quantity };
                });
                if (!doc) payload.sales_order_id = Number(order);
            } else {
                payload.customer_id = header.customer_id;
                payload.lines = DRP.linesToPayload(lines, true);
            }
            return payload;
        },
        buttons: [{ label: 'Save and issue', icon: 'check', primary: true, show: function () { return DRP.can('sales.invoice.issue'); },
                    then: function (saved) { return DRP.request('POST', INV_API() + saved.id + '/issue/', {}); }, notice: 'Invoice issued.' }],
    });
}
