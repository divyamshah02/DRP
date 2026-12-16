const DC_API = () => DRP.ctx.urls.sales_deliveries;

function DeliveriesListInit() {
    new DRP.DataTable({
        el: '#deliveries-table',
        url: DC_API(),
        searchPlaceholder: 'Search number, order, customer or transport',
        defaultOrdering: '-date',
        toolbarActions: DRP.can('sales.delivery.manage') && DRP.can('sales.order.view')
            ? [DRP.el('a', { class: 'btn btn-primary', href: '/sales/orders/?status=confirmed' }, [DRP.icon('plus'), ' Deliver against an order'])] : [],
        filters: [
            { key: 'status', label: 'All statuses', options: [{ value: 'draft', label: 'Draft' }, { value: 'posted', label: 'Posted' }, { value: 'cancelled', label: 'Cancelled' }] },
            { key: 'date_from', label: 'From', type: 'date' },
            { key: 'date_to', label: 'To', type: 'date' },
        ],
        columns: [
            { key: 'number', label: 'Number', sort: 'number', class: 'text-nowrap', render: function (row) { return DRP.docLink(row.number, '/sales/deliveries/' + row.id + '/'); } },
            { key: 'order_number', label: 'Sales order', class: 'text-nowrap', render: function (row) { return DRP.docLink(row.order_number, '/sales/orders/' + row.sales_order + '/'); } },
            { key: 'customer_name', label: 'Customer' },
            { key: 'delivery_date', label: 'Date', sort: 'date', class: 'text-nowrap', render: function (row) { return DRP.fmt.dateOnly(row.delivery_date); } },
            { key: 'warehouse_name', label: 'From', render: function (row) { return row.warehouse_name || '—'; } },
            { key: 'transport', label: 'Transport', render: function (row) { return row.transport || '—'; } },
            { key: 'status', label: 'Status', render: function (row) { return DRP.statusBadge(row.status, row.status_label); } },
        ],
        empty: { title: 'No deliveries yet', text: 'Open a confirmed sales order and choose Deliver goods when the goods go out.' },
    });
}

function DeliveryDetailInit(id) {
    const post = function (action) { return function () { return DRP.request('POST', DC_API() + id + '/' + action + '/', {}); }; };
    new DRP.DocumentDetail({
        api: DC_API(), id: id, backUrl: '/sales/deliveries/', backLabel: 'Deliveries',
        eyebrow: function () { return 'Delivery challan'; },
        title: function (doc) { return doc.number; },
        status: function (doc) { return DRP.statusBadge(doc.status, doc.status_label); },
        facts: function (doc) {
            return [
                ['Sales order', doc.order_number], ['Customer', doc.customer_name], ['Date', DRP.fmt.dateOnly(doc.delivery_date)],
                ['Shipped from', doc.warehouse_name], ['Transport', doc.transport], ['Prepared by', doc.created_by_name],
                doc.stock_entry_number ? ['Stock entry', doc.stock_entry_number] : null,
                doc.posted_at ? ['Posted', DRP.fmt.datetime(doc.posted_at) + (doc.posted_by_name ? ' by ' + doc.posted_by_name : '')] : null,
            ];
        },
        lineColumns: [
            { label: 'Item', render: function (l) {
                return DRP.el('div', {}, [DRP.el('span', { class: 'drp-cell-title', text: l.description }),
                    l.item_sku ? DRP.el('span', { class: 'drp-cell-sub font-monospace', text: l.item_sku }) : null]);
            } },
            { label: 'Delivered', class: 'drp-num text-nowrap', render: function (l) { return DRP.fmt.quantity(l.quantity) + (l.unit ? ' ' + l.unit : ''); } },
            { label: 'Ordered', class: 'drp-num', render: function (l) { return DRP.fmt.quantity(l.order_quantity); } },
            { label: 'Batch', render: function (l) { return l.batch_number; } },
            { label: 'Returned', class: 'drp-num', render: function (l) { return Number(l.returned_quantity) ? DRP.fmt.quantity(l.returned_quantity) : ''; } },
            { label: 'Remarks', render: function (l) { return l.remarks; } },
        ],
        notes: function (doc) { return doc.notes; },
        actions: function (doc) {
            return [
                { label: 'Edit', icon: 'edit', href: '/sales/delivery-form/?id=' + doc.id, show: doc.status === 'draft' && DRP.can('sales.delivery.manage') },
                { label: 'Post delivery', icon: 'check', kind: 'primary', show: doc.status === 'draft' && DRP.can('sales.delivery.post'),
                  run: post('post'), success: 'Delivery posted.',
                  confirm: { title: 'Post ' + doc.number + '?', message: DRP.hasModule('inventory') && doc.warehouse ? 'The order is updated and the stock is taken out of ' + doc.warehouse_name + '.' : 'The order is updated with what was delivered.', confirmText: 'Post delivery' } },
                { label: 'Create invoice', icon: 'receipt', href: '/sales/invoice-form/?order=' + doc.sales_order, show: doc.status === 'posted' && DRP.can('sales.invoice.manage') },
                { label: 'Return goods', icon: 'rotate-ccw', href: '/sales/return-form/?delivery=' + doc.id, show: doc.status === 'posted' && DRP.can('sales.return.manage') },
                { label: 'Print', icon: 'printer', run: function () { DRP.printDocument('sales.delivery', doc.id); return Promise.resolve([false, { cancelled: true }]); } },
                { label: doc.status === 'draft' ? 'Discard draft' : 'Cancel delivery', icon: 'x', kind: 'danger',
                  show: ['draft', 'posted'].includes(doc.status) && DRP.can('sales.delivery.post'),
                  run: post('cancel'), success: 'Delivery cancelled.',
                  confirm: { title: 'Cancel ' + doc.number + '?', message: doc.status === 'posted' ? 'What was delivered is taken off the order and the stock is put back.' : 'The draft is discarded.', danger: true } },
            ];
        },
        related: [{
            title: 'Sales returns', show: function () { return DRP.can('sales.return.view'); },
            load: function (doc) { return DRP.fetchOptions(DRP.ctx.urls.sales_returns, { delivery: doc.id }); },
            columns: [
                { label: 'Return', render: function (r) { return DRP.docLink(r.number, '/sales/returns/' + r.id + '/'); } },
                { label: 'Date', render: function (r) { return DRP.fmt.dateOnly(r.return_date); } },
                { label: 'Reason', render: function (r) { return r.reason; } },
                { label: 'Status', render: function (r) { return DRP.statusBadge(r.status, r.status_label); } },
            ],
        }],
    });
}

function DeliveryFormInit(id) {
    new DRP.DocumentFormPage({
        api: DC_API(), id: id, backUrl: '/sales/deliveries/',
        detailUrl: function (doc) { return '/sales/deliveries/' + doc.id + '/'; },
        editable: function (doc) { return doc.status === 'draft'; },
        heading: function (doc) { return doc ? 'Edit ' + doc.number : 'Deliver goods'; },
        subtitle: 'Enter what is going out. Lines left at zero are not delivered.',
        prepare: async function (params, doc) {
            const orderId = doc ? doc.sales_order : params.get('order');
            if (!orderId || !/^\d+$/.test(String(orderId))) throw new Error('Open a confirmed sales order and choose Deliver goods.');
            const [ok, result] = await DRP.request('GET', DRP.ctx.urls.sales_orders + orderId + '/');
            if (!ok) throw new Error(DRP.errorText(result));
            const order = result.data;
            if (!['confirmed', 'partially_delivered'].includes(order.status)) throw new Error(order.number + ' is ' + order.status_label.toLowerCase() + ' and cannot be delivered.');
            const useWarehouses = DRP.hasModule('inventory') && DRP.can('inventory.warehouse.view');
            return { order: order, warehouses: useWarehouses ? await DRP.optionsFrom(DRP.ctx.urls.inv_warehouses, { active: 'true' }) : [] };
        },
        header: function (context) {
            return [
                { name: 'delivery_date', label: 'Delivery date', type: 'date', required: true, col: 3 },
                { name: 'warehouse_id', label: 'Ship from warehouse', type: 'select', options: context.warehouses, col: 3,
                  required: context.warehouses.length > 0 && context.order.lines.some(function (l) { return l.item; }), hidden: !context.warehouses.length },
                { name: 'transport', label: 'Vehicle or courier', type: 'text', maxlength: 150, col: 3 },
                { name: 'notes', label: 'Notes', type: 'textarea', col: 12, maxlength: 2000 },
            ];
        },
        headerValues: function (doc, params, context) {
            return doc ? { delivery_date: doc.delivery_date, warehouse_id: doc.warehouse, transport: doc.transport, notes: doc.notes }
                       : { delivery_date: new Date().toLocaleDateString('en-CA'), warehouse_id: context.order.warehouse };
        },
        lineColumns: function () {
            return [
                { name: 'order_line_id', label: 'Line', type: 'text', hidden: true },
                { name: 'description', label: 'Item', type: 'computed', width: '14rem', compute: function (row) { return row.data.line.description; } },
                { name: 'ordered', label: 'Ordered', type: 'computed', class: 'drp-num text-nowrap', compute: function (row) { return DRP.fmt.quantity(row.data.line.quantity) + ' ' + row.data.line.unit; } },
                { name: 'outstanding', label: 'Still to deliver', type: 'computed', class: 'drp-num', compute: function (row) { return DRP.fmt.quantity(row.data.line.outstanding); } },
                { name: 'quantity', label: 'Delivering now', type: 'number', step: '0.001', min: '0', class: 'drp-num', width: '7rem' },
                { name: 'batch_number', label: 'Batch', type: 'text', maxlength: 50, width: '8rem' },
                { name: 'remarks', label: 'Remarks', type: 'text', maxlength: 255, width: '8rem' },
            ];
        },
        lines: function (doc, params, context) {
            const existing = {};
            if (doc) doc.lines.forEach(function (l) { existing[l.order_line] = l; });
            return context.order.lines.map(function (line) {
                const saved = existing[line.id];
                return {
                    order_line_id: line.id, __data: { line: line },
                    quantity: saved ? Number(saved.quantity) : (doc ? '' : Number(line.outstanding) || ''),
                    batch_number: saved ? saved.batch_number : '', remarks: saved ? saved.remarks : '',
                };
            });
        },
        fixedLines: true,
        ready: function (form) {
            form.rows.forEach(function (row) { row.enable('batch_number', Boolean(row.data.line.track_batches)); });
        },
        toPayload: function (header, lines, doc) {
            const payload = {
                delivery_date: header.delivery_date, warehouse_id: header.warehouse_id, transport: header.transport, notes: header.notes,
                lines: lines.filter(function (l) { return l.quantity > 0; }).map(function (l) {
                    const out = { order_line_id: Number(l.order_line_id), quantity: l.quantity };
                    if (l.batch_number) out.batch_number = l.batch_number;
                    if (l.remarks) out.remarks = l.remarks;
                    return out;
                }),
            };
            if (!doc) payload.sales_order_id = Number(new URLSearchParams(window.location.search).get('order'));
            return payload;
        },
        buttons: [{ label: 'Save and post', icon: 'check', primary: true, show: function () { return DRP.can('sales.delivery.post'); },
                    then: function (saved) { return DRP.request('POST', DC_API() + saved.id + '/post/', {}); }, notice: 'Delivery posted.' }],
    });
}
