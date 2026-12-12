function ByVendorReportInit() {
    new DRP.DataTable({
        el: '#report-table',
        url: DRP.ctx.urls.proc_report_vendors,
        searchPlaceholder: 'Search vendor',
        filters: [{ key: 'date_from', label: 'From', type: 'date' }, { key: 'date_to', label: 'To', type: 'date' }],
        columns: [
            { key: 'vendor_name', label: 'Vendor', render: function (row) {
                return DRP.el('div', {}, [
                    DRP.can('procurement.vendor.view') ? DRP.el('a', { class: 'drp-cell-title', href: '/procurement/vendors/' + row.vendor + '/', text: row.vendor_name })
                        : DRP.el('span', { class: 'drp-cell-title', text: row.vendor_name }),
                    DRP.el('span', { class: 'drp-cell-sub font-monospace', text: row.vendor_code })]);
            } },
            { key: 'order_count', label: 'Orders', class: 'drp-num' },
            { key: 'subtotal', label: 'Before tax', class: 'drp-num', render: function (row) { return DRP.fmt.money(row.subtotal); } },
            { key: 'tax_total', label: 'Tax', class: 'drp-num', render: function (row) { return DRP.fmt.money(row.tax_total); } },
            { key: 'total', label: 'Total', class: 'drp-num', render: function (row) { return DRP.fmt.money(row.total); } },
        ],
        empty: { title: 'No purchases yet', text: 'Approved purchase orders appear here, grouped by vendor. Drafts and cancelled orders are left out.' },
    });
}

function PendingReportInit() {
    new DRP.DataTable({
        el: '#report-table',
        url: DRP.ctx.urls.proc_report_pending,
        searchPlaceholder: 'Search item, order or vendor',
        filters: [{ key: 'overdue', label: 'All deliveries', options: [{ value: 'true', label: 'Overdue only' }] }],
        columns: [
            { key: 'order_number', label: 'Purchase order', class: 'text-nowrap', render: function (row) { return DRP.docLink(row.order_number, '/procurement/orders/' + row.order + '/'); } },
            { key: 'vendor_name', label: 'Vendor' },
            { key: 'description', label: 'Item' },
            { key: 'expected_date', label: 'Expected', class: 'text-nowrap', render: function (row) {
                return row.expected_date ? DRP.el('span', {}, [DRP.fmt.dateOnly(row.expected_date), ' ', row.overdue ? DRP.badge('Overdue', 'danger') : null]) : '—';
            } },
            { key: 'quantity', label: 'Ordered', class: 'drp-num', render: function (row) { return DRP.fmt.quantity(row.quantity); } },
            { key: 'received_quantity', label: 'Received', class: 'drp-num', render: function (row) { return DRP.fmt.quantity(row.received_quantity); } },
            { key: 'pending', label: 'Still to receive', class: 'drp-num text-nowrap', render: function (row) { return DRP.fmt.quantity(row.pending) + ' ' + row.unit; } },
        ],
        empty: { title: 'Nothing is waiting', text: 'Every approved order has been fully received.' },
    });
}
