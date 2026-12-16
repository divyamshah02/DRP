const SQ_API = () => DRP.ctx.urls.sales_quotations;

function QuotationsListInit() {
    const canManage = DRP.can('sales.quotation.manage');
    new DRP.DataTable({
        el: '#quotations-table',
        url: SQ_API(),
        searchPlaceholder: 'Search number, customer or reference',
        defaultOrdering: '-date',
        toolbarActions: canManage ? [DRP.el('a', { class: 'btn btn-primary', href: '/sales/quotation-form/' }, [DRP.icon('plus'), ' New quotation'])] : [],
        filters: [
            { key: 'status', label: 'All statuses', options: [
                { value: 'draft', label: 'Draft' }, { value: 'sent', label: 'Sent' }, { value: 'accepted', label: 'Accepted' },
                { value: 'rejected', label: 'Rejected' }, { value: 'ordered', label: 'Ordered' }, { value: 'cancelled', label: 'Cancelled' }] },
            { key: 'date_from', label: 'From', type: 'date' },
            { key: 'date_to', label: 'To', type: 'date' },
        ],
        columns: [
            { key: 'number', label: 'Number', sort: 'number', class: 'text-nowrap', render: function (row) { return DRP.docLink(row.number, '/sales/quotations/' + row.id + '/'); } },
            { key: 'customer_name', label: 'Customer' },
            { key: 'quotation_date', label: 'Date', sort: 'date', class: 'text-nowrap', render: function (row) { return DRP.fmt.dateOnly(row.quotation_date); } },
            { key: 'valid_until', label: 'Valid until', class: 'text-nowrap', render: function (row) { return row.valid_until ? DRP.fmt.dateOnly(row.valid_until) : '—'; } },
            { key: 'total', label: 'Total', class: 'drp-num', render: function (row) { return DRP.fmt.money(row.total); } },
            { key: 'status', label: 'Status', render: function (row) { return DRP.statusBadge(row.status, row.status_label); } },
            { key: 'created_by_name', label: 'Created by' },
        ],
        empty: { title: 'No quotations yet', text: 'Quote a customer, then turn the accepted offer into a sales order.',
                 actionLabel: canManage ? 'New quotation' : null, onAction: function () { window.location.href = '/sales/quotation-form/'; } },
    });
}

function QuotationDetailInit(id) {
    const post = function (action) { return function () { return DRP.request('POST', SQ_API() + id + '/' + action + '/', {}); }; };
    new DRP.DocumentDetail({
        api: SQ_API(), id: id, backUrl: '/sales/quotations/', backLabel: 'Sales quotations',
        eyebrow: function () { return 'Sales quotation'; },
        title: function (doc) { return doc.number; },
        status: function (doc) { return DRP.statusBadge(doc.status, doc.status_label); },
        facts: function (doc) {
            return [['Customer', doc.customer_name], ['Date', DRP.fmt.dateOnly(doc.quotation_date)],
                    ['Valid until', doc.valid_until ? DRP.fmt.dateOnly(doc.valid_until) : ''], ["Customer's reference", doc.reference],
                    ['Created by', doc.created_by_name]];
        },
        lineColumns: DRP.detailLineColumns(true),
        totals: DRP.pricedTotals,
        notes: function (doc) { return doc.notes; },
        actions: function (doc) {
            const manage = DRP.can('sales.quotation.manage');
            return [
                { label: 'Edit', icon: 'edit', href: '/sales/quotation-form/?id=' + doc.id, show: doc.status === 'draft' && manage },
                { label: 'Mark as sent', icon: 'check', kind: 'primary', show: doc.status === 'draft' && manage, run: post('send'), success: 'Marked as sent.',
                  confirm: { title: 'Mark ' + doc.number + ' as sent?', message: 'It can no longer be edited. Print or share it with the customer first.', confirmText: 'Mark as sent' } },
                { label: 'Customer accepted', icon: 'check-circle', kind: 'primary', show: doc.status === 'sent' && manage, run: post('accept'), success: 'Quotation accepted.' },
                { label: 'Customer declined', icon: 'ban', show: doc.status === 'sent' && manage, run: post('reject'), success: 'Marked as declined.',
                  confirm: { title: 'Mark ' + doc.number + ' as declined?', message: 'It stays on record as rejected.', danger: true } },
                { label: 'Create sales order', icon: 'file-text', kind: 'primary', show: doc.status === 'accepted' && DRP.can('sales.order.manage'),
                  run: function () { return DRP.request('POST', SQ_API() + id + '/create-order/', {}); },
                  redirect: function (order) { return '/sales/orders/' + order.id + '/?notice=' + encodeURIComponent('Draft sales order created from the quotation.'); },
                  confirm: { title: 'Create a sales order?', message: 'A draft order is created with the quoted lines and prices.', confirmText: 'Create order' } },
                { label: 'Print', icon: 'printer', run: function () { DRP.printDocument('sales.quotation', doc.id); return Promise.resolve([false, { cancelled: true }]); } },
                { label: 'Cancel quotation', icon: 'x', kind: 'danger', show: ['draft', 'sent', 'accepted'].includes(doc.status) && manage,
                  run: post('cancel'), success: 'Quotation cancelled.', confirm: { title: 'Cancel ' + doc.number + '?', message: 'This cannot be undone.', danger: true } },
            ];
        },
        related: [{
            title: 'Sales orders', show: function () { return DRP.can('sales.order.view'); },
            load: function (doc) { return DRP.fetchOptions(DRP.ctx.urls.sales_orders, { quotation: doc.id }); },
            columns: [
                { label: 'Order', render: function (o) { return DRP.docLink(o.number, '/sales/orders/' + o.id + '/'); } },
                { label: 'Total', class: 'drp-num', render: function (o) { return DRP.fmt.money(o.total); } },
                { label: 'Status', render: function (o) { return DRP.statusBadge(o.status, o.status_label); } },
            ],
        }],
    });
}

function QuotationFormInit(id) {
    new DRP.DocumentFormPage({
        api: SQ_API(), id: id, backUrl: '/sales/quotations/',
        detailUrl: function (doc) { return '/sales/quotations/' + doc.id + '/'; },
        editable: function (doc) { return doc.status === 'draft'; },
        heading: function (doc) { return doc ? 'Edit ' + doc.number : 'New sales quotation'; },
        subtitle: 'What you are offering a customer and at what price.',
        prepare: async function () { return { taxRates: await DRP.loadTaxRates() }; },
        header: function (context, doc) {
            return [
                DRP.partyField('customer_id', 'Customer', DRP.ctx.urls.sales_customers, doc ? { id: doc.customer, label: doc.customer_name } : null),
                { name: 'quotation_date', label: 'Date', type: 'date', required: true, col: 3 },
                { name: 'valid_until', label: 'Valid until', type: 'date', col: 3 },
                { name: 'reference', label: "Customer's reference", type: 'text', maxlength: 100, col: 3 },
                { name: 'notes', label: 'Notes', type: 'textarea', col: 12, maxlength: 2000 },
            ];
        },
        headerValues: function (doc) {
            return doc ? { quotation_date: doc.quotation_date, valid_until: doc.valid_until, reference: doc.reference, notes: doc.notes }
                       : { quotation_date: new Date().toLocaleDateString('en-CA') };
        },
        lineColumns: function (context) { return DRP.lineColumns({ priced: true, taxRates: context.taxRates, salePrices: true }); },
        lines: function (doc) { return doc ? DRP.linesToForm(doc.lines) : []; },
        footer: function (rows, context) { return DRP.pricedFooter(rows, context.taxRates); },
        toPayload: function (header, lines) {
            return { customer_id: header.customer_id, quotation_date: header.quotation_date, valid_until: header.valid_until,
                     reference: header.reference, notes: header.notes, lines: DRP.linesToPayload(lines, true) };
        },
        buttons: [{ label: 'Save and mark as sent', icon: 'check', primary: true, show: function () { return true; },
                    then: function (saved) { return DRP.request('POST', SQ_API() + saved.id + '/send/', {}); }, notice: 'Quotation marked as sent.' }],
    });
}
