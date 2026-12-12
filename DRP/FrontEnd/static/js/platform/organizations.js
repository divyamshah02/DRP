// DRP platform console: customers (organizations), their subscriptions, modules and administrators.
const ORGS = () => DRP.ctx.urls.platform_orgs;

const SUB_KINDS = { trial: 'warning', active: 'success', expired: 'danger', suspended: 'danger' };
const SUB_LABELS = { trial: 'Trial', active: 'Active', expired: 'Expired', suspended: 'Suspended' };

function subscriptionBadge(subscription) {
    if (!subscription) return DRP.badge('None');
    return DRP.badge(SUB_LABELS[subscription.effective_status] || subscription.effective_status, SUB_KINDS[subscription.effective_status]);
}

// The date a subscription runs to, whichever field applies.
function subscriptionEnd(subscription) {
    if (!subscription) return null;
    return subscription.status === 'trial' ? subscription.trial_ends_on : subscription.end_date;
}

function subscriptionSummary(subscription) {
    const end = subscriptionEnd(subscription);
    return DRP.el('div', {}, [subscriptionBadge(subscription),
        end ? DRP.el('span', { class: 'drp-cell-sub', text: 'until ' + DRP.fmt.dateOnly(end) }) : DRP.el('span', { class: 'drp-cell-sub', text: 'no end date' })]);
}

// A readable temporary password that passes the platform's password rules.
function generatePassword() {
    const words = ['Maple', 'River', 'Cobalt', 'Harbor', 'Falcon', 'Meadow', 'Copper', 'Willow', 'Summit', 'Lantern'];
    const bytes = new Uint32Array(3);
    crypto.getRandomValues(bytes);
    return words[bytes[0] % words.length] + '-' + words[bytes[1] % words.length] + '-' + String(1000 + (bytes[2] % 9000)) + '!';
}

function slugify(text) {
    return text.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 40);
}

// ---- Dashboard -------------------------------------------------------------
async function PlatformDashboardInit() {
    const [ok, result] = await DRP.request('GET', DRP.ctx.urls.platform_summary);
    if (!ok) {
        const box = document.getElementById('summary-error');
        box.textContent = DRP.errorText(result);
        box.classList.remove('d-none');
        return;
    }
    const data = result.data;
    const stat = function (label, value, hint, href) {
        return DRP.el('div', { class: 'col-sm-6 col-xl-3' }, DRP.el('a', { class: 'drp-stat', href: href }, [
            DRP.el('span', { class: 'drp-eyebrow', text: label }),
            DRP.el('span', { class: 'drp-stat-value', text: DRP.fmt.number(value, 0) }),
            DRP.el('span', { class: 'drp-stat-link', text: hint }),
        ]));
    };
    document.getElementById('platform-stats').replaceChildren(
        stat('Organizations', data.active_organizations, data.organizations + ' in total', '/platform/organizations/'),
        stat('Active users', data.users, 'across all organizations', '/platform/organizations/'),
        stat('Ending within 30 days', data.expiring_soon, 'subscriptions and trials', '/platform/organizations/?status=active'),
        stat('Need attention', data.by_status.expired + data.by_status.suspended,
             data.by_status.expired + ' expired, ' + data.by_status.suspended + ' suspended', '/platform/organizations/?status=expired'));

    const recent = document.getElementById('recent-body');
    recent.replaceChildren(...(data.recent.length ? data.recent.map(function (org) {
        return DRP.el('tr', {}, [
            DRP.el('td', {}, DRP.el('div', {}, [DRP.el('a', { class: 'drp-cell-title', href: '/platform/organizations/' + org.id + '/', text: org.name }),
                DRP.el('span', { class: 'drp-cell-sub font-monospace', text: org.slug })])),
            DRP.el('td', { text: (org.subscription && org.subscription.plan_name) || '—' }),
            DRP.el('td', {}, subscriptionBadge(org.subscription)),
            DRP.el('td', { class: 'drp-num', text: org.user_count + ' / ' + org.user_limit }),
        ]);
    }) : [DRP.el('tr', {}, DRP.el('td', { colspan: '4', class: 'text-center text-muted py-4', text: 'No organizations yet.' }))]));

    const peak = Math.max(1, ...data.modules.map(function (m) { return m.organizations; }));
    document.getElementById('adoption').replaceChildren(...(data.modules.length ? data.modules.map(function (m) {
        return DRP.el('div', {}, [
            DRP.el('div', { class: 'd-flex justify-content-between small mb-1' }, [DRP.el('span', { text: m.name }),
                DRP.el('span', { class: 'text-muted', text: m.organizations + (m.organizations === 1 ? ' organization' : ' organizations') })]),
            DRP.el('div', { class: 'progress', role: 'img', 'aria-label': m.name + ' is on for ' + m.organizations + ' organizations' },
                DRP.el('div', { class: 'progress-bar', style: 'width:' + Math.round(m.organizations / peak * 100) + '%' })),
        ]);
    }) : [DRP.el('p', { class: 'text-muted small mb-0', text: 'No modules are switched on yet.' })]));
}

// ---- List ------------------------------------------------------------------
let orgsTable = null;

function OrganizationsListInit() {
    const initialStatus = new URLSearchParams(window.location.search).get('status');
    orgsTable = new DRP.DataTable({
        el: '#orgs-table',
        url: ORGS(),
        searchPlaceholder: 'Search name, address or email',
        defaultOrdering: 'name',
        toolbarActions: [DRP.el('a', { class: 'btn btn-primary', href: '/platform/organization-form/' }, [DRP.icon('plus'), ' New organization'])],
        filters: [
            { key: 'status', label: 'All subscriptions', value: initialStatus || '', options: [
                { value: 'trial', label: 'Trial' }, { value: 'active', label: 'Active' }, { value: 'expired', label: 'Expired' }, { value: 'suspended', label: 'Suspended' }] },
            { key: 'active', label: 'Active and inactive', options: [{ value: 'true', label: 'Active only' }, { value: 'false', label: 'Inactive only' }] },
        ],
        columns: [
            { key: 'name', label: 'Organization', sort: 'name', render: function (row) {
                return DRP.el('div', {}, [DRP.el('a', { class: 'drp-cell-title', href: '/platform/organizations/' + row.id + '/', text: row.name }),
                    DRP.el('span', { class: 'drp-cell-sub font-monospace', text: row.slug })]);
            } },
            { key: 'plan', label: 'Plan', render: function (row) { return (row.subscription && row.subscription.plan_name) || '—'; } },
            { key: 'subscription', label: 'Subscription', render: function (row) { return subscriptionSummary(row.subscription); } },
            { key: 'modules', label: 'Modules', render: function (row) {
                if (!row.modules.length) return DRP.el('span', { class: 'text-muted', text: 'Core only' });
                return DRP.el('div', { class: 'd-flex flex-wrap gap-1' }, row.modules.map(function (m) { return DRP.badge(m.name, 'primary'); }));
            } },
            { key: 'user_count', label: 'Users', class: 'drp-num text-nowrap', render: function (row) { return row.user_count + ' / ' + row.user_limit; } },
            { key: 'created_at', label: 'Created', sort: 'created', class: 'text-nowrap', render: function (row) { return DRP.fmt.date(row.created_at); } },
            { key: 'active', label: 'Status', render: function (row) { return row.active ? DRP.badge('Active', 'success') : DRP.badge('Inactive'); } },
        ],
        actions: function (row) {
            return [{ label: 'Open organization', icon: 'building', onClick: function () { window.location.href = '/platform/organizations/' + row.id + '/'; } }];
        },
        empty: { title: 'No organizations yet', text: 'Create the first customer to get started.', actionLabel: 'New organization',
                 onAction: function () { window.location.href = '/platform/organization-form/'; } },
    });
}

// ---- Create ----------------------------------------------------------------
async function OrganizationFormInit() {
    const [ok, result] = await DRP.request('GET', DRP.ctx.urls.platform_modules);
    document.getElementById('state-loading').classList.add('d-none');
    if (!ok) { document.getElementById('org-form').classList.remove('d-none'); showFormError(DRP.errorText(result)); return; }
    const modules = result.data.filter(function (m) { return !m.is_core; });

    const company = new DRP.Fields([
        { name: 'name', label: 'Organization name', type: 'text', required: true, maxlength: 150, col: 6 },
        { name: 'slug', label: 'Address name', type: 'text', required: true, maxlength: 40, col: 6,
          help: 'Lowercase letters, numbers and dashes. It becomes the sign-in address, for example acme.yourdomain.com. It cannot be changed later.' },
        { name: 'email', label: 'Company email', type: 'email', maxlength: 254, col: 6 },
        { name: 'contact_number', label: 'Phone', type: 'tel', maxlength: 20, col: 3 },
        { name: 'user_limit', label: 'User limit', type: 'number', min: '1', col: 3, value: 25, help: 'How many active users it may have.' },
    ]);
    const admin = new DRP.Fields([
        { name: 'admin_first_name', label: 'Name', type: 'text', maxlength: 150, col: 4 },
        { name: 'admin_email', label: 'Email (sign-in)', type: 'email', required: true, maxlength: 254, col: 4 },
        { name: 'admin_password', label: 'Temporary password', type: 'text', required: true, maxlength: 128, col: 4, value: generatePassword(),
          help: 'Share it with the administrator and ask them to change it after signing in.' },
    ]);
    const subscription = new DRP.Fields([
        { name: 'plan_name', label: 'Plan', type: 'text', maxlength: 100, col: 4, placeholder: 'For example Growth' },
        { name: 'status', label: 'Starts as', type: 'select', required: true, col: 4, value: 'active',
          options: [{ value: 'active', label: 'Active' }, { value: 'trial', label: 'Trial' }] },
        { name: 'end_date', label: 'Valid until', type: 'date', col: 4, help: 'Leave empty for no expiry. A trial without a date runs for 14 days.' },
    ]);
    document.getElementById('section-company').replaceChildren(company.node);
    document.getElementById('section-admin').replaceChildren(admin.node);
    document.getElementById('section-subscription').replaceChildren(subscription.node);

    // The address name follows the organization name until someone edits it.
    const nameInput = company.controls.name.input;
    const slugInput = company.controls.slug.input;
    let slugEdited = false;
    slugInput.addEventListener('input', function () { slugEdited = true; });
    nameInput.addEventListener('input', function () { if (!slugEdited) slugInput.value = slugify(nameInput.value); });

    const boxes = {};
    const grid = document.getElementById('section-modules');
    modules.forEach(function (module) {
        const box = DRP.el('input', { type: 'checkbox', class: 'form-check-input', id: 'module-' + module.key });
        boxes[module.key] = box;
        grid.append(DRP.el('div', { class: 'col-md-6' }, DRP.el('label', { class: 'drp-choice', for: 'module-' + module.key }, [
            box,
            DRP.el('span', { class: 'drp-tile' }, DRP.icon(module.icon)),
            DRP.el('span', {}, [
                DRP.el('span', { class: 'drp-cell-title', text: module.name }),
                module.built ? null : DRP.badge('In development'),
                DRP.el('span', { class: 'drp-cell-sub', text: module.description }),
            ]),
        ])));
    });

    const form = document.getElementById('org-form');
    form.classList.remove('d-none');
    form.addEventListener('submit', async function (event) {
        event.preventDefault();
        showFormError('');
        const a = company.collect();
        const b = admin.collect();
        const c = subscription.collect();
        if (!a || !b || !c) { showFormError('Please fill in the required fields.'); return; }

        const button = document.getElementById('btn-create');
        button.disabled = true;
        const body = Object.assign({}, a, b, c, {
            module_keys: Object.keys(boxes).filter(function (key) { return boxes[key].checked; }),
            end_date: c.end_date || null, user_limit: a.user_limit || 25,
        });
        const [created, reply] = await DRP.request('POST', ORGS(), body);
        if (!created) { button.disabled = false; showFormError(DRP.errorText(reply)); return; }
        const notice = reply.data.name + ' is ready. ' + body.admin_email + ' can sign in with the temporary password you set.';
        window.location.href = '/platform/organizations/' + reply.data.id + '/?notice=' + encodeURIComponent(notice);
    });
}

function showFormError(text) {
    const box = document.getElementById('form-error');
    box.textContent = text;
    box.classList.toggle('d-none', !text);
    if (text) box.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
}

// ---- Detail ----------------------------------------------------------------
const orgState = { id: 0, org: null, users: [] };

function OrganizationDetailInit(id) {
    orgState.id = id;
    document.getElementById('btn-retry').addEventListener('click', loadOrganization);
    document.getElementById('btn-edit-subscription').addEventListener('click', openSubscriptionForm);
    document.getElementById('btn-add-admin').addEventListener('click', openAdministratorForm);
    const notice = new URLSearchParams(window.location.search).get('notice');
    if (notice) { const box = document.getElementById('detail-notice'); box.textContent = notice; box.classList.remove('d-none'); }
    loadOrganization();
}

function orgView(name) {
    ['loading', 'error', 'content'].forEach(function (state) { document.getElementById('state-' + state).classList.toggle('d-none', state !== name); });
}

async function loadOrganization() {
    orgView('loading');
    const [[ok, result], [usersOk, usersResult]] = await Promise.all([
        DRP.request('GET', ORGS() + orgState.id + '/'), DRP.request('GET', ORGS() + orgState.id + '/users/')]);
    if (!ok) { document.getElementById('error-text').textContent = DRP.errorText(result); orgView('error'); return; }
    orgState.org = result.data;
    orgState.users = usersOk ? usersResult.data : [];
    renderOrganization();
    orgView('content');
}

function fact(label, value) {
    return DRP.el('div', {}, [DRP.el('dt', { text: label }), DRP.el('dd', { text: value || '—' })]);
}

function renderOrganization() {
    const org = orgState.org;
    const sub = org.subscription;
    document.getElementById('org-name').textContent = org.name;
    document.getElementById('org-slug').textContent = org.slug;
    document.title = org.name + ' | ' + document.title.split('|').pop().trim();
    document.getElementById('org-badges').replaceChildren(subscriptionBadge(sub), org.active ? DRP.badge('Active', 'success') : DRP.badge('Inactive', 'danger'));

    document.getElementById('org-actions').replaceChildren(
        DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary', onClick: openOrganizationForm }, [DRP.icon('edit'), ' Edit details']),
        org.active
            ? DRP.el('button', { type: 'button', class: 'btn btn-outline-danger', onClick: function () { setOrganizationActive(false); } }, [DRP.icon('ban'), ' Deactivate'])
            : DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: function () { setOrganizationActive(true); } }, [DRP.icon('rotate-ccw'), ' Reactivate']));

    document.getElementById('org-facts').replaceChildren(
        fact('Sign-in address name', org.slug), fact('Legal name', org.legal_name), fact('Email', org.email), fact('Phone', org.contact_number),
        fact('Users', org.user_count + ' of ' + org.user_limit), fact('Created', DRP.fmt.date(org.created_at)));

    document.getElementById('sub-facts').replaceChildren(...[
        fact('Plan', sub.plan_name), fact('Status', SUB_LABELS[sub.effective_status] + (sub.effective_status !== sub.status ? ' (set to ' + SUB_LABELS[sub.status] + ')' : '')),
        fact('Started', DRP.fmt.dateOnly(sub.start_date)),
        fact(sub.status === 'trial' ? 'Trial ends' : 'Valid until', subscriptionEnd(sub) ? DRP.fmt.dateOnly(subscriptionEnd(sub)) : 'No end date'),
        fact('Access', { full: 'Full access', read_only: 'Read only', blocked: 'Blocked' }[sub.access_level]),
        sub.renewed_at ? fact('Last renewed', DRP.fmt.date(sub.renewed_at)) : null].filter(Boolean));

    const quick = [
        DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary btn-sm', onClick: function () { extendSubscription(30); } }, '+ 30 days'),
        DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary btn-sm', onClick: function () { extendSubscription(365); } }, '+ 1 year'),
        sub.status === 'suspended'
            ? DRP.el('button', { type: 'button', class: 'btn btn-primary btn-sm', onClick: function () { saveSubscription({ status: 'active' }, 'Subscription reactivated.'); } }, 'Reactivate')
            : DRP.el('button', { type: 'button', class: 'btn btn-outline-danger btn-sm', onClick: suspendSubscription }, 'Suspend'),
    ];
    document.getElementById('sub-actions').replaceChildren(...quick);

    renderModules();
    renderUsers();
}

// ---- Modules
function renderModules() {
    const list = document.getElementById('module-list');
    list.replaceChildren(...orgState.org.modules.map(function (module) {
        const id = 'switch-' + module.key;
        const toggle = DRP.el('input', { type: 'checkbox', class: 'form-check-input', role: 'switch', id: id, disabled: module.is_core });
        toggle.checked = module.enabled;
        toggle.addEventListener('change', function () { toggleModule(module, toggle); });
        const notes = [];
        if (module.is_core) notes.push(DRP.badge('Always on'));
        else if (!module.built) notes.push(DRP.badge('In development'));
        if (module.requires_names.length) notes.push(DRP.el('span', { class: 'drp-cell-sub', text: 'Needs ' + module.requires_names.join(', ') }));

        return DRP.el('li', { class: 'list-group-item d-flex align-items-center gap-3' }, [
            DRP.el('span', { class: 'drp-tile' }, DRP.icon(module.icon)),
            DRP.el('div', { class: 'flex-grow-1' }, [
                DRP.el('label', { class: 'drp-cell-title d-block', for: id, text: module.name }),
                DRP.el('span', { class: 'text-muted small', text: module.description }), ...notes]),
            DRP.el('div', { class: 'form-check form-switch m-0' }, toggle),
        ]);
    }));
}

async function toggleModule(module, toggle) {
    toggle.disabled = true;
    const [ok, result] = await DRP.request('PUT', ORGS() + orgState.id + '/modules/' + module.key + '/', { enabled: toggle.checked });
    if (!ok) {
        toggle.checked = !toggle.checked;
        toggle.disabled = false;
        DRP.toast(DRP.errorText(result), 'danger');
        return;
    }
    orgState.org = result.data;
    DRP.toast(module.name + (toggle.checked ? ' switched on.' : ' switched off. Its data is kept.'));
    renderOrganization();
}

// ---- Users
function renderUsers() {
    const body = document.getElementById('user-body');
    if (!orgState.users.length) {
        body.replaceChildren(DRP.el('tr', {}, DRP.el('td', { colspan: '5', class: 'text-center text-muted py-4', text: 'No users yet.' })));
        return;
    }
    body.replaceChildren(...orgState.users.map(function (user) {
        const actions = DRP.el('div', { class: 'd-flex gap-1 justify-content-end' }, [
            DRP.el('button', { type: 'button', class: 'btn btn-icon', 'aria-label': 'Set a new password for ' + user.name, title: 'Set a new password', onClick: function () { openPasswordForm(user); } }, DRP.icon('lock')),
            user.active
                ? DRP.el('button', { type: 'button', class: 'btn btn-icon is-danger', 'aria-label': 'Deactivate ' + user.name, title: 'Deactivate', onClick: function () { setUserActive(user, false); } }, DRP.icon('ban'))
                : DRP.el('button', { type: 'button', class: 'btn btn-icon', 'aria-label': 'Reactivate ' + user.name, title: 'Reactivate', onClick: function () { setUserActive(user, true); } }, DRP.icon('rotate-ccw')),
        ]);
        return DRP.el('tr', {}, [
            DRP.el('td', {}, DRP.el('div', {}, [DRP.el('span', { class: 'drp-cell-title', text: user.name }),
                user.name !== user.email ? DRP.el('span', { class: 'drp-cell-sub', text: user.email }) : null])),
            DRP.el('td', {}, DRP.el('div', { class: 'd-flex flex-wrap gap-1' }, user.roles.map(function (r) { return DRP.badge(r, 'primary'); }))),
            DRP.el('td', { class: 'text-nowrap', text: user.last_login ? DRP.fmt.datetime(user.last_login) : 'Never' }),
            DRP.el('td', {}, user.active ? DRP.badge('Active', 'success') : DRP.badge('Inactive')),
            DRP.el('td', { class: 'text-end' }, actions),
        ]);
    }));
}

function openAdministratorForm() {
    DRP.openForm({
        title: 'Add administrator', submitText: 'Add administrator', size: 'md',
        values: { password: generatePassword() },
        fields: [
            { name: 'first_name', label: 'Name', type: 'text', maxlength: 150, col: 12 },
            { name: 'email', label: 'Email (sign-in)', type: 'email', required: true, maxlength: 254, col: 12 },
            { name: 'password', label: 'Temporary password', type: 'text', required: true, maxlength: 128, col: 12, help: 'Share it with them; they should change it after signing in.' },
        ],
        onSubmit: function (values) { return DRP.request('POST', ORGS() + orgState.id + '/administrators/', values); },
        onSuccess: function () { DRP.toast('Administrator added.'); loadOrganization(); },
    });
}

function openPasswordForm(user) {
    DRP.openForm({
        title: 'New password for ' + user.name, submitText: 'Set password', size: 'md',
        values: { password: generatePassword() },
        fields: [{ name: 'password', label: 'New password', type: 'text', required: true, maxlength: 128, col: 12,
                   help: 'It replaces their current password straight away. Share it with them securely.' }],
        onSubmit: function (values) { return DRP.request('POST', ORGS() + orgState.id + '/users/' + user.id + '/password/', values); },
        onSuccess: function () { DRP.toast('Password changed.'); },
    });
}

async function setUserActive(user, active) {
    if (!active) {
        const confirmed = await DRP.confirm({ title: 'Deactivate ' + user.name + '?', message: 'They can no longer sign in. Their history is kept.', confirmText: 'Deactivate', danger: true });
        if (!confirmed) return;
    }
    const [ok, result] = await DRP.request('POST', ORGS() + orgState.id + '/users/' + user.id + '/active/', { active: active });
    if (ok) { DRP.toast(active ? 'User reactivated.' : 'User deactivated.'); loadOrganization(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}

// ---- Details and subscription
function openOrganizationForm() {
    const org = orgState.org;
    DRP.openForm({
        title: 'Edit details', submitText: 'Save changes',
        values: { name: org.name, legal_name: org.legal_name, email: org.email, contact_number: org.contact_number, user_limit: org.user_limit },
        fields: [
            { name: 'name', label: 'Organization name', type: 'text', required: true, maxlength: 150 },
            { name: 'legal_name', label: 'Legal name', type: 'text', maxlength: 200 },
            { name: 'email', label: 'Company email', type: 'email', maxlength: 254 },
            { name: 'contact_number', label: 'Phone', type: 'tel', maxlength: 20 },
            { name: 'user_limit', label: 'User limit', type: 'number', min: '1', required: true, help: 'Cannot be lower than the active users it already has.' },
        ],
        onSubmit: function (values) { return DRP.request('PUT', ORGS() + orgState.id + '/', values); },
        onSuccess: function () { DRP.toast('Details saved.'); loadOrganization(); },
    });
}

async function setOrganizationActive(active) {
    const org = orgState.org;
    if (!active) {
        const confirmed = await DRP.confirm({
            title: 'Deactivate ' + org.name + '?', message: 'Nobody in this organization can sign in until you reactivate it. All data is kept.',
            confirmText: 'Deactivate', danger: true });
        if (!confirmed) return;
    }
    const [ok, result] = await DRP.request('PUT', ORGS() + orgState.id + '/', { active: active });
    if (ok) { DRP.toast(active ? 'Organization reactivated.' : 'Organization deactivated.'); loadOrganization(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}

function openSubscriptionForm() {
    const sub = orgState.org.subscription;
    DRP.openForm({
        title: 'Edit subscription', submitText: 'Save subscription',
        values: { plan_name: sub.plan_name, status: sub.status, start_date: sub.start_date, end_date: sub.end_date, trial_ends_on: sub.trial_ends_on },
        fields: [
            { name: 'plan_name', label: 'Plan', type: 'text', maxlength: 100, col: 6 },
            { name: 'status', label: 'Status', type: 'select', required: true, col: 6,
              options: Object.keys(SUB_LABELS).map(function (key) { return { value: key, label: SUB_LABELS[key] }; }),
              help: 'Active and trial give full access, expired is read only, suspended blocks everyone.' },
            { name: 'start_date', label: 'Start date', type: 'date', required: true, col: 4 },
            { name: 'end_date', label: 'Valid until', type: 'date', col: 4, help: 'Empty means no expiry.' },
            { name: 'trial_ends_on', label: 'Trial ends', type: 'date', col: 4 },
        ],
        onSubmit: function (values) {
            return DRP.request('PUT', ORGS() + orgState.id + '/subscription/',
                Object.assign({}, values, { end_date: values.end_date || null, trial_ends_on: values.trial_ends_on || null }));
        },
        onSuccess: function () { DRP.toast('Subscription saved.'); loadOrganization(); },
    });
}

async function saveSubscription(changes, message) {
    const [ok, result] = await DRP.request('PUT', ORGS() + orgState.id + '/subscription/', changes);
    if (ok) { DRP.toast(message); loadOrganization(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}

function extendSubscription(days) {
    const sub = orgState.org.subscription;
    const base = sub.end_date && sub.end_date > new Date().toLocaleDateString('en-CA') ? new Date(sub.end_date + 'T12:00:00') : new Date();
    base.setDate(base.getDate() + days);
    const end = base.toLocaleDateString('en-CA');
    saveSubscription({ status: 'active', end_date: end }, 'Valid until ' + DRP.fmt.dateOnly(end) + '.');
}

async function suspendSubscription() {
    const confirmed = await DRP.confirm({
        title: 'Suspend ' + orgState.org.name + '?', message: 'Everyone in the organization is blocked until you reactivate it. Nothing is deleted.',
        confirmText: 'Suspend', danger: true });
    if (confirmed) saveSubscription({ status: 'suspended' }, 'Subscription suspended.');
}
