let branchesTable = null;

function BranchesPageInit() {
    const canManage = DRP.can('core.branch.manage');
    const addBtn = canManage
        ? DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: function () { openBranchForm(null); } }, [DRP.icon('plus'), ' Add branch'])
        : null;

    branchesTable = new DRP.DataTable({
        el: '#branches-table',
        url: DRP.ctx.urls.branches,
        searchPlaceholder: 'Search name, code or city',
        defaultOrdering: 'name',
        toolbarActions: addBtn ? [addBtn] : [],
        filters: [
            { key: 'active', label: 'All statuses', options: [{ value: 'true', label: 'Active' }, { value: 'false', label: 'Inactive' }] },
        ],
        columns: [
            { key: 'name', label: 'Name', sort: 'name', render: function (row) {
                return DRP.el('div', {}, [
                    DRP.el('span', { class: 'drp-cell-title', text: row.name }),
                    row.is_head_office ? DRP.el('span', { class: 'drp-cell-sub', text: 'Head office' }) : null,
                ]);
            } },
            { key: 'code', label: 'Code', sort: 'code', render: function (row) { return DRP.el('span', { class: 'font-monospace', text: row.code }); } },
            { key: 'city', label: 'City', sort: 'city' },
            { key: 'country', label: 'Country' },
            { key: 'active', label: 'Status', render: function (row) { return DRP.el('span', { class: 'drp-badge ' + (row.active ? 'drp-badge-success' : ''), text: row.active ? 'Active' : 'Inactive' }); } },
        ],
        actions: function (row) {
            return [
                { label: 'Edit branch', icon: 'edit', hidden: !canManage, onClick: openBranchForm },
                { label: 'Deactivate branch', icon: 'ban', danger: true, hidden: !canManage || !row.active, onClick: deactivateBranch },
                { label: 'Reactivate branch', icon: 'rotate-ccw', hidden: !canManage || row.active, onClick: reactivateBranch },
            ];
        },
        empty: { title: 'No branches yet', text: 'Add the places your organization operates from.', actionLabel: canManage ? 'Add branch' : null, onAction: function () { openBranchForm(null); } },
    });
}

function openBranchForm(row) {
    const editing = row !== null;
    DRP.openForm({
        title: editing ? 'Edit branch' : 'Add branch',
        submitText: editing ? 'Save changes' : 'Create branch',
        values: row || {},
        fields: [
            { name: 'name', label: 'Name', type: 'text', required: true, maxlength: 150 },
            { name: 'code', label: 'Code', type: 'text', required: true, maxlength: 20, help: 'A short unique code, for example HO or PLANT1.' },
            { name: 'address', label: 'Address', type: 'text', col: 12, maxlength: 255 },
            { name: 'city', label: 'City', type: 'text', maxlength: 100 },
            { name: 'state', label: 'State or region', type: 'text', maxlength: 100 },
            { name: 'country', label: 'Country', type: 'text', maxlength: 100 },
            { name: 'postal_code', label: 'Postal code', type: 'text', maxlength: 20 },
            { name: 'is_head_office', label: 'This is the head office', type: 'checkbox', col: 12 },
        ],
        onSubmit: function (body) {
            return editing
                ? DRP.request('PUT', DRP.ctx.urls.branches + row.id + '/', body)
                : DRP.request('POST', DRP.ctx.urls.branches, body);
        },
        onSuccess: function () { DRP.toast(editing ? 'Branch updated.' : 'Branch created.'); branchesTable.reload(); },
    });
}

async function deactivateBranch(row) {
    const confirmed = await DRP.confirm({
        title: 'Deactivate ' + row.name + '?',
        message: 'It will no longer be offered for new work. Existing records stay linked to it.',
        confirmText: 'Deactivate', danger: true,
    });
    if (!confirmed) return;
    const [ok, result] = await DRP.request('DELETE', DRP.ctx.urls.branches + row.id + '/');
    if (ok) { DRP.toast('Branch deactivated.'); branchesTable.reload(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}

async function reactivateBranch(row) {
    const [ok, result] = await DRP.request('PUT', DRP.ctx.urls.branches + row.id + '/', { active: true });
    if (ok) { DRP.toast('Branch reactivated.'); branchesTable.reload(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}
