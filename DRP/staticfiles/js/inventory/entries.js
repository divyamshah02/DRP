const ENTRY_STATUS = { draft: [null, 'Draft'], posted: ['success', 'Posted'], cancelled: ['danger', 'Cancelled'] };
const ENTRY_TYPES = [
    { value: 'inward', label: 'Stock inward' },
    { value: 'outward', label: 'Stock outward' },
    { value: 'transfer', label: 'Warehouse transfer' },
    { value: 'adjustment', label: 'Stock adjustment' },
];

function entryStatusBadge(status) {
    const entry = ENTRY_STATUS[status] || [null, status];
    return DRP.badge(entry[1], entry[0]);
}

function EntriesPageInit() {
    let toolbarActions = [];
    if (DRP.can('inventory.entry.manage')) {
        const menu = DRP.el('ul', { class: 'dropdown-menu dropdown-menu-end' }, ENTRY_TYPES.map(function (type) {
            return DRP.el('li', {}, DRP.el('a', { class: 'dropdown-item', href: '/inventory/entry-form/?type=' + type.value, text: type.label }));
        }));
        toolbarActions = [DRP.el('div', { class: 'dropdown' }, [
            DRP.el('button', { type: 'button', class: 'btn btn-primary dropdown-toggle', 'data-bs-toggle': 'dropdown', 'aria-expanded': 'false' }, [DRP.icon('plus'), ' New entry']),
            menu,
        ])];
    }

    new DRP.DataTable({
        el: '#entries-table',
        url: DRP.ctx.urls.inv_entries,
        searchPlaceholder: 'Search number or reference',
        defaultOrdering: '-date',
        toolbarActions: toolbarActions,
        filters: [
            { key: 'entry_type', label: 'All types', options: ENTRY_TYPES },
            { key: 'status', label: 'All statuses', options: [{ value: 'draft', label: 'Draft' }, { value: 'posted', label: 'Posted' }, { value: 'cancelled', label: 'Cancelled' }] },
            { key: 'warehouse', label: 'All warehouses', options: function () {
                return DRP.can('inventory.warehouse.view') ? DRP.optionsFrom(DRP.ctx.urls.inv_warehouses) : [];
            } },
            { key: 'date_from', label: 'From', type: 'date' },
            { key: 'date_to', label: 'To', type: 'date' },
        ],
        columns: [
            { key: 'number', label: 'Number', sort: 'number', class: 'text-nowrap', render: function (row) {
                return DRP.el('a', { href: '/inventory/entries/' + row.id + '/', class: 'font-monospace drp-cell-title', text: row.number });
            } },
            { key: 'entry_date', label: 'Date', sort: 'date', class: 'text-nowrap', render: function (row) { return DRP.fmt.dateOnly(row.entry_date); } },
            { key: 'entry_type_label', label: 'Type' },
            { key: 'from_warehouse_name', label: 'Warehouse', render: function (row) {
                if (row.from_warehouse_name && row.to_warehouse_name) return row.from_warehouse_name + ' → ' + row.to_warehouse_name;
                return row.from_warehouse_name || row.to_warehouse_name;
            } },
            { key: 'line_count', label: 'Lines', class: 'drp-num' },
            { key: 'status', label: 'Status', render: function (row) { return entryStatusBadge(row.status); } },
            { key: 'created_by_name', label: 'Created by' },
        ],
        empty: {
            title: 'No stock entries yet', text: 'Record stock coming in, going out, moving or being corrected.',
        },
    });
}
