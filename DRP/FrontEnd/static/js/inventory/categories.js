let categoriesTable = null;

function CategoriesPageInit() {
    const canManage = DRP.can('inventory.category.manage');
    const addBtn = canManage
        ? DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: function () { openCategoryForm(null); } }, [DRP.icon('plus'), ' Add category'])
        : null;

    categoriesTable = new DRP.DataTable({
        el: '#categories-table',
        url: DRP.ctx.urls.inv_categories,
        searchPlaceholder: 'Search categories',
        defaultOrdering: 'name',
        toolbarActions: addBtn ? [addBtn] : [],
        filters: [{ key: 'active', label: 'All statuses', options: [{ value: 'true', label: 'Active' }, { value: 'false', label: 'Inactive' }] }],
        columns: [
            { key: 'name', label: 'Name', sort: 'name', render: function (row) { return DRP.el('span', { class: 'drp-cell-title', text: row.name }); } },
            { key: 'description', label: 'Description' },
            { key: 'active', label: 'Status', render: DRP.activeBadge },
        ],
        actions: function (row) {
            return [
                { label: 'Edit category', icon: 'edit', hidden: !canManage, onClick: openCategoryForm },
                { label: 'Deactivate category', icon: 'ban', danger: true, hidden: !canManage || !row.active, onClick: deactivateCategory },
                { label: 'Reactivate category', icon: 'rotate-ccw', hidden: !canManage || row.active, onClick: reactivateCategory },
            ];
        },
        empty: { title: 'No categories yet', text: 'Categories group items, for example Raw material or Packaging.', actionLabel: canManage ? 'Add category' : null, onAction: function () { openCategoryForm(null); } },
    });
}

function openCategoryForm(row) {
    const editing = row !== null;
    DRP.openForm({
        title: editing ? 'Edit category' : 'Add category',
        submitText: editing ? 'Save changes' : 'Create category',
        size: 'md',
        values: row || {},
        fields: [
            { name: 'name', label: 'Name', type: 'text', required: true, maxlength: 100, col: 12 },
            { name: 'description', label: 'Description', type: 'text', maxlength: 255, col: 12 },
        ],
        onSubmit: function (body) {
            return editing
                ? DRP.request('PUT', DRP.ctx.urls.inv_categories + row.id + '/', body)
                : DRP.request('POST', DRP.ctx.urls.inv_categories, body);
        },
        onSuccess: function () { DRP.toast(editing ? 'Category updated.' : 'Category created.'); categoriesTable.reload(); },
    });
}

async function deactivateCategory(row) {
    const confirmed = await DRP.confirm({
        title: 'Deactivate ' + row.name + '?',
        message: 'It will no longer be offered for new items. Items already in it keep it.',
        confirmText: 'Deactivate', danger: true,
    });
    if (!confirmed) return;
    const [ok, result] = await DRP.request('DELETE', DRP.ctx.urls.inv_categories + row.id + '/');
    if (ok) { DRP.toast('Category deactivated.'); categoriesTable.reload(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}

async function reactivateCategory(row) {
    const [ok, result] = await DRP.request('PUT', DRP.ctx.urls.inv_categories + row.id + '/', { active: true });
    if (ok) { DRP.toast('Category reactivated.'); categoriesTable.reload(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}
