let usersTable = null;

function UsersPageInit() {
    const addBtn = DRP.can('core.user.create')
        ? DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: function () { openUserForm(null); } },
            [DRP.icon('plus'), ' Add user'])
        : null;

    usersTable = new DRP.DataTable({
        el: '#users-table',
        url: DRP.ctx.urls.users,
        searchPlaceholder: 'Search name, email or code',
        defaultOrdering: 'name',
        toolbarActions: addBtn ? [addBtn] : [],
        filters: [
            { key: 'active', label: 'All statuses', options: [{ value: 'true', label: 'Active' }, { value: 'false', label: 'Inactive' }] },
            { key: 'department', label: 'All departments', options: () => optionsFrom(DRP.ctx.urls.departments) },
            { key: 'role', label: 'All roles', options: () => DRP.can('core.role.view') ? optionsFrom(DRP.ctx.urls.roles) : [] },
        ],
        columns: [
            { key: 'name', label: 'Name', sort: 'name', render: renderName },
            { key: 'roles', label: 'Roles', render: renderRoles },
            { key: 'department_name', label: 'Department' },
            { key: 'branches', label: 'Branches', render: function (row) { return row.all_branches ? 'All branches' : row.branches.map(function (b) { return b.name; }).join(', '); } },
            { key: 'active', label: 'Status', render: function (row) { return DRP.el('span', { class: 'drp-badge ' + (row.active ? 'drp-badge-success' : ''), text: row.active ? 'Active' : 'Inactive' }); } },
        ],
        actions: function (row) {
            return [
                { label: 'Edit user', icon: 'edit', hidden: !DRP.can('core.user.update'), onClick: openUserForm },
                { label: 'Deactivate user', icon: 'ban', danger: true, hidden: !row.active || row.user.id === DRP.ctx.user.id || !DRP.can('core.user.deactivate'), onClick: deactivateUser },
                { label: 'Reactivate user', icon: 'rotate-ccw', hidden: row.active || !DRP.can('core.user.deactivate'), onClick: reactivateUser },
            ];
        },
        empty: { title: 'No users yet', text: 'Add the first person to your organization.', actionLabel: DRP.can('core.user.create') ? 'Add user' : null, onAction: function () { openUserForm(null); } },
    });
}

async function optionsFrom(url, params) {
    const rows = await DRP.fetchOptions(url, params);
    return rows.map(function (row) { return { value: row.id, label: row.name }; });
}

function renderName(row) {
    return DRP.el('div', {}, [
        DRP.el('span', { class: 'drp-cell-title', text: row.user.first_name || row.user.last_name ? (row.user.first_name + ' ' + row.user.last_name).trim() : row.user.email }),
        DRP.el('span', { class: 'drp-cell-sub', text: row.user.email + (row.designation ? ' · ' + row.designation : '') }),
    ]);
}

function renderRoles(row) {
    if (!row.roles.length) return '';
    return DRP.el('div', { class: 'd-flex flex-wrap gap-1' }, row.roles.map(function (r) { return DRP.el('span', { class: 'drp-badge drp-badge-primary', text: r.name }); }));
}

async function openUserForm(row) {
    const editing = row !== null;
    const canAssignRoles = DRP.can('core.role.view');

    const [departments, branches, roles, members] = await Promise.all([
        optionsFrom(DRP.ctx.urls.departments, { active: 'true' }),
        optionsFrom(DRP.ctx.urls.branches, { active: 'true' }),
        canAssignRoles ? optionsFrom(DRP.ctx.urls.roles) : [],
        DRP.fetchOptions(DRP.ctx.urls.users, { active: 'true' }),
    ]);
    const managers = members
        .filter(function (m) { return !editing || m.id !== row.id; })
        .map(function (m) { return { value: m.id, label: (m.user.first_name + ' ' + m.user.last_name).trim() || m.user.email }; });

    const values = editing ? {
        first_name: row.user.first_name, last_name: row.user.last_name, email: row.user.email,
        contact_number: row.user.contact_number, employee_code: row.employee_code, designation: row.designation,
        department_id: row.department, reports_to_id: row.reports_to, all_branches: row.all_branches,
        branch_ids: row.branches.map(function (b) { return b.id; }), role_ids: row.roles.map(function (r) { return r.id; }),
    } : {};

    DRP.openForm({
        title: editing ? 'Edit user' : 'Add user',
        submitText: editing ? 'Save changes' : 'Create user',
        values: values,
        fields: [
            { name: 'first_name', label: 'First name', type: 'text', required: true, maxlength: 150 },
            { name: 'last_name', label: 'Last name', type: 'text', maxlength: 150 },
            { name: 'email', label: 'Email address', type: 'email', required: !editing, disabled: editing, autocomplete: 'off', help: editing ? 'The sign-in email cannot be changed.' : null },
            { name: 'password', label: editing ? 'New password' : 'Password', type: 'password', required: !editing, help: editing ? 'Leave blank to keep the current password.' : 'At least 8 characters.' },
            { name: 'contact_number', label: 'Phone', type: 'tel', maxlength: 20 },
            { name: 'employee_code', label: 'Employee code', type: 'text', maxlength: 30 },
            { name: 'designation', label: 'Designation', type: 'text', maxlength: 100 },
            { name: 'department_id', label: 'Department', type: 'select', options: departments },
            { name: 'reports_to_id', label: 'Reports to', type: 'select', options: managers },
            { type: 'heading', label: 'Access' },
            { name: 'all_branches', label: 'Can work across all branches', type: 'checkbox', col: 12 },
            { name: 'branch_ids', label: 'Branches', type: 'checklist', options: branches, col: 12 },
            { name: 'role_ids', label: 'Roles', type: 'checklist', options: roles, col: 12, hidden: !canAssignRoles },
        ],
        onSubmit: function (form) {
            const body = Object.assign({}, form);
            if (editing) delete body.email;
            if (!body.password) delete body.password;
            if (!canAssignRoles) delete body.role_ids;
            return editing
                ? DRP.request('PUT', DRP.ctx.urls.users + row.id + '/', body)
                : DRP.request('POST', DRP.ctx.urls.users, body);
        },
        onSuccess: function () {
            DRP.toast(editing ? 'User updated.' : 'User created.');
            usersTable.reload();
        },
    });
}

async function deactivateUser(row) {
    const name = (row.user.first_name + ' ' + row.user.last_name).trim() || row.user.email;
    const confirmed = await DRP.confirm({
        title: 'Deactivate ' + name + '?',
        message: 'They will no longer be able to sign in. Their history is kept and you can reactivate them later.',
        confirmText: 'Deactivate', danger: true,
    });
    if (!confirmed) return;

    const [ok, result] = await DRP.request('DELETE', DRP.ctx.urls.users + row.id + '/');
    if (ok) { DRP.toast('User deactivated.'); usersTable.reload(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}

async function reactivateUser(row) {
    const [ok, result] = await DRP.request('PUT', DRP.ctx.urls.users + row.id + '/', { active: true });
    if (ok) { DRP.toast('User reactivated.'); usersTable.reload(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}
