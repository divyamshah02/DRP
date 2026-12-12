let warehousesTable = null;

function WarehousesPageInit() {
    const canManage = DRP.can('inventory.warehouse.manage');
    const addBtn = canManage
        ? DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: function () { openWarehouseForm(null); } }, [DRP.icon('plus'), ' Add warehouse'])
        : null;

    warehousesTable = new DRP.DataTable({
        el: '#warehouses-table',
        url: DRP.ctx.urls.inv_warehouses,
        searchPlaceholder: 'Search name or code',
        defaultOrdering: 'name',
        toolbarActions: addBtn ? [addBtn] : [],
        filters: [{ key: 'active', label: 'All statuses', options: [{ value: 'true', label: 'Active' }, { value: 'false', label: 'Inactive' }] }],
        columns: [
            { key: 'name', label: 'Name', sort: 'name', render: function (row) { return DRP.el('span', { class: 'drp-cell-title', text: row.name }); } },
            { key: 'code', label: 'Code', sort: 'code', render: function (row) { return DRP.el('span', { class: 'font-monospace', text: row.code }); } },
            { key: 'branch_name', label: 'Branch', render: function (row) { return row.branch_name || 'No branch'; } },
            { key: 'address', label: 'Address' },
            { key: 'active', label: 'Status', render: DRP.activeBadge },
        ],
        actions: function (row) {
            return [
                { label: 'Edit warehouse', icon: 'edit', hidden: !canManage, onClick: openWarehouseForm },
                { label: 'Deactivate warehouse', icon: 'ban', danger: true, hidden: !canManage || !row.active, onClick: deactivateWarehouse },
                { label: 'Reactivate warehouse', icon: 'rotate-ccw', hidden: !canManage || row.active, onClick: reactivateWarehouse },
            ];
        },
        empty: { title: 'No warehouses yet', text: 'Add a warehouse before recording stock.', actionLabel: canManage ? 'Add warehouse' : null, onAction: function () { openWarehouseForm(null); } },
    });
}

async function openWarehouseForm(row) {
    const editing = row !== null;
    const branches = DRP.can('core.branch.view') ? await DRP.optionsFrom(DRP.ctx.urls.branches, { active: 'true' }) : [];

    DRP.openForm({
        title: editing ? 'Edit warehouse' : 'Add warehouse',
        submitText: editing ? 'Save changes' : 'Create warehouse',
        values: row || {},
        fields: [
            { name: 'name', label: 'Name', type: 'text', required: true, maxlength: 150 },
            { name: 'code', label: 'Code', type: 'text', required: true, maxlength: 20, help: 'A short unique code, for example MAIN.' },
            { name: 'branch', label: 'Branch', type: 'select', options: branches, placeholder: 'No branch', col: 12, hidden: !branches.length,
              help: 'Users limited to certain branches only see the warehouses of their branches.' },
            { name: 'address', label: 'Address', type: 'text', maxlength: 255, col: 12 },
        ],
        onSubmit: function (body) {
            return editing
                ? DRP.request('PUT', DRP.ctx.urls.inv_warehouses + row.id + '/', body)
                : DRP.request('POST', DRP.ctx.urls.inv_warehouses, body);
        },
        onSuccess: function () { DRP.toast(editing ? 'Warehouse updated.' : 'Warehouse created.'); warehousesTable.reload(); },
    });
}

async function deactivateWarehouse(row) {
    const confirmed = await DRP.confirm({
        title: 'Deactivate ' + row.name + '?',
        message: 'New stock entries can no longer use it. Its stock and history stay as they are.',
        confirmText: 'Deactivate', danger: true,
    });
    if (!confirmed) return;
    const [ok, result] = await DRP.request('DELETE', DRP.ctx.urls.inv_warehouses + row.id + '/');
    if (ok) { DRP.toast('Warehouse deactivated.'); warehousesTable.reload(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}

async function reactivateWarehouse(row) {
    const [ok, result] = await DRP.request('PUT', DRP.ctx.urls.inv_warehouses + row.id + '/', { active: true });
    if (ok) { DRP.toast('Warehouse reactivated.'); warehousesTable.reload(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}
