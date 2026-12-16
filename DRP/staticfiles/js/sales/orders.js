const SO_API = () => DRP.ctx.urls.sales_orders;

function OrdersListInit() {
    const canManage = DRP.can('sales.order.manage');
    new DRP.DataTable({
        el: '#orders-table',
        url: SO_API(),
        searchPlaceholder: 'Search number, customer or reference',
        defaultOrdering: '-date',
        toolbarActions: canManage ? [DRP.el('a', { class: 'btn btn-primary', href: '/sales/order-form/' }, [DRP.icon('plus'), ' New sales order'])] : [],
        filters: [
            { key: 'status', label: 'All statuses', options: [
                { value: 'draft', label: 'Draft' }, { value: 'confirmed', label: 'Confirmed' }, { value: 'partially_delivered', label: 'Partially delivered' },
                { value: 'delivered', label: 'Delivered' }, { value: 'closed', label: 'Closed' }, { value: 'cancelled', label: 'Cancelled' }] },
            { key: 'date_from', label: 'From', type: 'date' },
            { key: 'date_to', label: 'To', type: 'date' },
        ],
        columns: [
            { key: 'number', label: 'Number', sort: 'number', class: 'text-nowrap', render: function (row) { return DRP.docLink(row.number, '/sales/orders/' + row.id + '/'); } },
            { key: 'customer_name', label: 'Customer' },
            { key: 'order_date', label: 'Date', sort: 'date', class: 'text-nowrap', render: function (row) { return DRP.fmt.dateOnly(row.order_date); } },
            { key: 'delivery_date', label: 'Deliver by', class: 'text-nowrap', render: function (row) { return row.delivery_date ? DRP.fmt.dateOnly(row.delivery_date) : '—'; } },
            { key: 'total', label: 'Total', class: 'drp-num', render: function (row) { return DRP.fmt.money(row.total); } },
            { key: 'status', label: 'Status', render: function (row) { return DRP.statusBadge(row.status, row.status_label); } },
            { key: 'created_by_name', label: 'Created by' },
        ],
        empty: { title: 'No sales orders yet', text: 'Create an order, or turn an accepted quotation into one.',
                 actionLabel: canManage ? 'New sales order' : null, onAction: function () { window.location.href = '/sales/order-form/'; } },
    });
}

function OrderDetailInit(id) {
    const post = function (action) { return function () { return DRP.request('POST', SO_API() + id + '/' + action + '/', {}); }; };
    const lineColumns = DRP.detailLineColumns(true);
    // Replace the plain quantity column with ordered / delivered / invoiced.
    lineColumns.splice(1, 1,
        { label: 'Ordered', class: 'drp-num text-nowrap', render: function (l) { return DRP.fmt.quantity(l.quantity) + (l.unit ? ' ' + l.unit : ''); } },
        { label: 'Delivered', class: 'drp-num', render: function (l) { return Number(l.delivered_quantity) ? DRP.fmt.quantity(l.delivered_quantity) : '—'; } },
        { label: 'Invoiced', class: 'drp-num', render: function (l) { return Number(l.invoiced_quantity) ? DRP.fmt.quantity(l.invoiced_quantity) : '—'; } });

    new DRP.DocumentDetail({
        approvalType: 'sales.order',
        api: SO_API(), id: id, backUrl: '/sales/orders/', backLabel: 'Sales orders',
        eyebrow: function () { return 'Sales order'; },
        title: function (doc) { return doc.number; },
        status: function (doc) { return DRP.statusBadge(doc.status, doc.status_label); },
        facts: function (doc) {
            return [
                ['Customer', doc.customer_name], ['Date', DRP.fmt.dateOnly(doc.order_date)],
                ['Deliver by', doc.delivery_date ? DRP.fmt.dateOnly(doc.delivery_date) : ''],
                ['Ship from', doc.warehouse_name], ['Payment terms', doc.payment_terms_days ? doc.payment_terms_days + ' days' : 'Immediate'],
                ["Customer's PO", doc.reference], ['Created by', doc.created_by_name],
                doc.confirmed_by_name ? ['Confirmed by', doc.confirmed_by_name + ' on ' + DRP.fmt.date(doc.confirmed_at)] : null,
                doc.quotation_number ? ['From quotation', doc.quotation_number] : null,
            ];
        },
        lineColumns: lineColumns,
        totals: DRP.pricedTotals,
        notes: function (doc) { return doc.notes; },
        actions: function (doc) {
            const canDeliver = ['confirmed', 'partially_delivered'].includes(doc.status);
            const canInvoice = ['confirmed', 'partially_delivered', 'delivered', 'closed'].includes(doc.status)
                && doc.lines.some(function (l) { return Number(l.to_invoice) > 0; });
            return [
                { label: 'Edit', icon: 'edit', href: '/sales/order-form/?id=' + doc.id, show: doc.status === 'draft' && DRP.can('sales.order.manage') },
                { gated: true, label: 'Confirm order', icon: 'check', kind: 'primary', show: doc.status === 'draft' && DRP.can('sales.order.confirm'),
                  run: post('confirm'), success: 'Order confirmed.',
                  confirm: { title: 'Confirm ' + doc.number + '?', message: 'Total ' + DRP.fmt.money(doc.total) + '. Once confirmed the order can no longer be edited and can be delivered.', confirmText: 'Confirm order' } },
                { label: 'Deliver goods', icon: 'truck', kind: 'primary', href: '/sales/delivery-form/?order=' + doc.id, show: canDeliver && DRP.can('sales.delivery.manage') },
                { label: 'Create invoice', icon: 'receipt', href: '/sales/invoice-form/?order=' + doc.id, show: canInvoice && DRP.can('sales.invoice.manage') },
                { label: 'Plan production', icon: 'factory', href: '/production/work-orders/?reference=' + encodeURIComponent(doc.number),
                  show: canDeliver && DRP.hasModule('production') && DRP.can('production.workorder.manage') },
                { label: 'Close order', icon: 'lock', show: ['confirmed', 'partially_delivered', 'delivered'].includes(doc.status) && DRP.can('sales.order.close'),
                  run: post('close'), success: 'Order closed.', confirm: { title: 'Close ' + doc.number + '?', message: 'Nothing more can be delivered against it.' } },
                { label: 'Print', icon: 'printer', run: function () { DRP.printDocument('sales.order', doc.id); return Promise.resolve([false, { cancelled: true }]); } },
                { label: 'Cancel order', icon: 'x', kind: 'danger', show: ['draft', 'confirmed'].includes(doc.status) && DRP.can('sales.order.close'),
                  run: post('cancel'), success: 'Order cancelled.', confirm: { title: 'Cancel ' + doc.number + '?', message: 'This cannot be undone.', danger: true } },
            ];
        },
        related: [
            {
                title: 'Deliveries', show: function () { return DRP.can('sales.delivery.view'); },
                load: function (doc) { return DRP.fetchOptions(DRP.ctx.urls.sales_deliveries, { sales_order: doc.id }); },
                columns: [
                    { label: 'Delivery', render: function (r) { return DRP.docLink(r.number, '/sales/deliveries/' + r.id + '/'); } },
                    { label: 'Date', render: function (r) { return DRP.fmt.dateOnly(r.delivery_date); } },
                    { label: 'Transport', render: function (r) { return r.transport; } },
                    { label: 'Status', render: function (r) { return DRP.statusBadge(r.status, r.status_label); } },
                ],
            },
            {
                title: 'Invoices', show: function () { return DRP.can('sales.invoice.view'); },
                load: function (doc) { return DRP.fetchOptions(DRP.ctx.urls.sales_invoices, { sales_order: doc.id }); },
                columns: [
                    { label: 'Invoice', render: function (r) { return DRP.docLink(r.number, '/sales/invoices/' + r.id + '/'); } },
                    { label: 'Date', render: function (r) { return DRP.fmt.dateOnly(r.invoice_date); } },
                    { label: 'Total', class: 'drp-num', render: function (r) { return DRP.fmt.money(r.total); } },
                    { label: 'Status', render: function (r) { return DRP.statusBadge(r.status, r.status_label); } },
                ],
            },
        ],
    });
}

function OrderFormInit(id) {
    new DRP.DocumentFormPage({
        api: SO_API(), id: id, backUrl: '/sales/orders/',
        detailUrl: function (doc) { return '/sales/orders/' + doc.id + '/'; },
        editable: function (doc) { return doc.status === 'draft'; },
        heading: function (doc) { return doc ? 'Edit ' + doc.number : 'New sales order'; },
        subtitle: 'What the customer is buying, at what price and where it ships from.',
        prepare: async function () {
            const useWarehouses = DRP.hasModule('inventory') && DRP.can('inventory.warehouse.view');
            return {
                taxRates: await DRP.loadTaxRates(),
                warehouses: useWarehouses ? await DRP.optionsFrom(DRP.ctx.urls.inv_warehouses, { active: 'true' }) : [],
            };
        },
        header: function (context, doc) {
            return [
                DRP.partyField('customer_id', 'Customer', DRP.ctx.urls.sales_customers, doc ? { id: doc.customer, label: doc.customer_name } : null),
                { name: 'order_date', label: 'Order date', type: 'date', required: true, col: 3 },
                { name: 'delivery_date', label: 'Deliver by', type: 'date', col: 3 },
                { name: 'warehouse_id', label: 'Ship from warehouse', type: 'select', options: context.warehouses, col: 3, hidden: !context.warehouses.length },
                { name: 'reference', label: "Customer's PO number", type: 'text', maxlength: 100, col: 3 },
                { name: 'payment_terms_days', label: 'Payment terms (days)', type: 'number', min: '0', col: 3, help: "Left empty, the customer's terms are used." },
                { name: 'notes', label: 'Notes', type: 'textarea', col: 12, maxlength: 2000 },
            ];
        },
        headerValues: function (doc) {
            return doc ? { order_date: doc.order_date, delivery_date: doc.delivery_date, warehouse_id: doc.warehouse,
                           reference: doc.reference, payment_terms_days: doc.payment_terms_days, notes: doc.notes }
                       : { order_date: new Date().toLocaleDateString('en-CA') };
        },
        lineColumns: function (context) { return DRP.lineColumns({ priced: true, taxRates: context.taxRates, salePrices: true }); },
        lines: function (doc) { return doc ? DRP.linesToForm(doc.lines) : []; },
        footer: function (rows, context) { return DRP.pricedFooter(rows, context.taxRates); },
        toPayload: function (header, lines) {
            const payload = { customer_id: header.customer_id, order_date: header.order_date, delivery_date: header.delivery_date,
                              warehouse_id: header.warehouse_id, reference: header.reference, notes: header.notes,
                              lines: DRP.linesToPayload(lines, true) };
            if (header.payment_terms_days !== null) payload.payment_terms_days = header.payment_terms_days;
            return payload;
        },
        buttons: [{ label: 'Save and confirm', icon: 'check', primary: true, show: function () { return DRP.can('sales.order.confirm'); },
                    then: function (saved) { return DRP.request('POST', SO_API() + saved.id + '/confirm/', {}); }, notice: 'Order confirmed.' }],
    });
}
