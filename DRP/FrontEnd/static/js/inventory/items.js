let itemsTable = null;

function ItemsPageInit() {
    const canManage = DRP.can('inventory.item.manage');
    const addBtn = canManage
        ? DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: function () { openItemForm(null); } }, [DRP.icon('plus'), ' Add item'])
        : null;

    itemsTable = new DRP.DataTable({
        el: '#items-table',
        url: DRP.ctx.urls.inv_items,
        searchPlaceholder: 'Search SKU or name',
        defaultOrdering: 'sku',
        toolbarActions: addBtn ? [addBtn] : [],
        filters: [
            { key: 'active', label: 'All statuses', options: [{ value: 'true', label: 'Active' }, { value: 'false', label: 'Inactive' }] },
            { key: 'category', label: 'All categories', options: function () {
                return DRP.can('inventory.category.view') ? DRP.optionsFrom(DRP.ctx.urls.inv_categories) : [];
            } },
        ],
        columns: [
            { key: 'sku', label: 'SKU', sort: 'sku', render: function (row) { return DRP.el('span', { class: 'font-monospace', text: row.sku }); } },
            { key: 'name', label: 'Name', sort: 'name', render: function (row) {
                return DRP.el('div', {}, [
                    DRP.el('span', { class: 'drp-cell-title', text: row.name }),
                    row.category_name ? DRP.el('span', { class: 'drp-cell-sub', text: row.category_name }) : null,
                ]);
            } },
            { key: 'unit', label: 'Unit' },
            { key: 'reorder_level', label: 'Reorder level', class: 'drp-num', render: function (row) { return Number(row.reorder_level) > 0 ? DRP.fmt.quantity(row.reorder_level) : ''; } },
            { key: 'track_batches', label: 'Batches', render: function (row) { return row.track_batches ? DRP.badge('Tracked', 'primary') : ''; } },
            { key: 'active', label: 'Status', render: DRP.activeBadge },
        ],
        actions: function (row) {
            return [
                { label: 'View stock movements', icon: 'list', hidden: !DRP.can('inventory.stock.view'), onClick: function () { window.location.href = '/inventory/ledger/?item=' + row.id; } },
                { label: 'Edit item', icon: 'edit', hidden: !canManage, onClick: openItemForm },
                { label: 'Deactivate item', icon: 'ban', danger: true, hidden: !canManage || !row.active, onClick: deactivateItem },
                { label: 'Reactivate item', icon: 'rotate-ccw', hidden: !canManage || row.active, onClick: reactivateItem },
            ];
        },
        empty: { title: 'No items yet', text: 'Add the things you buy, make or sell.', actionLabel: canManage ? 'Add item' : null, onAction: function () { openItemForm(null); } },
    });
}

async function openItemForm(row) {
    const editing = row !== null;
    const categories = DRP.can('inventory.category.view') ? await DRP.optionsFrom(DRP.ctx.urls.inv_categories, { active: 'true' }) : [];

    DRP.openForm({
        title: editing ? 'Edit item' : 'Add item',
        submitText: editing ? 'Save changes' : 'Create item',
        values: row ? Object.assign({}, row, { reorder_level: Number(row.reorder_level), sale_price: Number(row.sale_price) }) : { unit: 'pcs', reorder_level: 0, sale_price: 0 },
        fields: [
            { name: 'sku', label: 'SKU', type: 'text', required: true, maxlength: 50, help: 'A unique code. It is shown in capitals.' },
            { name: 'name', label: 'Name', type: 'text', required: true, maxlength: 200 },
            { name: 'category', label: 'Category', type: 'select', options: categories, hidden: !categories.length },
            { name: 'unit', label: 'Unit', type: 'text', required: true, maxlength: 20, help: 'For example pcs, kg, litre or box.' },
            { name: 'sale_price', label: 'Selling price', type: 'number', step: '0.0001', min: '0', hidden: !DRP.hasModule('sales'), help: 'Filled in on sales lines. 0 means enter it each time.' },
            { name: 'reorder_level', label: 'Reorder level', type: 'number', step: '0.001', min: '0', help: 'Stock at or below this is flagged as low. 0 turns it off.' },
            { name: 'track_batches', label: 'Track batches', type: 'checkbox', col: 6,
              help: editing ? 'Cannot change once the item has stock history.' : 'Record a batch number (and expiry) on every movement.' },
            { name: 'description', label: 'Description', type: 'textarea', col: 12, maxlength: 2000 },
        ],
        onSubmit: function (body) {
            if (body.reorder_level === null) body.reorder_level = 0;
            if (body.sale_price === null || body.sale_price === undefined) body.sale_price = 0;
            return editing
                ? DRP.request('PUT', DRP.ctx.urls.inv_items + row.id + '/', body)
                : DRP.request('POST', DRP.ctx.urls.inv_items, body);
        },
        onSuccess: function () { DRP.toast(editing ? 'Item updated.' : 'Item created.'); itemsTable.reload(); },
    });
}

async function deactivateItem(row) {
    const confirmed = await DRP.confirm({
        title: 'Deactivate ' + row.name + '?',
        message: 'It can no longer be used on new documents. Stock and history stay as they are.',
        confirmText: 'Deactivate', danger: true,
    });
    if (!confirmed) return;
    const [ok, result] = await DRP.request('DELETE', DRP.ctx.urls.inv_items + row.id + '/');
    if (ok) { DRP.toast('Item deactivated.'); itemsTable.reload(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}

async function reactivateItem(row) {
    const [ok, result] = await DRP.request('PUT', DRP.ctx.urls.inv_items + row.id + '/', { active: true });
    if (ok) { DRP.toast('Item reactivated.'); itemsTable.reload(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}
