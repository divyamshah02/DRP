const VQ_API = () => DRP.ctx.urls.proc_quotations;
// A quotation that has simply been "received" is not a finished state, so it stays neutral.
const VQ_KINDS = { received: null };

function QuotationsListInit() {
    const canManage = DRP.can('procurement.quotation.manage');
    new DRP.DataTable({
        el: '#quotations-table',
        url: VQ_API(),
        searchPlaceholder: 'Search number, vendor or reference',
        defaultOrdering: '-date',
        toolbarActions: canManage ? [DRP.el('a', { class: 'btn btn-primary', href: '/procurement/quotation-form/' }, [DRP.icon('plus'), ' Record quotation'])] : [],
        filters: [
            { key: 'status', label: 'All statuses', options: [
                { value: 'received', label: 'Received' }, { value: 'accepted', label: 'Accepted' },
                { value: 'rejected', label: 'Rejected' }, { value: 'ordered', label: 'Ordered' }] },
            { key: 'date_from', label: 'From', type: 'date' },
            { key: 'date_to', label: 'To', type: 'date' },
        ],
        columns: [
            { key: 'number', label: 'Number', sort: 'number', class: 'text-nowrap', render: function (row) { return DRP.docLink(row.number, '/procurement/quotations/' + row.id + '/'); } },
            { key: 'vendor_name', label: 'Vendor' },
            { key: 'reference', label: 'Vendor reference', render: function (row) { return row.reference || '—'; } },
            { key: 'quotation_date', label: 'Date', sort: 'date', class: 'text-nowrap', render: function (row) { return DRP.fmt.dateOnly(row.quotation_date); } },
            { key: 'valid_until', label: 'Valid until', class: 'text-nowrap', render: function (row) { return row.valid_until ? DRP.fmt.dateOnly(row.valid_until) : '—'; } },
            { key: 'total', label: 'Total', class: 'drp-num', render: function (row) { return DRP.fmt.money(row.total); } },
            { key: 'status', label: 'Status', render: function (row) { return DRP.statusBadge(row.status, row.status_label, VQ_KINDS); } },
        ],
        empty: { title: 'No quotations yet', text: 'Record the prices vendors offer so you can compare and accept them.',
                 actionLabel: canManage ? 'Record quotation' : null, onAction: function () { window.location.href = '/procurement/quotation-form/'; } },
    });
}

function QuotationDetailInit(id) {
    const post = function (action) { return function () { return DRP.request('POST', VQ_API() + id + '/' + action + '/', {}); }; };
    new DRP.DocumentDetail({
        api: VQ_API(), id: id, backUrl: '/procurement/quotations/', backLabel: 'Vendor quotations',
        eyebrow: function () { return 'Vendor quotation'; },
        title: function (doc) { return doc.number; },
        status: function (doc) { return DRP.statusBadge(doc.status, doc.status_label, VQ_KINDS); },
        facts: function (doc) {
            return [['Vendor', doc.vendor_name], ['Date', DRP.fmt.dateOnly(doc.quotation_date)],
                    ['Valid until', doc.valid_until ? DRP.fmt.dateOnly(doc.valid_until) : ''], ['Vendor reference', doc.reference],
                    ['Recorded by', doc.created_by_name]];
        },
        lineColumns: DRP.detailLineColumns(true),
        totals: DRP.pricedTotals,
        notes: function (doc) { return doc.notes; },
        actions: function (doc) {
            const open = doc.status === 'received';
            const manage = DRP.can('procurement.quotation.manage');
            return [
                { label: 'Edit', icon: 'edit', href: '/procurement/quotation-form/?id=' + doc.id, show: open && manage },
                { label: 'Accept', icon: 'check', kind: 'primary', show: open && manage, run: post('accept'), success: 'Quotation accepted.' },
                { label: 'Reject', icon: 'ban', kind: 'danger', show: open && manage, run: post('reject'), success: 'Quotation rejected.',
                  confirm: { title: 'Reject ' + doc.number + '?', message: 'It stays on record as rejected.', danger: true } },
                { label: 'Create purchase order', icon: 'cart', kind: 'primary', show: doc.status === 'accepted' && DRP.can('procurement.order.manage'),
                  run: function () { return DRP.request('POST', VQ_API() + id + '/create-order/', {}); },
                  redirect: function (order) { return '/procurement/orders/' + order.id + '/?notice=' + encodeURIComponent('Draft purchase order created from the quotation.'); },
                  confirm: { title: 'Create a purchase order?', message: 'A draft order is created with the quoted lines and prices.', confirmText: 'Create order' } },
            ];
        },
        related: [{
            title: 'Purchase orders', show: function () { return DRP.can('procurement.order.view'); },
            load: function (doc) { return DRP.fetchOptions(DRP.ctx.urls.proc_orders, { quotation: doc.id }); },
            columns: [
                { label: 'Order', render: function (o) { return DRP.docLink(o.number, '/procurement/orders/' + o.id + '/'); } },
                { label: 'Total', class: 'drp-num', render: function (o) { return DRP.fmt.money(o.total); } },
                { label: 'Status', render: function (o) { return DRP.statusBadge(o.status, o.status_label); } },
            ],
        }],
    });
}

function QuotationFormInit(id) {
    new DRP.DocumentFormPage({
        api: VQ_API(), id: id, backUrl: '/procurement/quotations/',
        detailUrl: function (doc) { return '/procurement/quotations/' + doc.id + '/'; },
        editable: function (doc) { return doc.status === 'received'; },
        heading: function (doc) { return doc ? 'Edit ' + doc.number : 'Record vendor quotation'; },
        subtitle: 'What a vendor has offered. Accept it to turn it into a purchase order.',
        prepare: async function () { return { taxRates: await DRP.loadTaxRates() }; },
        header: function (context, doc) {
            return [
                DRP.partyField('vendor_id', 'Vendor', DRP.ctx.urls.proc_vendors, doc ? { id: doc.vendor, label: doc.vendor_name } : null),
                { name: 'quotation_date', label: 'Date', type: 'date', required: true, col: 3 },
                { name: 'valid_until', label: 'Valid until', type: 'date', col: 3 },
                { name: 'reference', label: "Vendor's reference", type: 'text', maxlength: 100, col: 3 },
                { name: 'notes', label: 'Notes', type: 'textarea', col: 12, maxlength: 2000 },
            ];
        },
        headerValues: function (doc) {
            return doc ? { quotation_date: doc.quotation_date, valid_until: doc.valid_until, reference: doc.reference, notes: doc.notes }
                       : { quotation_date: new Date().toLocaleDateString('en-CA') };
        },
        lineColumns: function (context) { return DRP.lineColumns({ priced: true, taxRates: context.taxRates }); },
        lines: function (doc) { return doc ? DRP.linesToForm(doc.lines) : []; },
        footer: function (rows, context) { return DRP.pricedFooter(rows, context.taxRates); },
        toPayload: function (header, lines) {
            return { vendor_id: header.vendor_id, quotation_date: header.quotation_date, valid_until: header.valid_until,
                     reference: header.reference, notes: header.notes, lines: DRP.linesToPayload(lines, true) };
        },
    });
}
