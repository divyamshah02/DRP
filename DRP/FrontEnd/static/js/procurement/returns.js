const PRT_API = () => DRP.ctx.urls.proc_returns;

function ReturnsListInit() {
    new DRP.DataTable({
        el: '#returns-table',
        url: PRT_API(),
        searchPlaceholder: 'Search number, receipt or vendor',
        defaultOrdering: '-date',
        filters: [
            { key: 'status', label: 'All statuses', options: [{ value: 'draft', label: 'Draft' }, { value: 'posted', label: 'Posted' }, { value: 'cancelled', label: 'Cancelled' }] },
            { key: 'date_from', label: 'From', type: 'date' },
            { key: 'date_to', label: 'To', type: 'date' },
        ],
        columns: [
            { key: 'number', label: 'Number', sort: 'number', class: 'text-nowrap', render: function (row) { return DRP.docLink(row.number, '/procurement/returns/' + row.id + '/'); } },
            { key: 'receipt_number', label: 'Goods receipt', class: 'text-nowrap', render: function (row) { return DRP.docLink(row.receipt_number, '/procurement/receipts/' + row.receipt + '/'); } },
            { key: 'vendor_name', label: 'Vendor' },
            { key: 'return_date', label: 'Date', sort: 'date', class: 'text-nowrap', render: function (row) { return DRP.fmt.dateOnly(row.return_date); } },
            { key: 'reason', label: 'Reason', render: function (row) { return row.reason || '—'; } },
            { key: 'status', label: 'Status', render: function (row) { return DRP.statusBadge(row.status, row.status_label); } },
        ],
        empty: { title: 'No purchase returns yet', text: 'Open a posted goods receipt and choose Return goods to send items back to the vendor.' },
    });
}

function ReturnDetailInit(id) {
    const post = function (action) { return function () { return DRP.request('POST', PRT_API() + id + '/' + action + '/', {}); }; };
    new DRP.DocumentDetail({
        api: PRT_API(), id: id, backUrl: '/procurement/returns/', backLabel: 'Purchase returns',
        eyebrow: function () { return 'Purchase return'; },
        title: function (doc) { return doc.number; },
        status: function (doc) { return DRP.statusBadge(doc.status, doc.status_label); },
        facts: function (doc) {
            return [
                ['Goods receipt', doc.receipt_number], ['Vendor', doc.vendor_name], ['Date', DRP.fmt.dateOnly(doc.return_date)],
                ['Reason', doc.reason], ['Created by', doc.created_by_name],
                doc.stock_entry_number ? ['Stock entry', doc.stock_entry_number] : null,
                doc.posted_at ? ['Posted', DRP.fmt.datetime(doc.posted_at) + (doc.posted_by_name ? ' by ' + doc.posted_by_name : '')] : null,
            ];
        },
        lineColumns: [
            { label: 'Item', render: function (l) { return l.description; } },
            { label: 'Batch', render: function (l) { return l.batch_number; } },
            { label: 'Received', class: 'drp-num', render: function (l) { return DRP.fmt.quantity(l.received_quantity); } },
            { label: 'Returned', class: 'drp-num text-nowrap', render: function (l) { return DRP.fmt.quantity(l.quantity) + (l.unit ? ' ' + l.unit : ''); } },
            { label: 'Remarks', render: function (l) { return l.remarks; } },
        ],
        notes: function (doc) { return doc.notes; },
        actions: function (doc) {
            return [
                { label: 'Edit', icon: 'edit', href: '/procurement/return-form/?id=' + doc.id, show: doc.status === 'draft' && DRP.can('procurement.return.manage') },
                { label: 'Post return', icon: 'check', kind: 'primary', show: doc.status === 'draft' && DRP.can('procurement.return.post'),
                  run: post('post'), success: 'Return posted.',
                  confirm: { title: 'Post ' + doc.number + '?', message: 'The goods are taken out of stock and the order can be received again.', confirmText: 'Post return' } },
                { label: doc.status === 'draft' ? 'Discard draft' : 'Cancel return', icon: 'x', kind: 'danger',
                  show: ['draft', 'posted'].includes(doc.status) && DRP.can('procurement.return.post'),
                  run: post('cancel'), success: 'Return cancelled.',
                  confirm: { title: 'Cancel ' + doc.number + '?', message: doc.status === 'posted' ? 'The goods go back into stock and the order is updated again.' : 'The draft is discarded.', danger: true } },
            ];
        },
    });
}

function ReturnFormInit(id) {
    new DRP.DocumentFormPage({
        api: PRT_API(), id: id, backUrl: '/procurement/returns/',
        detailUrl: function (doc) { return '/procurement/returns/' + doc.id + '/'; },
        editable: function (doc) { return doc.status === 'draft'; },
        heading: function (doc) { return doc ? 'Edit ' + doc.number : 'Return goods to vendor'; },
        subtitle: 'Enter how much of each line goes back. Lines left at zero are not returned.',
        prepare: async function (params, doc) {
            const receiptId = doc ? doc.receipt : params.get('receipt');
            if (!receiptId || !/^\d+$/.test(receiptId)) throw new Error('Open a posted goods receipt and choose Return goods.');
            const [ok, result] = await DRP.request('GET', DRP.ctx.urls.proc_receipts + receiptId + '/');
            if (!ok) throw new Error(DRP.errorText(result));
            if (result.data.status !== 'posted') throw new Error(result.data.number + ' is not posted, so nothing can be returned.');
            return { receipt: result.data };
        },
        header: function () {
            return [
                { name: 'return_date', label: 'Date', type: 'date', required: true, col: 3 },
                { name: 'reason', label: 'Reason', type: 'text', maxlength: 255, col: 9, placeholder: 'For example damaged on arrival' },
                { name: 'notes', label: 'Notes', type: 'textarea', col: 12, maxlength: 2000 },
            ];
        },
        headerValues: function (doc) {
            return doc ? { return_date: doc.return_date, reason: doc.reason, notes: doc.notes } : { return_date: new Date().toLocaleDateString('en-CA') };
        },
        lineColumns: function () {
            return [
                { name: 'receipt_line_id', label: 'Line', type: 'text', hidden: true },
                { name: 'description', label: 'Item', type: 'computed', width: '14rem', compute: function (row) { return row.data.line.description + (row.data.line.batch_number ? ' (batch ' + row.data.line.batch_number + ')' : ''); } },
                { name: 'received', label: 'Received', type: 'computed', class: 'drp-num', compute: function (row) { return DRP.fmt.quantity(row.data.line.quantity); } },
                { name: 'available', label: 'Can still return', type: 'computed', class: 'drp-num',
                  compute: function (row) { return DRP.fmt.quantity(Number(row.data.line.quantity) - Number(row.data.line.returned_quantity) + (row.data.own || 0)); } },
                { name: 'quantity', label: 'Returning', type: 'number', step: '0.001', min: '0', class: 'drp-num', width: '7rem' },
                { name: 'remarks', label: 'Remarks', type: 'text', maxlength: 255, width: '10rem' },
            ];
        },
        lines: function (doc, params, context) {
            const existing = {};
            if (doc) doc.lines.forEach(function (l) { existing[l.receipt_line] = l; });
            return context.receipt.lines.map(function (line) {
                const saved = existing[line.id];
                return { receipt_line_id: line.id, __data: { line: line, own: 0 }, quantity: saved ? Number(saved.quantity) : '', remarks: saved ? saved.remarks : '' };
            });
        },
        fixedLines: true,
        toPayload: function (header, lines, doc) {
            const payload = {
                return_date: header.return_date, reason: header.reason, notes: header.notes,
                lines: lines.filter(function (l) { return l.quantity > 0; }).map(function (l) {
                    const out = { receipt_line_id: Number(l.receipt_line_id), quantity: l.quantity };
                    if (l.remarks) out.remarks = l.remarks;
                    return out;
                }),
            };
            if (!doc) payload.receipt_id = Number(new URLSearchParams(window.location.search).get('receipt'));
            return payload;
        },
        buttons: [{ label: 'Save and post', icon: 'check', primary: true, show: function () { return DRP.can('procurement.return.post'); },
                    then: function (saved) { return DRP.request('POST', PRT_API() + saved.id + '/post/', {}); }, notice: 'Return posted.' }],
    });
}
