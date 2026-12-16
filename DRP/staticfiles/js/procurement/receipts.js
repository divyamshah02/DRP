const GRN_API = () => DRP.ctx.urls.proc_receipts;

function ReceiptsListInit() {
    new DRP.DataTable({
        el: '#receipts-table',
        url: GRN_API(),
        searchPlaceholder: 'Search number, order, vendor or delivery note',
        defaultOrdering: '-date',
        toolbarActions: DRP.can('procurement.receipt.manage') && DRP.can('procurement.order.view')
            ? [DRP.el('a', { class: 'btn btn-primary', href: '/procurement/orders/?status=approved' }, [DRP.icon('plus'), ' Receive against an order'])] : [],
        filters: [
            { key: 'status', label: 'All statuses', options: [{ value: 'draft', label: 'Draft' }, { value: 'posted', label: 'Posted' }, { value: 'cancelled', label: 'Cancelled' }] },
            { key: 'date_from', label: 'From', type: 'date' },
            { key: 'date_to', label: 'To', type: 'date' },
        ],
        columns: [
            { key: 'number', label: 'Number', sort: 'number', class: 'text-nowrap', render: function (row) { return DRP.docLink(row.number, '/procurement/receipts/' + row.id + '/'); } },
            { key: 'order_number', label: 'Purchase order', class: 'text-nowrap', render: function (row) { return DRP.docLink(row.order_number, '/procurement/orders/' + row.purchase_order + '/'); } },
            { key: 'vendor_name', label: 'Vendor' },
            { key: 'receipt_date', label: 'Date', sort: 'date', class: 'text-nowrap', render: function (row) { return DRP.fmt.dateOnly(row.receipt_date); } },
            { key: 'warehouse_name', label: 'Warehouse', render: function (row) { return row.warehouse_name || '—'; } },
            { key: 'delivery_note', label: 'Delivery note', render: function (row) { return row.delivery_note || '—'; } },
            { key: 'status', label: 'Status', render: function (row) { return DRP.statusBadge(row.status, row.status_label); } },
        ],
        empty: { title: 'No goods receipts yet', text: 'Open an approved purchase order and choose Receive goods when the delivery arrives.' },
    });
}

function ReceiptDetailInit(id) {
    const post = function (action) { return function () { return DRP.request('POST', GRN_API() + id + '/' + action + '/', {}); }; };
    new DRP.DocumentDetail({
        api: GRN_API(), id: id, backUrl: '/procurement/receipts/', backLabel: 'Goods receipts',
        eyebrow: function () { return 'Goods receipt'; },
        title: function (doc) { return doc.number; },
        status: function (doc) { return DRP.statusBadge(doc.status, doc.status_label); },
        facts: function (doc) {
            return [
                ['Purchase order', doc.order_number], ['Vendor', doc.vendor_name], ['Date', DRP.fmt.dateOnly(doc.receipt_date)],
                ['Warehouse', doc.warehouse_name], ['Delivery note', doc.delivery_note], ['Received by', doc.created_by_name],
                doc.stock_entry_number ? ['Stock entry', doc.stock_entry_number] : null,
                doc.posted_at ? ['Posted', DRP.fmt.datetime(doc.posted_at) + (doc.posted_by_name ? ' by ' + doc.posted_by_name : '')] : null,
            ];
        },
        lineColumns: [
            { label: 'Item', render: function (l) {
                return DRP.el('div', {}, [DRP.el('span', { class: 'drp-cell-title', text: l.description }),
                    l.item_sku ? DRP.el('span', { class: 'drp-cell-sub font-monospace', text: l.item_sku }) : null]);
            } },
            { label: 'Received', class: 'drp-num text-nowrap', render: function (l) { return DRP.fmt.quantity(l.quantity) + (l.unit ? ' ' + l.unit : ''); } },
            { label: 'Ordered', class: 'drp-num', render: function (l) { return DRP.fmt.quantity(l.order_quantity); } },
            { label: 'Batch', render: function (l) { return l.batch_number ? l.batch_number + (l.expiry_date ? ' (expires ' + DRP.fmt.dateOnly(l.expiry_date) + ')' : '') : ''; } },
            { label: 'Unit cost', class: 'drp-num', render: function (l) { return Number(l.unit_cost) ? DRP.fmt.cost(l.unit_cost) : ''; } },
            { label: 'Returned', class: 'drp-num', render: function (l) { return Number(l.returned_quantity) ? DRP.fmt.quantity(l.returned_quantity) : ''; } },
        ],
        notes: function (doc) { return doc.notes; },
        actions: function (doc) {
            return [
                { label: 'Edit', icon: 'edit', href: '/procurement/receipt-form/?id=' + doc.id, show: doc.status === 'draft' && DRP.can('procurement.receipt.manage') },
                { label: 'Post receipt', icon: 'check', kind: 'primary', show: doc.status === 'draft' && DRP.can('procurement.receipt.post'),
                  run: post('post'), success: 'Receipt posted.',
                  confirm: { title: 'Post ' + doc.number + '?', message: DRP.hasModule('inventory') && doc.warehouse ? 'The order is updated and the stock is added to ' + doc.warehouse_name + '.' : 'The order is updated with what was received.', confirmText: 'Post receipt' } },
                { label: 'Return goods', icon: 'rotate-ccw', href: '/procurement/return-form/?receipt=' + doc.id, show: doc.status === 'posted' && DRP.can('procurement.return.manage') },
                { label: doc.status === 'draft' ? 'Discard draft' : 'Cancel receipt', icon: 'x', kind: 'danger',
                  show: ['draft', 'posted'].includes(doc.status) && DRP.can('procurement.receipt.post'),
                  run: post('cancel'), success: 'Receipt cancelled.',
                  confirm: { title: 'Cancel ' + doc.number + '?', message: doc.status === 'posted' ? 'What was received is taken off the order and any stock added is reversed. This only works if the stock has not been used.' : 'The draft is discarded.', danger: true } },
            ];
        },
        related: [{
            title: 'Purchase returns', show: function () { return DRP.can('procurement.return.view'); },
            load: function (doc) { return DRP.fetchOptions(DRP.ctx.urls.proc_returns, { receipt: doc.id }); },
            columns: [
                { label: 'Return', render: function (r) { return DRP.docLink(r.number, '/procurement/returns/' + r.id + '/'); } },
                { label: 'Date', render: function (r) { return DRP.fmt.dateOnly(r.return_date); } },
                { label: 'Reason', render: function (r) { return r.reason; } },
                { label: 'Status', render: function (r) { return DRP.statusBadge(r.status, r.status_label); } },
            ],
        }],
    });
}

function ReceiptFormInit(id) {
    new DRP.DocumentFormPage({
        api: GRN_API(), id: id, backUrl: '/procurement/receipts/',
        detailUrl: function (doc) { return '/procurement/receipts/' + doc.id + '/'; },
        editable: function (doc) { return doc.status === 'draft'; },
        heading: function (doc) { return doc ? 'Edit ' + doc.number : 'Receive goods'; },
        subtitle: 'Enter what actually arrived. Lines left at zero are not received.',
        prepare: async function (params, doc) {
            const orderId = doc ? doc.purchase_order : params.get('order');
            if (!orderId || !/^\d+$/.test(orderId)) throw new Error('Open an approved purchase order and choose Receive goods.');
            const [ok, result] = await DRP.request('GET', DRP.ctx.urls.proc_orders + orderId + '/');
            if (!ok) throw new Error(DRP.errorText(result));
            const order = result.data;
            if (!['approved', 'partially_received'].includes(order.status)) throw new Error(order.number + ' is ' + order.status_label.toLowerCase() + ' and cannot receive goods.');
            const useWarehouses = DRP.hasModule('inventory') && DRP.can('inventory.warehouse.view');
            return { order: order, warehouses: useWarehouses ? await DRP.optionsFrom(DRP.ctx.urls.inv_warehouses, { active: 'true' }) : [] };
        },
        header: function (context) {
            return [
                { name: 'receipt_date', label: 'Date received', type: 'date', required: true, col: 3 },
                { name: 'warehouse_id', label: 'Receiving warehouse', type: 'select', options: context.warehouses, col: 3,
                  required: context.warehouses.length > 0 && context.order.lines.some(function (l) { return l.item; }), hidden: !context.warehouses.length },
                { name: 'delivery_note', label: "Vendor's delivery note", type: 'text', maxlength: 100, col: 3 },
                { name: 'notes', label: 'Notes', type: 'textarea', col: 12, maxlength: 2000 },
            ];
        },
        headerValues: function (doc, params, context) {
            return doc ? { receipt_date: doc.receipt_date, warehouse_id: doc.warehouse, delivery_note: doc.delivery_note, notes: doc.notes }
                       : { receipt_date: new Date().toLocaleDateString('en-CA'), warehouse_id: context.order.delivery_warehouse };
        },
        lineColumns: function (context) {
            return [
                { name: 'order_line_id', label: 'Line', type: 'text', hidden: true },
                { name: 'description', label: 'Item', type: 'computed', width: '14rem', compute: function (row) { return row.data.line.description; } },
                { name: 'ordered', label: 'Ordered', type: 'computed', class: 'drp-num text-nowrap', compute: function (row) { return DRP.fmt.quantity(row.data.line.quantity) + ' ' + row.data.line.unit; } },
                { name: 'outstanding', label: 'Still to receive', type: 'computed', class: 'drp-num', compute: function (row) { return DRP.fmt.quantity(row.data.line.outstanding); } },
                { name: 'quantity', label: 'Receiving now', type: 'number', step: '0.001', min: '0', class: 'drp-num', width: '7rem' },
                { name: 'batch_number', label: 'Batch', type: 'text', maxlength: 50, width: '8rem' },
                { name: 'expiry_date', label: 'Expiry', type: 'date', width: '9rem' },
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
                    batch_number: saved ? saved.batch_number : '', expiry_date: saved ? saved.expiry_date : '', remarks: saved ? saved.remarks : '',
                };
            });
        },
        fixedLines: true,
        ready: function (form) {
            form.rows.forEach(function (row) {
                const tracked = Boolean(row.data.line.track_batches);
                row.enable('batch_number', tracked);
                row.enable('expiry_date', tracked);
            });
        },
        toPayload: function (header, lines, doc) {
            const payload = {
                receipt_date: header.receipt_date, warehouse_id: header.warehouse_id, delivery_note: header.delivery_note, notes: header.notes,
                lines: lines.filter(function (l) { return l.quantity > 0; }).map(function (l) {
                    const out = { order_line_id: Number(l.order_line_id), quantity: l.quantity };
                    if (l.batch_number) out.batch_number = l.batch_number;
                    if (l.expiry_date) out.expiry_date = l.expiry_date;
                    if (l.remarks) out.remarks = l.remarks;
                    return out;
                }),
            };
            if (!doc) payload.purchase_order_id = Number(new URLSearchParams(window.location.search).get('order'));
            return payload;
        },
        buttons: [{ label: 'Save and post', icon: 'check', primary: true, show: function () { return DRP.can('procurement.receipt.post'); },
                    then: function (saved) { return DRP.request('POST', GRN_API() + saved.id + '/post/', {}); }, notice: 'Receipt posted.' }],
    });
}
