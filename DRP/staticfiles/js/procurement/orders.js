const PO_API = () => DRP.ctx.urls.proc_orders;

function OrdersListInit() {
    const canManage = DRP.can('procurement.order.manage');
    new DRP.DataTable({
        el: '#orders-table',
        url: PO_API(),
        searchPlaceholder: 'Search number, vendor or reference',
        defaultOrdering: '-date',
        toolbarActions: canManage ? [DRP.el('a', { class: 'btn btn-primary', href: '/procurement/order-form/' }, [DRP.icon('plus'), ' New purchase order'])] : [],
        filters: [
            { key: 'status', label: 'All statuses', options: [
                { value: 'draft', label: 'Draft' }, { value: 'approved', label: 'Approved' }, { value: 'partially_received', label: 'Partially received' },
                { value: 'received', label: 'Received' }, { value: 'closed', label: 'Closed' }, { value: 'cancelled', label: 'Cancelled' }] },
            { key: 'date_from', label: 'From', type: 'date' },
            { key: 'date_to', label: 'To', type: 'date' },
        ],
        columns: [
            { key: 'number', label: 'Number', sort: 'number', class: 'text-nowrap', render: function (row) { return DRP.docLink(row.number, '/procurement/orders/' + row.id + '/'); } },
            { key: 'vendor_name', label: 'Vendor' },
            { key: 'order_date', label: 'Date', sort: 'date', class: 'text-nowrap', render: function (row) { return DRP.fmt.dateOnly(row.order_date); } },
            { key: 'expected_date', label: 'Expected', class: 'text-nowrap', render: function (row) { return row.expected_date ? DRP.fmt.dateOnly(row.expected_date) : '—'; } },
            { key: 'total', label: 'Total', class: 'drp-num', render: function (row) { return DRP.fmt.money(row.total); } },
            { key: 'status', label: 'Status', render: function (row) { return DRP.statusBadge(row.status, row.status_label); } },
            { key: 'created_by_name', label: 'Created by' },
        ],
        empty: { title: 'No purchase orders yet', text: 'Create an order, or turn an approved request or quotation into one.',
                 actionLabel: canManage ? 'New purchase order' : null, onAction: function () { window.location.href = '/procurement/order-form/'; } },
    });
}

function OrderDetailInit(id) {
    const post = function (action) { return function () { return DRP.request('POST', PO_API() + id + '/' + action + '/', {}); }; };
    const lineColumns = DRP.detailLineColumns(true);
    // Replace the plain quantity column with ordered / received / outstanding.
    lineColumns.splice(1, 1,
        { label: 'Ordered', class: 'drp-num text-nowrap', render: function (l) { return DRP.fmt.quantity(l.quantity) + (l.unit ? ' ' + l.unit : ''); } },
        { label: 'Received', class: 'drp-num', render: function (l) { return Number(l.received_quantity) ? DRP.fmt.quantity(l.received_quantity) : '—'; } },
        { label: 'Still to receive', class: 'drp-num', render: function (l) { return DRP.fmt.quantity(l.outstanding); } });

    new DRP.DocumentDetail({
        approvalType: 'procurement.order',
        api: PO_API(), id: id, backUrl: '/procurement/orders/', backLabel: 'Purchase orders',
        eyebrow: function () { return 'Purchase order'; },
        title: function (doc) { return doc.number; },
        status: function (doc) { return DRP.statusBadge(doc.status, doc.status_label); },
        facts: function (doc) {
            return [
                ['Vendor', doc.vendor_name], ['Date', DRP.fmt.dateOnly(doc.order_date)],
                ['Expected', doc.expected_date ? DRP.fmt.dateOnly(doc.expected_date) : ''],
                ['Deliver to', doc.warehouse_name], ['Payment terms', doc.payment_terms_days ? doc.payment_terms_days + ' days' : 'Immediate'],
                ['Vendor reference', doc.reference], ['Created by', doc.created_by_name],
                doc.approved_by_name ? ['Approved by', doc.approved_by_name + ' on ' + DRP.fmt.date(doc.approved_at)] : null,
                doc.request_number ? ['From request', doc.request_number] : null,
                doc.quotation_number ? ['From quotation', doc.quotation_number] : null,
            ];
        },
        lineColumns: lineColumns,
        totals: DRP.pricedTotals,
        notes: function (doc) { return doc.notes; },
        actions: function (doc) {
            const canReceive = ['approved', 'partially_received'].includes(doc.status);
            return [
                { label: 'Edit', icon: 'edit', href: '/procurement/order-form/?id=' + doc.id, show: doc.status === 'draft' && DRP.can('procurement.order.manage') },
                { label: 'Print', icon: 'printer', run: function () { DRP.printDocument('procurement.order', doc.id); return Promise.resolve([false, { cancelled: true }]); } },
                { gated: true, label: 'Approve', icon: 'check', kind: 'primary', show: doc.status === 'draft' && DRP.can('procurement.order.approve'),
                  run: post('approve'), success: 'Order approved.',
                  confirm: { title: 'Approve ' + doc.number + '?', message: 'Total ' + DRP.fmt.money(doc.total) + '. Once approved the order can no longer be edited.' } },
                { label: 'Receive goods', icon: 'check-circle', kind: 'primary', href: '/procurement/receipt-form/?order=' + doc.id,
                  show: canReceive && DRP.can('procurement.receipt.manage') },
                { label: 'Close order', icon: 'lock', show: ['approved', 'partially_received', 'received'].includes(doc.status) && DRP.can('procurement.order.close'),
                  run: post('close'), success: 'Order closed.',
                  confirm: { title: 'Close ' + doc.number + '?', message: 'Nothing more can be received against it.' } },
                { label: 'Cancel order', icon: 'x', kind: 'danger', show: ['draft', 'approved'].includes(doc.status) && DRP.can('procurement.order.close'),
                  run: post('cancel'), success: 'Order cancelled.',
                  confirm: { title: 'Cancel ' + doc.number + '?', message: 'This cannot be undone.', danger: true } },
            ];
        },
        related: [{
            title: 'Goods receipts', show: function () { return DRP.can('procurement.receipt.view'); },
            load: function (doc) { return DRP.fetchOptions(DRP.ctx.urls.proc_receipts, { purchase_order: doc.id }); },
            columns: [
                { label: 'Receipt', render: function (r) { return DRP.docLink(r.number, '/procurement/receipts/' + r.id + '/'); } },
                { label: 'Date', render: function (r) { return DRP.fmt.dateOnly(r.receipt_date); } },
                { label: 'Delivery note', render: function (r) { return r.delivery_note; } },
                { label: 'Status', render: function (r) { return DRP.statusBadge(r.status, r.status_label); } },
            ],
        }],
    });
}

async function OrderFormInit(id) {
    new DRP.DocumentFormPage({
        api: PO_API(), id: id, backUrl: '/procurement/orders/',
        detailUrl: function (doc) { return '/procurement/orders/' + doc.id + '/'; },
        editable: function (doc) { return doc.status === 'draft'; },
        heading: function (doc) { return doc ? 'Edit ' + doc.number : 'New purchase order'; },
        subtitle: 'What you are buying, from whom and at what price.',
        prepare: async function () {
            const useWarehouses = DRP.hasModule('inventory') && DRP.can('inventory.warehouse.view');
            return {
                taxRates: await DRP.loadTaxRates(),
                warehouses: useWarehouses ? await DRP.optionsFrom(DRP.ctx.urls.inv_warehouses, { active: 'true' }) : [],
            };
        },
        header: function (context, doc) {
            return [
                DRP.partyField('vendor_id', 'Vendor', DRP.ctx.urls.proc_vendors, doc ? { id: doc.vendor, label: doc.vendor_name } : null),
                { name: 'order_date', label: 'Order date', type: 'date', required: true, col: 3 },
                { name: 'expected_date', label: 'Expected on', type: 'date', col: 3 },
                { name: 'delivery_warehouse_id', label: 'Deliver to warehouse', type: 'select', options: context.warehouses, col: 3, hidden: !context.warehouses.length },
                { name: 'reference', label: "Vendor's reference", type: 'text', maxlength: 100, col: 3 },
                { name: 'payment_terms_days', label: 'Payment terms (days)', type: 'number', min: '0', col: 3, help: 'Left empty, the vendor\'s terms are used.' },
                { name: 'notes', label: 'Notes', type: 'textarea', col: 12, maxlength: 2000 },
            ];
        },
        headerValues: function (doc) {
            return doc ? { order_date: doc.order_date, expected_date: doc.expected_date, delivery_warehouse_id: doc.delivery_warehouse,
                           reference: doc.reference, payment_terms_days: doc.payment_terms_days, notes: doc.notes }
                       : { order_date: new Date().toLocaleDateString('en-CA') };
        },
        lineColumns: function (context) { return DRP.lineColumns({ priced: true, taxRates: context.taxRates }); },
        lines: function (doc) { return doc ? DRP.linesToForm(doc.lines) : []; },
        footer: function (rows, context) { return DRP.pricedFooter(rows, context.taxRates); },
        toPayload: function (header, lines) {
            const payload = { vendor_id: header.vendor_id, order_date: header.order_date, expected_date: header.expected_date,
                              delivery_warehouse_id: header.delivery_warehouse_id, reference: header.reference, notes: header.notes,
                              lines: DRP.linesToPayload(lines, true) };
            if (header.payment_terms_days !== null) payload.payment_terms_days = header.payment_terms_days;
            return payload;
        },
        buttons: [{ label: 'Save and approve', icon: 'check', primary: true, show: function () { return DRP.can('procurement.order.approve'); },
                    then: function (saved) { return DRP.request('POST', PO_API() + saved.id + '/approve/', {}); }, notice: 'Order approved.' }],
    });
}
