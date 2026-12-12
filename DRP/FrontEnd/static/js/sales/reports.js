function ByCustomerReportInit() {
    new DRP.DataTable({
        el: '#report-table',
        url: DRP.ctx.urls.sales_report_customers,
        searchPlaceholder: 'Search customer',
        filters: [{ key: 'date_from', label: 'From', type: 'date' }, { key: 'date_to', label: 'To', type: 'date' }],
        columns: [
            { key: 'customer_name', label: 'Customer', render: function (row) {
                return DRP.el('div', {}, [
                    DRP.can('sales.customer.view') ? DRP.el('a', { class: 'drp-cell-title', href: '/sales/customers/' + row.customer + '/', text: row.customer_name })
                        : DRP.el('span', { class: 'drp-cell-title', text: row.customer_name }),
                    DRP.el('span', { class: 'drp-cell-sub font-monospace', text: row.customer_code })]);
            } },
            { key: 'invoice_count', label: 'Invoices', class: 'drp-num' },
            { key: 'subtotal', label: 'Before tax', class: 'drp-num', render: function (row) { return DRP.fmt.money(row.subtotal); } },
            { key: 'tax_total', label: 'Tax', class: 'drp-num', render: function (row) { return DRP.fmt.money(row.tax_total); } },
            { key: 'total', label: 'Invoiced', class: 'drp-num', render: function (row) { return DRP.fmt.money(row.total); } },
            { key: 'credited', label: 'Credited', class: 'drp-num', render: function (row) { return Number(row.credited) ? DRP.fmt.money(row.credited) : '—'; } },
            { key: 'paid', label: 'Paid', class: 'drp-num', render: function (row) { return DRP.fmt.money(row.paid); } },
            { key: 'balance', label: 'Still owed', class: 'drp-num', render: function (row) { return Number(row.balance) ? DRP.fmt.money(row.balance) : '—'; } },
        ],
        empty: { title: 'Nothing invoiced yet', text: 'Issued invoices appear here, grouped by customer. Drafts and cancelled invoices are left out.' },
    });
}

function ReceivablesReportInit() {
    new DRP.DataTable({
        el: '#report-table',
        url: DRP.ctx.urls.sales_report_receivables,
        searchPlaceholder: 'Search invoice or customer',
        filters: [{ key: 'overdue', label: 'All open invoices', options: [{ value: 'true', label: 'Overdue only' }] }],
        columns: [
            { key: 'number', label: 'Invoice', class: 'text-nowrap', render: function (row) { return DRP.docLink(row.number, '/sales/invoices/' + row.id + '/'); } },
            { key: 'customer_name', label: 'Customer' },
            { key: 'invoice_date', label: 'Invoice date', class: 'text-nowrap', render: function (row) { return DRP.fmt.dateOnly(row.invoice_date); } },
            { key: 'due_date', label: 'Due', class: 'text-nowrap', render: function (row) {
                return row.due_date ? DRP.el('span', {}, [DRP.fmt.dateOnly(row.due_date), ' ', row.days_overdue ? DRP.badge(row.days_overdue + (row.days_overdue === 1 ? ' day late' : ' days late'), 'danger') : null]) : '—';
            } },
            { key: 'total', label: 'Total', class: 'drp-num', render: function (row) { return DRP.fmt.money(row.total); } },
            { key: 'paid_amount', label: 'Paid', class: 'drp-num', render: function (row) { return Number(row.paid_amount) ? DRP.fmt.money(row.paid_amount) : '—'; } },
            { key: 'balance', label: 'Owed', class: 'drp-num', render: function (row) { return DRP.fmt.money(row.balance); } },
        ],
        empty: { title: 'Nobody owes you anything', text: 'Issued invoices that are not fully paid appear here.' },
    });
}

function PendingDeliveriesReportInit() {
    new DRP.DataTable({
        el: '#report-table',
        url: DRP.ctx.urls.sales_report_pending,
        searchPlaceholder: 'Search item, order or customer',
        filters: [{ key: 'overdue', label: 'All deliveries', options: [{ value: 'true', label: 'Overdue only' }] }],
        columns: [
            { key: 'order_number', label: 'Sales order', class: 'text-nowrap', render: function (row) { return DRP.docLink(row.order_number, '/sales/orders/' + row.order + '/'); } },
            { key: 'customer_name', label: 'Customer' },
            { key: 'description', label: 'Item' },
            { key: 'delivery_date', label: 'Deliver by', class: 'text-nowrap', render: function (row) {
                return row.delivery_date ? DRP.el('span', {}, [DRP.fmt.dateOnly(row.delivery_date), ' ', row.overdue ? DRP.badge('Overdue', 'danger') : null]) : '—';
            } },
            { key: 'quantity', label: 'Ordered', class: 'drp-num', render: function (row) { return DRP.fmt.quantity(row.quantity); } },
            { key: 'delivered_quantity', label: 'Delivered', class: 'drp-num', render: function (row) { return DRP.fmt.quantity(row.delivered_quantity); } },
            { key: 'pending', label: 'Still to deliver', class: 'drp-num text-nowrap', render: function (row) { return DRP.fmt.quantity(row.pending) + ' ' + row.unit; } },
        ],
        empty: { title: 'Nothing is waiting', text: 'Every confirmed order has been fully delivered.' },
    });
}
