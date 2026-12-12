const SR_API = () => DRP.ctx.urls.sales_returns;

function ReturnsListInit() {
    new DRP.DataTable({
        el: '#returns-table',
        url: SR_API(),
        searchPlaceholder: 'Search number, delivery, customer or reason',
        defaultOrdering: '-date',
        toolbarActions: DRP.can('sales.return.manage') && DRP.can('sales.delivery.view')
            ? [DRP.el('a', { class: 'btn btn-primary', href: '/sales/deliveries/?status=posted' }, [DRP.icon('plus'), ' Return goods from a delivery'])] : [],
        filters: [
            { key: 'status', label: 'All statuses', options: [{ value: 'draft', label: 'Draft' }, { value: 'posted', label: 'Posted' }, { value: 'cancelled', label: 'Cancelled' }] },
            { key: 'date_from', label: 'From', type: 'date' },
            { key: 'date_to', label: 'To', type: 'date' },
        ],
        columns: [
            { key: 'number', label: 'Number', sort: 'number', class: 'text-nowrap', render: function (row) { return DRP.docLink(row.number, '/sales/returns/' + row.id + '/'); } },
            { key: 'delivery_number', label: 'Delivery', class: 'text-nowrap', render: function (row) { return DRP.docLink(row.delivery_number, '/sales/deliveries/' + row.delivery + '/'); } },
            { key: 'customer_name', label: 'Customer' },
            { key: 'return_date', label: 'Date', sort: 'date', class: 'text-nowrap', render: function (row) { return DRP.fmt.dateOnly(row.return_date); } },
            { key: 'reason', label: 'Reason', render: function (row) { return row.reason || '—'; } },
            { key: 'status', label: 'Status', render: function (row) { return DRP.statusBadge(row.status, row.status_label); } },
        ],
        empty: { title: 'No sales returns yet', text: 'Open a posted delivery and choose Return goods when a customer sends something back.' },
    });
}

// Offers the credit note step for a posted return: picks the order's invoice, then opens the credit note form.
async function startCreditNoteForReturn(doc) {
    const invoices = (await DRP.fetchOptions(DRP.ctx.urls.sales_invoices, { sales_order: doc.sales_order }))
        .filter(function (i) { return ['issued', 'partially_paid', 'paid'].includes(i.status); });
    const go = function (invoiceId) { window.location.href = '/sales/credit-note-form/?invoice=' + invoiceId + '&return=' + doc.id; };
    if (!invoices.length) { DRP.toast('There is no issued invoice for ' + doc.order_number + ' to credit yet.', 'danger'); return; }
    if (invoices.length === 1) { go(invoices[0].id); return; }
    DRP.openForm({
        title: 'Which invoice is being credited?', submitText: 'Continue', size: 'md',
        values: { invoice: invoices[0].id },
        fields: [{ name: 'invoice', label: 'Invoice', type: 'select', required: true, col: 12,
                   options: invoices.map(function (i) { return { value: i.id, label: i.number + ' · ' + DRP.fmt.money(i.total) }; }) }],
        onSubmit: function () { return Promise.resolve([true, {}]); },
        onSuccess: function (result, values) { go(values.invoice); },
    });
}

function ReturnDetailInit(id) {
    const post = function (action) { return function () { return DRP.request('POST', SR_API() + id + '/' + action + '/', {}); }; };
    new DRP.DocumentDetail({
        api: SR_API(), id: id, backUrl: '/sales/returns/', backLabel: 'Sales returns',
        eyebrow: function () { return 'Sales return'; },
        title: function (doc) { return doc.number; },
        status: function (doc) { return DRP.statusBadge(doc.status, doc.status_label); },
        facts: function (doc) {
            return [
                ['Delivery', doc.delivery_number], ['Sales order', doc.order_number], ['Customer', doc.customer_name],
                ['Date', DRP.fmt.dateOnly(doc.return_date)], ['Back into', doc.warehouse_name], ['Reason', doc.reason],
                ['Recorded by', doc.created_by_name],
                doc.stock_entry_number ? ['Stock entry', doc.stock_entry_number] : null,
                doc.posted_at ? ['Posted', DRP.fmt.datetime(doc.posted_at) + (doc.posted_by_name ? ' by ' + doc.posted_by_name : '')] : null,
            ];
        },
        lineColumns: [
            { label: 'Item', render: function (l) {
                return DRP.el('div', {}, [DRP.el('span', { class: 'drp-cell-title', text: l.description }),
                    l.item_sku ? DRP.el('span', { class: 'drp-cell-sub font-monospace', text: l.item_sku }) : null]);
            } },
            { label: 'Returned', class: 'drp-num text-nowrap', render: function (l) { return DRP.fmt.quantity(l.quantity) + (l.unit ? ' ' + l.unit : ''); } },
            { label: 'Delivered', class: 'drp-num', render: function (l) { return DRP.fmt.quantity(l.delivered_quantity); } },
            { label: 'Batch', render: function (l) { return l.batch_number; } },
            { label: 'Remarks', render: function (l) { return l.remarks; } },
        ],
        notes: function (doc) { return doc.notes; },
        actions: function (doc) {
            return [
                { label: 'Edit', icon: 'edit', href: '/sales/return-form/?id=' + doc.id, show: doc.status === 'draft' && DRP.can('sales.return.manage') },
                { label: 'Post return', icon: 'check', kind: 'primary', show: doc.status === 'draft' && DRP.can('sales.return.post'),
                  run: post('post'), success: 'Return posted.',
                  confirm: { title: 'Post ' + doc.number + '?', message: DRP.hasModule('inventory') && doc.warehouse_name ? 'The goods go back into ' + doc.warehouse_name + ' and the order shows them as not delivered.' : 'The order shows these goods as not delivered.', confirmText: 'Post return' } },
                { label: 'Create credit note', icon: 'file-text', kind: 'primary', show: doc.status === 'posted' && DRP.can('sales.creditnote.manage'),
                  run: function () { startCreditNoteForReturn(doc); return Promise.resolve([false, { cancelled: true }]); } },
                { label: doc.status === 'draft' ? 'Discard draft' : 'Cancel return', icon: 'x', kind: 'danger',
                  show: ['draft', 'posted'].includes(doc.status) && DRP.can('sales.return.post'),
                  run: post('cancel'), success: 'Return cancelled.',
                  confirm: { title: 'Cancel ' + doc.number + '?', message: doc.status === 'posted' ? 'The goods are taken out of stock again and the order shows them as delivered. This only works if the stock has not been used.' : 'The draft is discarded.', danger: true } },
            ];
        },
        related: [{
            title: 'Credit notes', show: function () { return DRP.can('sales.creditnote.view'); },
            load: async function (doc) {
                const rows = await DRP.fetchOptions(DRP.ctx.urls.sales_credit_notes, { customer: doc.customer });
                return rows.filter(function (r) { return r.sales_return === doc.id; });
            },
            columns: [
                { label: 'Credit note', render: function (r) { return DRP.docLink(r.number, '/sales/credit-notes/' + r.id + '/'); } },
                { label: 'Invoice', render: function (r) { return r.invoice_number; } },
                { label: 'Total', class: 'drp-num', render: function (r) { return DRP.fmt.money(r.total); } },
                { label: 'Status', render: function (r) { return DRP.statusBadge(r.status, r.status_label); } },
            ],
        }],
    });
}

function ReturnFormInit(id) {
    new DRP.DocumentFormPage({
        api: SR_API(), id: id, backUrl: '/sales/returns/',
        detailUrl: function (doc) { return '/sales/returns/' + doc.id + '/'; },
        editable: function (doc) { return doc.status === 'draft'; },
        heading: function (doc) { return doc ? 'Edit ' + doc.number : 'Return goods'; },
        subtitle: 'Enter what the customer is sending back. Lines left at zero are not returned.',
        prepare: async function (params, doc) {
            const deliveryId = doc ? doc.delivery : params.get('delivery');
            if (!deliveryId || !/^\d+$/.test(String(deliveryId))) throw new Error('Open a posted delivery and choose Return goods.');
            const [ok, result] = await DRP.request('GET', DRP.ctx.urls.sales_deliveries + deliveryId + '/');
            if (!ok) throw new Error(DRP.errorText(result));
            const delivery = result.data;
            if (delivery.status !== 'posted') throw new Error(delivery.number + ' is ' + delivery.status_label.toLowerCase() + '. Only posted deliveries can be returned.');
            return { delivery: delivery };
        },
        header: function (context) {
            return [
                { type: 'heading', label: 'Returning goods from ' + context.delivery.number + ' for ' + context.delivery.customer_name },
                { name: 'return_date', label: 'Date returned', type: 'date', required: true, col: 3 },
                { name: 'reason', label: 'Reason', type: 'text', maxlength: 255, col: 6, placeholder: 'Damaged, wrong item, not needed...' },
                { name: 'notes', label: 'Notes', type: 'textarea', col: 12, maxlength: 2000 },
            ];
        },
        headerValues: function (doc) {
            return doc ? { return_date: doc.return_date, reason: doc.reason, notes: doc.notes } : { return_date: new Date().toLocaleDateString('en-CA') };
        },
        lineColumns: function () {
            return [
                { name: 'delivery_line_id', label: 'Line', type: 'text', hidden: true },
                { name: 'description', label: 'Item', type: 'computed', width: '14rem', compute: function (row) { return row.data.line.description; } },
                { name: 'delivered', label: 'Delivered', type: 'computed', class: 'drp-num text-nowrap', compute: function (row) { return DRP.fmt.quantity(row.data.line.quantity) + ' ' + row.data.line.unit; } },
                { name: 'returned', label: 'Already returned', type: 'computed', class: 'drp-num', compute: function (row) { return DRP.fmt.quantity(row.data.line.returned_quantity); } },
                { name: 'quantity', label: 'Returning now', type: 'number', step: '0.001', min: '0', class: 'drp-num', width: '7rem' },
                { name: 'remarks', label: 'Remarks', type: 'text', maxlength: 255, width: '10rem' },
            ];
        },
        lines: function (doc, params, context) {
            const existing = {};
            if (doc) doc.lines.forEach(function (l) { existing[l.delivery_line] = l; });
            return context.delivery.lines.map(function (line) {
                const saved = existing[line.id];
                return { delivery_line_id: line.id, __data: { line: line }, quantity: saved ? Number(saved.quantity) : '', remarks: saved ? saved.remarks : '' };
            });
        },
        fixedLines: true,
        toPayload: function (header, lines, doc) {
            const payload = {
                return_date: header.return_date, reason: header.reason, notes: header.notes,
                lines: lines.filter(function (l) { return l.quantity > 0; }).map(function (l) {
                    const out = { delivery_line_id: Number(l.delivery_line_id), quantity: l.quantity };
                    if (l.remarks) out.remarks = l.remarks;
                    return out;
                }),
            };
            if (!doc) payload.delivery_id = Number(new URLSearchParams(window.location.search).get('delivery'));
            return payload;
        },
        buttons: [{ label: 'Save and post', icon: 'check', primary: true, show: function () { return DRP.can('sales.return.post'); },
                    then: function (saved) { return DRP.request('POST', SR_API() + saved.id + '/post/', {}); }, notice: 'Return posted.' }],
    });
}
