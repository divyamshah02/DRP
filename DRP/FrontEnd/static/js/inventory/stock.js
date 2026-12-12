function StockPageInit() {
    new DRP.DataTable({
        el: '#stock-table',
        url: DRP.ctx.urls.inv_stock,
        searchPlaceholder: 'Search SKU or name',
        defaultOrdering: 'sku',
        filters: [
            { key: 'warehouse', label: 'All warehouses', options: function () {
                return DRP.can('inventory.warehouse.view') ? DRP.optionsFrom(DRP.ctx.urls.inv_warehouses, { active: 'true' }) : [];
            } },
            { key: 'category', label: 'All categories', options: function () {
                return DRP.can('inventory.category.view') ? DRP.optionsFrom(DRP.ctx.urls.inv_categories) : [];
            } },
            { key: 'below_reorder', label: 'All stock levels', options: [{ value: 'true', label: 'Low stock only' }] },
        ],
        columns: [
            { key: 'sku', label: 'Item', sort: 'sku', render: function (row) {
                return DRP.el('div', {}, [
                    DRP.el('span', { class: 'drp-cell-title', text: row.name }),
                    DRP.el('span', { class: 'drp-cell-sub font-monospace', text: row.sku + (row.category_name ? ' · ' + row.category_name : '') }),
                ]);
            } },
            { key: 'quantity', label: 'On hand', sort: 'quantity', class: 'drp-num', render: function (row) {
                return DRP.el('span', {}, [DRP.fmt.quantity(row.quantity) + ' ' + row.unit]);
            } },
            { key: 'reorder_level', label: 'Reorder level', class: 'drp-num', render: function (row) { return Number(row.reorder_level) > 0 ? DRP.fmt.quantity(row.reorder_level) : ''; } },
            { key: 'low_stock', label: 'Level', render: function (row) { return row.low_stock ? DRP.badge('Low stock', 'warning') : ''; } },
            { key: 'value', label: 'Value', sort: 'value', class: 'drp-num', render: function (row) { return DRP.fmt.money(row.value); } },
        ],
        actions: function (row) {
            return [{ label: 'View stock movements', icon: 'list', onClick: function () { window.location.href = '/inventory/ledger/?item=' + row.item; } }];
        },
        empty: { title: 'No items yet', text: 'Add items and receive stock to see it here.' },
    });
}
