async function LedgerPageInit() {
    const itemId = new URLSearchParams(window.location.search).get('item');
    const params = itemId && /^\d+$/.test(itemId) ? { item: itemId } : {};

    if (params.item) showItemFilter(params.item);

    new DRP.DataTable({
        el: '#ledger-table',
        url: DRP.ctx.urls.inv_ledger,
        params: params,
        pageSize: 20,
        searchPlaceholder: 'Search entry, SKU or item',
        filters: [
            { key: 'movement_type', label: 'All movement types', options: [
                { value: 'inward', label: 'Inward' }, { value: 'outward', label: 'Outward' },
                { value: 'transfer_in', label: 'Transfer in' }, { value: 'transfer_out', label: 'Transfer out' },
                { value: 'adjustment', label: 'Adjustment' },
            ] },
            { key: 'warehouse', label: 'All warehouses', options: function () {
                return DRP.can('inventory.warehouse.view') ? DRP.optionsFrom(DRP.ctx.urls.inv_warehouses) : [];
            } },
            { key: 'date_from', label: 'From', type: 'date' },
            { key: 'date_to', label: 'To', type: 'date' },
        ],
        columns: [
            { key: 'movement_date', label: 'Date', class: 'text-nowrap', render: function (row) { return DRP.fmt.dateOnly(row.movement_date); } },
            { key: 'entry_number', label: 'Entry', class: 'text-nowrap', render: function (row) {
                return DRP.el('a', { href: '/inventory/entries/' + row.entry + '/', class: 'font-monospace', text: row.entry_number });
            } },
            { key: 'movement_type_label', label: 'Type', class: 'text-nowrap', render: function (row) {
                return row.reversal_of ? DRP.badge(row.movement_type_label + ' (reversed)', 'danger') : DRP.badge(row.movement_type_label);
            } },
            { key: 'item_name', label: 'Item', render: function (row) {
                return DRP.el('div', {}, [
                    DRP.el('span', { class: 'drp-cell-title', text: row.item_name }),
                    DRP.el('span', { class: 'drp-cell-sub font-monospace', text: row.item_sku + (row.batch_number ? ' · batch ' + row.batch_number : '') }),
                ]);
            } },
            { key: 'warehouse_name', label: 'Warehouse' },
            { key: 'quantity', label: 'Quantity', class: 'drp-num text-nowrap', render: function (row) {
                const positive = Number(row.quantity) > 0;
                return DRP.el('span', { class: positive ? 'drp-qty-in' : 'drp-qty-out', text: (positive ? '+' : '') + DRP.fmt.quantity(row.quantity) + ' ' + row.unit });
            } },
            { key: 'unit_cost', label: 'Unit cost', class: 'drp-num', render: function (row) { return DRP.fmt.cost(row.unit_cost); } },
            { key: 'value', label: 'Value', class: 'drp-num', render: function (row) { return DRP.fmt.money(row.value); } },
        ],
        empty: { title: 'No stock movements yet', text: 'Movements appear here when stock entries are posted.' },
    });
}

async function showItemFilter(itemId) {
    const notice = DRP.el('div', { class: 'alert alert-info d-flex align-items-center justify-content-between gap-3', role: 'status' }, [
        DRP.el('span', { id: 'ledger-item-label', text: 'Showing movements for one item.' }),
        DRP.el('a', { class: 'btn btn-outline-secondary btn-sm', href: window.location.pathname, text: 'Show all items' }),
    ]);
    document.getElementById('ledger-table').before(notice);

    if (!DRP.can('inventory.item.view')) return;
    const [ok, result] = await DRP.request('GET', DRP.ctx.urls.inv_items + itemId + '/');
    if (ok) document.getElementById('ledger-item-label').textContent = 'Showing movements for ' + result.data.sku + ' · ' + result.data.name + '.';
}
