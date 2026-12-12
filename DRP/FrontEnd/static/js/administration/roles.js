const ROLES_API = () => DRP.ctx.urls.roles;

// ---- List ----------------------------------------------------------------
let rolesTable = null;

function RolesListInit() {
    const canManage = DRP.can('core.role.manage');
    const addBtn = canManage ? DRP.el('a', { class: 'btn btn-primary', href: '/administration/role-form/' }, [DRP.icon('plus'), ' Add role']) : null;
    const standardBtn = canManage ? DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary', onClick: openStandardRoles }, [DRP.icon('users'), ' Standard roles']) : null;

    rolesTable = new DRP.DataTable({
        el: '#roles-table',
        url: ROLES_API(),
        searchPlaceholder: 'Search roles',
        defaultOrdering: 'name',
        toolbarActions: [standardBtn, addBtn].filter(Boolean),
        filters: [{ key: 'active', label: 'All statuses', options: [{ value: 'true', label: 'Active' }, { value: 'false', label: 'Inactive' }] }],
        columns: [
            { key: 'name', label: 'Role', sort: 'name', render: function (row) {
                return DRP.el('div', {}, [
                    DRP.el('a', { class: 'drp-cell-title', href: '/administration/role-form/?id=' + row.id, text: row.name }),
                    row.description ? DRP.el('span', { class: 'drp-cell-sub', text: row.description }) : null,
                ]);
            } },
            { key: 'permissions', label: 'Access', render: function (row) {
                if (row.permissions.some(function (p) { return p.code === '*'; })) return DRP.badge('Full access', 'primary');
                return row.permissions.length + (row.permissions.length === 1 ? ' permission' : ' permissions');
            } },
            { key: 'member_count', label: 'Users', class: 'drp-num' },
            { key: 'is_system', label: 'Type', render: function (row) { return row.is_system ? DRP.badge('Built in') : 'Custom'; } },
            { key: 'active', label: 'Status', render: DRP.activeBadge },
        ],
        actions: function (row) {
            return [
                { label: row.is_system || !canManage ? 'View role' : 'Edit role', icon: row.is_system || !canManage ? 'list' : 'edit',
                  onClick: function () { window.location.href = '/administration/role-form/?id=' + row.id; } },
                { label: 'Duplicate role', icon: 'plus', hidden: !canManage || row.is_system,
                  onClick: function () { window.location.href = '/administration/role-form/?copy=' + row.id; } },
                { label: 'Deactivate role', icon: 'ban', danger: true, hidden: !canManage || row.is_system || !row.active, onClick: function () { setRoleActive(row, false); } },
                { label: 'Reactivate role', icon: 'rotate-ccw', hidden: !canManage || row.is_system || row.active, onClick: function () { setRoleActive(row, true); } },
                { label: 'Delete role', icon: 'x', danger: true, hidden: !canManage || row.is_system || row.member_count > 0, onClick: deleteRole },
            ];
        },
        empty: { title: 'No roles yet', text: 'Add the standard roles for your modules, or create your own, then give them to people on the Users page.',
                 actionLabel: canManage ? 'Add role' : null, onAction: function () { window.location.href = '/administration/role-form/'; } },
    });
}

// The usual roles for the modules this company uses, with what each one is for. Ticked ones are added as ordinary roles that can be edited afterwards.
async function openStandardRoles() {
    const [ok, result] = await DRP.request('GET', ROLES_API() + 'standard/');
    if (!ok) { DRP.toast(DRP.errorText(result), 'danger'); return; }
    const boxes = [];
    const groups = new Map();
    result.data.forEach(function (row) { if (!groups.has(row.module_name)) groups.set(row.module_name, []); groups.get(row.module_name).push(row); });
    const node = DRP.el('div', { class: 'd-flex flex-column gap-3' }, Array.from(groups.entries()).map(function (entry) {
        return DRP.el('section', {}, [
            DRP.el('h3', { class: 'drp-eyebrow mb-2', text: entry[0] }),
            DRP.el('div', { class: 'd-flex flex-column gap-2' }, entry[1].map(function (row) {
                const id = 'std-' + row.key.replace('.', '-');
                const box = DRP.el('input', { type: 'checkbox', class: 'form-check-input mt-1 ms-0 float-none flex-shrink-0', id: id, disabled: row.exists, checked: false });
                box.dataset.key = row.key;
                boxes.push(box);
                return DRP.el('div', { class: 'd-flex gap-3 align-items-start p-3 border rounded' + (row.exists ? ' opacity-75' : '') }, [
                    box,
                    DRP.el('label', { class: 'form-check-label flex-grow-1', for: id }, [
                        DRP.el('span', { class: 'fw-semibold d-block', text: row.name }),
                        DRP.el('span', { class: 'text-muted small d-block', text: row.description }),
                        DRP.el('span', { class: 'text-muted small', text: row.permission_count + ' permissions' + (row.scope === 'own' ? ' · own records only' : row.scope === 'team' ? ' · own and team records' : '') }),
                    ]),
                    row.exists ? DRP.badge('Already added') : null,
                ]);
            })),
        ]);
    }));
    DRP.openForm({
        title: 'Standard roles', submitText: 'Add chosen roles', size: 'lg',
        fields: [{ type: 'content', render: function () { return node; } }],
        onSubmit: function () {
            const keys = boxes.filter(function (b) { return b.checked; }).map(function (b) { return b.dataset.key; });
            if (!keys.length) return Promise.resolve([false, { error: 'Tick at least one role to add.' }]);
            return DRP.request('POST', ROLES_API() + 'standard/', { keys: keys });
        },
        onSuccess: function () { DRP.toast('Roles added. You can edit them like any other role.'); rolesTable.reload(); },
    });
}

async function setRoleActive(row, active) {
    if (!active) {
        const confirmed = await DRP.confirm({
            title: 'Deactivate ' + row.name + '?',
            message: row.member_count ? row.member_count + ' user(s) hold this role. They lose its access until it is reactivated.' : 'It can no longer be given to anyone.',
            confirmText: 'Deactivate', danger: true,
        });
        if (!confirmed) return;
    }
    const [ok, result] = await DRP.request('PUT', ROLES_API() + row.id + '/', { active: active });
    if (ok) { DRP.toast(active ? 'Role reactivated.' : 'Role deactivated.'); rolesTable.reload(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}

async function deleteRole(row) {
    const confirmed = await DRP.confirm({ title: 'Delete ' + row.name + '?', message: 'The role is removed for good. Nobody holds it.', confirmText: 'Delete role', danger: true });
    if (!confirmed) return;
    const [ok, result] = await DRP.request('DELETE', ROLES_API() + row.id + '/');
    if (ok) { DRP.toast('Role deleted.'); rolesTable.reload(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}

// ---- Editor --------------------------------------------------------------
// state.rows: code -> { permission, checked, scope, node pieces }
const roleState = { id: 0, role: null, scopes: [], rows: {}, readOnly: false, details: null };

function roleView(name) {
    document.getElementById('state-loading').classList.toggle('d-none', name !== 'loading');
    document.getElementById('state-error').classList.toggle('d-none', name !== 'error');
    document.getElementById('role-content').classList.toggle('d-none', name !== 'content');
}

function roleFail(message) {
    document.getElementById('error-text').textContent = message;
    roleView('error');
}

// The widest scope the signed-in user may hand out for a permission; null when they do not hold it.
function grantableScope(code) {
    return DRP.ctx.permissions[code] || null;
}

function scopeAllowed(code, scope) {
    const mine = grantableScope(code);
    if (!mine) return false;
    const order = roleState.scopes.map(function (s) { return s.key; });
    return order.indexOf(scope) <= order.indexOf(mine);
}

async function RoleFormInit(id, copyId) {
    roleState.id = id;
    roleView('loading');

    const sourceId = id || copyId;
    const requests = [DRP.request('GET', DRP.ctx.urls.access_permissions)];
    if (sourceId) requests.push(DRP.request('GET', ROLES_API() + sourceId + '/'));
    const [[permOk, permResult], roleReply] = await Promise.all([requests[0], requests[1] || Promise.resolve([true, null])]);
    if (!permOk) return roleFail(DRP.errorText(permResult));
    if (sourceId && !roleReply[0]) return roleFail(DRP.errorText(roleReply[1]));

    const catalog = permResult.data.permissions.filter(function (p) { return p.code !== '*'; });
    roleState.scopes = permResult.data.scopes;
    const role = sourceId ? roleReply[1].data : null;
    roleState.role = id ? role : null;
    roleState.readOnly = !DRP.can('core.role.manage') || Boolean(id && role.is_system);

    renderRoleHeader(role, id, copyId);
    renderMatrix(catalog, role);
    renderRoleActions();
    roleView('content');
}

function renderRoleHeader(role, id, copyId) {
    const editing = Boolean(id);
    document.getElementById('role-title').textContent = editing ? role.name : (copyId ? 'New role from ' + role.name : 'New role');
    document.getElementById('role-subtitle').textContent = roleState.readOnly
        ? (editing && role.is_system ? 'This built-in role cannot be changed.' : 'You can look at this role but not change it.')
        : 'Choose what people with this role may do.';
    document.title = (editing ? role.name : 'New role') + ' | ' + document.title.split('|').pop().trim();

    roleState.details = new DRP.Fields([
        { name: 'name', label: 'Role name', type: 'text', required: true, maxlength: 100, col: 4, disabled: roleState.readOnly, placeholder: 'For example Buyer' },
        { name: 'description', label: 'Description', type: 'text', maxlength: 255, col: 8, disabled: roleState.readOnly, placeholder: 'Who is this for?' },
    ], role ? { name: copyId && !id ? 'Copy of ' + role.name : role.name, description: role.description } : {});
    document.getElementById('role-details').replaceChildren(...roleState.details.node.children);

    const notice = document.getElementById('role-notice');
    const full = role && role.permissions.some(function (p) { return p.code === '*'; });
    notice.textContent = full ? 'This role has full access to everything in every enabled module, so there is nothing to pick.' : '';
    notice.classList.toggle('d-none', !full);
}

function moduleName(key) {
    const known = DRP.ctx.modules.find(function (m) { return m.key === key; });
    if (known) return known.name;
    return key === 'core' ? 'Core platform' : key.charAt(0).toUpperCase() + key.slice(1);
}

function renderMatrix(catalog, role) {
    const existing = {};
    if (role) role.permissions.forEach(function (p) { existing[p.code] = p.scope; });
    roleState.rows = {};

    const byModule = {};
    catalog.forEach(function (p) { (byModule[p.module_key] = byModule[p.module_key] || []).push(p); });
    // Modules in the order of the module catalog; the core platform last.
    const position = function (key) {
        if (key === 'core') return 1000;
        const index = DRP.ctx.modules.findIndex(function (m) { return m.key === key; });
        return index === -1 ? 999 : index;
    };
    const order = Object.keys(byModule).sort(function (a, b) { return position(a) - position(b) || a.localeCompare(b); });

    const cards = order.map(function (moduleKey) {
        const permissions = byModule[moduleKey];
        const count = DRP.el('span', { class: 'text-muted small' });
        const tools = roleState.readOnly ? null : DRP.el('div', { class: 'd-flex gap-2' }, [
            DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary btn-sm', onClick: function () { setModule(permissions, true); } }, 'Select all'),
            DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary btn-sm', onClick: function () { setModule(permissions, false); } }, 'Clear'),
        ]);

        const groups = {};
        permissions.slice().sort(function (a, b) { return actionRank(a.code) - actionRank(b.code); })
            .forEach(function (p) { (groups[p.group] = groups[p.group] || []).push(p); });
        const body = [];
        Object.keys(groups).forEach(function (groupName) {
            body.push(DRP.el('tr', { class: 'drp-matrix-group' }, DRP.el('th', { colspan: '2', scope: 'colgroup', text: groupName })));
            groups[groupName].forEach(function (permission) { body.push(permissionRow(permission, existing)); });
        });

        const card = DRP.el('div', { class: 'card' }, [
            DRP.el('div', { class: 'card-header d-flex align-items-center justify-content-between flex-wrap gap-2' }, [
                DRP.el('div', { class: 'd-flex align-items-baseline gap-3' }, [DRP.el('span', { text: moduleName(moduleKey) }), count]), tools]),
            DRP.el('div', { class: 'drp-table-wrap' }, DRP.el('table', { class: 'table align-middle mb-0 drp-matrix' }, [
                DRP.el('thead', {}, DRP.el('tr', {}, [DRP.el('th', { scope: 'col', text: 'Permission' }), DRP.el('th', { scope: 'col', text: 'Applies to', class: 'text-end' })])),
                DRP.el('tbody', {}, body),
            ])),
        ]);
        card.__count = count;
        card.__permissions = permissions;
        return card;
    });

    document.getElementById('role-matrix').replaceChildren(...cards);
    roleState.cards = cards;
    refreshCounts();
}

// Within a group: look first, then change, then approve or remove.
function actionRank(code) {
    const action = code.split('.').pop();
    const order = ['view', 'create', 'manage', 'update', 'post', 'approve', 'close', 'cancel', 'deactivate'];
    const rank = order.indexOf(action);
    return rank === -1 ? order.length : rank;
}

function permissionRow(permission, existing) {
    const code = permission.code;
    const has = Object.prototype.hasOwnProperty.call(existing, code);
    const canGrant = !roleState.readOnly && (has || Boolean(grantableScope(code)));
    // A permission the role already has but you do not hold stays as it is; you can only remove it.
    const locked = roleState.readOnly || (!has && !grantableScope(code));

    const id = 'perm-' + code.replace(/[^a-z0-9]/gi, '-');
    const box = DRP.el('input', { type: 'checkbox', class: 'form-check-input', id: id, disabled: locked });
    box.checked = has;

    const scope = DRP.el('select', { class: 'form-select form-select-sm', 'aria-label': 'Applies to for ' + permission.label, disabled: locked || !has }, []);
    const widest = grantableScope(code) || existing[code] || 'organization';
    const order = roleState.scopes.map(function (s) { return s.key; });
    roleState.scopes.forEach(function (s) {
        if (order.indexOf(s.key) <= order.indexOf(widest) || s.key === existing[code]) scope.append(DRP.el('option', { value: s.key, text: s.label }));
    });
    scope.value = has ? existing[code] : (scope.querySelector('option[value="organization"]') ? 'organization' : scope.options[scope.options.length - 1].value);

    const row = { permission: permission, box: box, scope: scope };
    roleState.rows[code] = row;
    box.addEventListener('change', function () { scope.disabled = !box.checked || locked; refreshCounts(); });
    scope.addEventListener('change', refreshCounts);

    const scopeCell = permission.scopable
        ? DRP.el('td', { class: 'text-end', style: 'width:15rem' }, scope)
        : DRP.el('td', { class: 'text-end text-muted small', text: 'Always whole organization' });
    return DRP.el('tr', {}, [
        DRP.el('td', {}, DRP.el('div', { class: 'form-check' }, [
            box, DRP.el('label', { class: 'form-check-label', for: id }, [
                permission.label,
                DRP.el('span', { class: 'drp-cell-sub font-monospace', text: code }),
                !canGrant && !has && !roleState.readOnly ? DRP.el('span', { class: 'drp-cell-sub', text: 'You do not hold this permission, so you cannot grant it.' }) : null,
            ])])),
        scopeCell,
    ]);
}

function setModule(permissions, checked) {
    permissions.forEach(function (permission) {
        const row = roleState.rows[permission.code];
        if (!row || row.box.disabled) return;
        row.box.checked = checked;
        row.scope.disabled = !checked;
    });
    refreshCounts();
}

function refreshCounts() {
    let total = 0;
    (roleState.cards || []).forEach(function (card) {
        const selected = card.__permissions.filter(function (p) { return roleState.rows[p.code].box.checked; }).length;
        total += selected;
        card.__count.textContent = selected + ' of ' + card.__permissions.length + ' allowed';
    });
    document.getElementById('role-summary').textContent = total + (total === 1 ? ' permission' : ' permissions') + ' selected';
}

function renderRoleActions() {
    const box = document.getElementById('role-actions');
    if (roleState.readOnly) { box.replaceChildren(DRP.el('a', { class: 'btn btn-outline-secondary', href: '/administration/roles/', text: 'Back to roles' })); return; }
    box.replaceChildren(
        DRP.el('a', { class: 'btn btn-outline-secondary', href: '/administration/roles/', text: 'Cancel' }),
        DRP.el('button', { type: 'button', class: 'btn btn-primary', id: 'btn-save-role', onClick: saveRole }, [DRP.icon('check'), roleState.id ? ' Save changes' : ' Create role']));
}

async function saveRole() {
    const errorBox = document.getElementById('role-error');
    errorBox.classList.add('d-none');

    const details = roleState.details.collect();
    if (!details) { errorBox.textContent = 'Enter a name for the role.'; errorBox.classList.remove('d-none'); return; }

    const permissions = [];
    Object.keys(roleState.rows).forEach(function (code) {
        const row = roleState.rows[code];
        if (row.box.checked) permissions.push({ code: code, scope: row.permission.scopable ? row.scope.value : 'organization' });
    });

    const button = document.getElementById('btn-save-role');
    button.disabled = true;
    const body = { name: details.name, description: details.description, permissions: permissions };
    const [ok, result] = roleState.id
        ? await DRP.request('PUT', ROLES_API() + roleState.id + '/', body)
        : await DRP.request('POST', ROLES_API(), body);
    button.disabled = false;

    if (!ok) { errorBox.textContent = DRP.errorText(result); errorBox.classList.remove('d-none'); errorBox.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); return; }
    window.location.href = '/administration/roles/';
}
