let departmentsTable = null;

function DepartmentsPageInit() {
    const canManage = DRP.can('core.department.manage');
    const addBtn = canManage
        ? DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: function () { openDepartmentForm(null); } }, [DRP.icon('plus'), ' Add department'])
        : null;

    departmentsTable = new DRP.DataTable({
        el: '#departments-table',
        url: DRP.ctx.urls.departments,
        searchPlaceholder: 'Search name or code',
        defaultOrdering: 'name',
        toolbarActions: addBtn ? [addBtn] : [],
        filters: [
            { key: 'active', label: 'All statuses', options: [{ value: 'true', label: 'Active' }, { value: 'false', label: 'Inactive' }] },
            { key: 'branch', label: 'All branches', options: function () {
                return DRP.can('core.branch.view')
                    ? DRP.fetchOptions(DRP.ctx.urls.branches).then(function (rows) { return rows.map(function (b) { return { value: b.id, label: b.name }; }); })
                    : [];
            } },
        ],
        columns: [
            { key: 'name', label: 'Name', sort: 'name', render: function (row) { return DRP.el('span', { class: 'drp-cell-title', text: row.name }); } },
            { key: 'code', label: 'Code', sort: 'code', render: function (row) { return DRP.el('span', { class: 'font-monospace', text: row.code }); } },
            { key: 'branch_name', label: 'Branch', render: function (row) { return row.branch_name || 'All branches'; } },
            { key: 'active', label: 'Status', render: function (row) { return DRP.el('span', { class: 'drp-badge ' + (row.active ? 'drp-badge-success' : ''), text: row.active ? 'Active' : 'Inactive' }); } },
        ],
        actions: function (row) {
            return [
                { label: 'Edit department', icon: 'edit', hidden: !canManage, onClick: openDepartmentForm },
                { label: 'Deactivate department', icon: 'ban', danger: true, hidden: !canManage || !row.active, onClick: deactivateDepartment },
                { label: 'Reactivate department', icon: 'rotate-ccw', hidden: !canManage || row.active, onClick: reactivateDepartment },
            ];
        },
        empty: { title: 'No departments yet', text: 'Add the departments people work in.', actionLabel: canManage ? 'Add department' : null, onAction: function () { openDepartmentForm(null); } },
    });
}

async function openDepartmentForm(row) {
    const editing = row !== null;
    const branches = DRP.can('core.branch.view')
        ? (await DRP.fetchOptions(DRP.ctx.urls.branches, { active: 'true' })).map(function (b) { return { value: b.id, label: b.name }; })
        : [];

    DRP.openForm({
        title: editing ? 'Edit department' : 'Add department',
        submitText: editing ? 'Save changes' : 'Create department',
        values: row ? { name: row.name, code: row.code, branch: row.branch } : {},
        fields: [
            { name: 'name', label: 'Name', type: 'text', required: true, maxlength: 150 },
            { name: 'code', label: 'Code', type: 'text', required: true, maxlength: 20, help: 'A short unique code, for example SALES.' },
            { name: 'branch', label: 'Branch', type: 'select', placeholder: 'All branches', options: branches, col: 12, hidden: !branches.length },
        ],
        onSubmit: function (body) {
            return editing
                ? DRP.request('PUT', DRP.ctx.urls.departments + row.id + '/', body)
                : DRP.request('POST', DRP.ctx.urls.departments, body);
        },
        onSuccess: function () { DRP.toast(editing ? 'Department updated.' : 'Department created.'); departmentsTable.reload(); },
    });
}

async function deactivateDepartment(row) {
    const confirmed = await DRP.confirm({
        title: 'Deactivate ' + row.name + '?',
        message: 'It will no longer be offered when assigning people. Existing records stay linked to it.',
        confirmText: 'Deactivate', danger: true,
    });
    if (!confirmed) return;
    const [ok, result] = await DRP.request('DELETE', DRP.ctx.urls.departments + row.id + '/');
    if (ok) { DRP.toast('Department deactivated.'); departmentsTable.reload(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}

async function reactivateDepartment(row) {
    const [ok, result] = await DRP.request('PUT', DRP.ctx.urls.departments + row.id + '/', { active: true });
    if (ok) { DRP.toast('Department reactivated.'); departmentsTable.reload(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}
