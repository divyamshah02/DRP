const EMP_API = () => DRP.ctx.urls.hr_employees;
const EMPLOYMENT_TYPES = [{ value: 'full_time', label: 'Full time' }, { value: 'part_time', label: 'Part time' },
                          { value: 'contract', label: 'Contract' }, { value: 'intern', label: 'Intern' }];

let employeesTable = null;
let currentEmployee = null;
let afterEmployeeChange = null;

// ---- List ---------------------------------------------------------------------
function EmployeesListInit() {
    const canManage = DRP.can('hr.employee.manage');
    afterEmployeeChange = function () { employeesTable.reload(); };
    employeesTable = new DRP.DataTable({
        el: '#employees-table',
        url: EMP_API(),
        searchPlaceholder: 'Search name, code, email or role',
        defaultOrdering: 'first_name',
        toolbarActions: canManage ? [DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: function () { openEmployeeForm(null); } }, [DRP.icon('plus'), ' Add employee'])] : [],
        filters: [
            { key: 'department', label: 'All departments', options: function () { return DRP.can('core.department.view') ? DRP.optionsFrom(DRP.ctx.urls.departments, { active: 'true' }) : []; } },
            { key: 'type', label: 'All types', options: EMPLOYMENT_TYPES },
            { key: 'active', label: 'Active and left', options: [{ value: 'true', label: 'Active' }, { value: 'false', label: 'Left or inactive' }] },
        ],
        columns: [
            { key: 'first_name', label: 'Name', sort: 'first_name', render: function (row) {
                return DRP.el('div', {}, [DRP.el('a', { class: 'drp-cell-title', href: '/hr/employees/' + row.id + '/', text: row.full_name }), DRP.el('span', { class: 'drp-cell-sub font-monospace', text: row.code })]);
            } },
            { key: 'designation', label: 'Role', render: function (row) { return row.designation || '—'; } },
            { key: 'department', label: 'Department', render: function (row) { return row.department_name || '—'; } },
            { key: 'type', label: 'Type', render: function (row) { return row.type_label; } },
            { key: 'hire_date', label: 'Joined', sort: 'hire_date', class: 'text-nowrap', render: function (row) { return DRP.fmt.dateOnly(row.hire_date); } },
            { key: 'active', label: 'Status', render: function (row) { return row.active ? DRP.badge('Active', 'success') : DRP.badge('Inactive'); } },
        ],
        actions: function (row) {
            return [
                { label: 'Open employee', icon: 'users', onClick: function () { window.location.href = '/hr/employees/' + row.id + '/'; } },
                { label: 'Edit employee', icon: 'edit', hidden: !canManage, onClick: openEmployeeForm },
            ];
        },
        empty: { title: 'No employees yet', text: 'Add the people who work for the organization.', actionLabel: canManage ? 'Add employee' : null, onAction: function () { openEmployeeForm(null); } },
    });
}

const MARITAL = [{ value: 'single', label: 'Single' }, { value: 'married', label: 'Married' }, { value: 'divorced', label: 'Divorced' }, { value: 'widowed', label: 'Widowed' }];
const DOC_KINDS = [{ value: 'identity', label: 'Identity document' }, { value: 'photo', label: 'Photo' }, { value: 'cv', label: 'CV or resume' },
                   { value: 'bank_proof', label: 'Bank proof' }, { value: 'other', label: 'Other' }];

// The add / edit form. Every personal detail is optional; only the name and joining date are needed.
async function openEmployeeForm(row) {
    const editing = row !== null;
    const [departments, branches, users, people] = await Promise.all([
        DRP.can('core.department.view') ? DRP.optionsFrom(DRP.ctx.urls.departments, { active: 'true' }) : [],
        DRP.can('core.branch.view') ? DRP.optionsFrom(DRP.ctx.urls.branches, { active: 'true' }) : [],
        DRP.can('core.user.view') ? DRP.optionsFrom(DRP.ctx.urls.users, { active: 'true' }, function (u) { return u.name + ' · ' + u.email; }) : [],
        DRP.optionsFrom(EMP_API(), { active: 'true' }, function (e) { return e.full_name + ' · ' + e.code; }).catch(function () { return []; }),
    ]);
    const canSalary = DRP.can('hr.salary.view');
    DRP.openForm({
        title: editing ? 'Edit ' + row.full_name : 'Add employee', submitText: editing ? 'Save changes' : 'Create employee', size: 'xl',
        values: row ? Object.assign({}, row, { basic_salary: row.basic_salary !== undefined ? Number(row.basic_salary) : null }) : { employment_type: 'full_time', hire_date: new Date().toLocaleDateString('en-CA') },
        fields: [
            { type: 'heading', label: 'Basic details' },
            { name: 'first_name', label: 'First name', type: 'text', required: true, maxlength: 100, col: 4 },
            { name: 'last_name', label: 'Last name', type: 'text', maxlength: 100, col: 4 },
            { name: 'code', label: 'Employee ID', type: 'text', maxlength: 30, col: 4, help: 'Left empty, the next number is used.' },
            { name: 'email', label: 'Work email', type: 'email', maxlength: 254, col: 4 },
            { name: 'phone', label: 'Work phone', type: 'tel', maxlength: 30, col: 4 },
            { name: 'personal_phone', label: 'Personal mobile', type: 'tel', maxlength: 30, col: 4 },
            { name: 'designation', label: 'Position', type: 'text', maxlength: 100, col: 4 },
            { name: 'department', label: 'Department', type: 'select', options: departments, col: 4, hidden: !departments.length },
            { name: 'branch', label: 'Branch', type: 'select', options: branches, col: 4, hidden: !branches.length },
            { name: 'reporting_to', label: 'Reports to', type: 'select', options: people.filter(function (p) { return !row || p.value !== row.id; }), col: 4 },
            { name: 'employment_type', label: 'Employment', type: 'select', options: EMPLOYMENT_TYPES, required: true, col: 4 },
            { name: 'hire_date', label: 'Joining date', type: 'date', required: true, col: 4 },
            { name: 'user', label: 'Sign-in account', type: 'select', options: users, col: 6, hidden: !users.length, help: 'Lets them request leave for themselves.' },
            { name: 'address', label: 'Current address', type: 'text', maxlength: 255, col: 6 },
            { name: 'permanent_address', label: 'Permanent address', type: 'text', maxlength: 255, col: 6 },
            { type: 'heading', label: 'Personal and family' },
            { name: 'date_of_birth', label: 'Date of birth', type: 'date', col: 3 },
            { name: 'marital_status', label: 'Marital status', type: 'select', options: MARITAL, col: 3 },
            { name: 'anniversary_date', label: 'Anniversary', type: 'date', col: 3 },
            { name: 'blood_group', label: 'Blood group', type: 'text', maxlength: 5, col: 3 },
            { name: 'father_name', label: "Father's name", type: 'text', maxlength: 150, col: 4 },
            { name: 'mother_name', label: "Mother's name", type: 'text', maxlength: 150, col: 4 },
            { name: 'spouse_name', label: "Spouse's name", type: 'text', maxlength: 150, col: 4 },
            { type: 'heading', label: 'Bank details' },
            { name: 'bank_name', label: 'Bank name', type: 'text', maxlength: 100, col: 3 },
            { name: 'bank_account', label: 'Account number', type: 'text', maxlength: 50, col: 3 },
            { name: 'bank_branch', label: 'Branch name', type: 'text', maxlength: 100, col: 3 },
            { name: 'bank_code', label: 'Bank or branch code', type: 'text', maxlength: 30, col: 3, help: 'Routing, sort or SWIFT code.' },
            { type: 'heading', label: 'Salary', hidden: !canSalary },
            { name: 'basic_salary', label: 'Basic salary (per month)', type: 'number', step: '0.01', min: '0', col: 4, hidden: !canSalary, help: 'Allowances and deductions are set on the employee page.' },
            { name: 'notes', label: 'Notes', type: 'textarea', col: 12, maxlength: 2000 },
        ],
        onSubmit: function (body) {
            ['user', 'department', 'branch', 'reporting_to'].forEach(function (key) { if (body[key] === undefined) body[key] = null; });
            ['date_of_birth', 'anniversary_date'].forEach(function (key) { if (!body[key]) body[key] = null; });
            body.marital_status = body.marital_status || '';
            if (body.basic_salary === null || body.basic_salary === undefined) delete body.basic_salary;
            delete body.end_date;
            return editing ? DRP.request('PUT', EMP_API() + row.id + '/', body) : DRP.request('POST', EMP_API(), body);
        },
        onSuccess: function () { DRP.toast(editing ? 'Employee updated.' : 'Employee added.'); if (afterEmployeeChange) afterEmployeeChange(); },
    });
}

// ---- Detail --------------------------------------------------------------------
function EmployeeDetailInit(id) {
    afterEmployeeChange = function () { loadEmployee(id); };
    document.getElementById('btn-retry').addEventListener('click', function () { loadEmployee(id); });
    loadEmployee(id);
}

function empView(name) {
    ['loading', 'error', 'content'].forEach(function (state) { document.getElementById('state-' + state).classList.toggle('d-none', state !== name); });
}

async function loadEmployee(id) {
    empView('loading');
    const [[ok, result], [sOk, summary]] = await Promise.all([DRP.request('GET', EMP_API() + id + '/'), DRP.request('GET', EMP_API() + id + '/summary/')]);
    if (!ok) { document.getElementById('error-text').textContent = DRP.errorText(result); empView('error'); return; }
    currentEmployee = result.data;
    renderEmployee(currentEmployee, sOk ? summary.data : null);
    empView('content');
}

function fact(label, value) { return DRP.el('div', {}, [DRP.el('dt', { text: label }), DRP.el('dd', { text: value || '—' })]); }

function sectionCard(title, body, action) {
    return DRP.el('section', { class: 'card drp-section-card', 'aria-label': title }, [
        DRP.el('div', { class: 'card-header' }, [DRP.el('h2', { class: 'drp-panel-title mb-0', text: title }), action || null]),
        body,
    ]);
}

function factsBody(items) { return DRP.el('div', { class: 'card-body' }, DRP.el('dl', { class: 'drp-facts mb-0' }, items.filter(Boolean))); }

function smallButton(label, icon, onClick, kind) {
    return DRP.el('button', { type: 'button', class: 'btn btn-sm ' + (kind || 'btn-outline-secondary'), onClick: onClick }, [icon ? DRP.icon(icon) : null, ' ' + label]);
}

function emptyBody(text) { return DRP.el('div', { class: 'card-body' }, DRP.el('p', { class: 'text-muted small mb-0', text: text })); }

function renderEmployee(employee, summary) {
    const canManage = DRP.can('hr.employee.manage');
    const detailed = employee.address !== undefined;                 // personal details are only sent to people who may see them
    document.getElementById('emp-code').textContent = employee.code;
    document.getElementById('emp-name').textContent = employee.full_name;
    document.getElementById('emp-role').textContent = [employee.designation, employee.department_name].filter(Boolean).join(' · ');
    document.getElementById('emp-status').replaceChildren(employee.active ? DRP.badge('Active', 'success') : DRP.badge('Left' + (employee.end_date ? ' ' + DRP.fmt.dateOnly(employee.end_date) : '')));
    document.title = employee.full_name + ' | ' + document.title.split('|').pop().trim();

    const photo = summary && summary.documents ? summary.documents.find(function (d) { return d.kind === 'photo' && d.has_file; }) : null;
    document.getElementById('emp-photo').replaceChildren(photo ? DRP.el('img', { src: photo.download_url, alt: '' }) : document.createTextNode((employee.first_name[0] || '') + ((employee.last_name || '')[0] || '')));

    const actions = [];
    if (canManage) {
        actions.push(DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary', onClick: function () { openEmployeeForm(employee); } }, [DRP.icon('edit'), ' Edit']));
        actions.push(employee.active
            ? DRP.el('button', { type: 'button', class: 'btn btn-outline-danger', onClick: function () { openExitForm(employee); } }, [DRP.icon('log-out'), ' Mark exit'])
            : DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary', onClick: function () { reinstateEmployee(employee); } }, [DRP.icon('rotate-ccw'), ' Reinstate']));
    }
    if (employee.active && DRP.can('hr.leave.manage')) actions.push(DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: function () { openLeaveForm(employee); } }, [DRP.icon('plus'), ' Request leave']));
    document.getElementById('emp-actions').replaceChildren(...actions);

    const banner = document.getElementById('emp-missing');
    const missing = summary && summary.missing_fields ? summary.missing_fields : [];
    banner.classList.toggle('d-none', !missing.length || !canManage);
    banner.textContent = missing.length ? 'Not filled in yet (all optional): ' + missing.join(', ') : '';

    const sections = [];
    sections.push(sectionCard('Basic details', factsBody([
        fact('Name', employee.full_name), fact('Employee ID', employee.code), fact('Work email', employee.email), fact('Work phone', employee.phone),
        fact('Position', employee.designation), fact('Department', employee.department_name), fact('Branch', employee.branch_name),
        fact('Employment', employee.type_label), fact('Joining date', DRP.fmt.dateOnly(employee.hire_date)),
        employee.end_date ? fact('Last day', DRP.fmt.dateOnly(employee.end_date)) : null,
        employee.exit_reason ? fact('Reason for leaving', employee.exit_reason) : null,
        employee.reporting_to ? fact('Reports to', employee.reporting_to_name) : fact('Reports to', ''),
        detailed ? fact('Personal mobile', employee.personal_phone) : null, detailed ? fact('Current address', employee.address) : null,
        detailed ? fact('Permanent address', employee.permanent_address) : null, employee.user_email ? fact('Signs in as', employee.user_email) : null,
    ])));

    if (detailed) {
        sections.push(sectionCard('Personal and family', factsBody([
            fact('Marital status', employee.marital_status ? employee.marital_status.charAt(0).toUpperCase() + employee.marital_status.slice(1) : ''),
            fact('Date of birth', employee.date_of_birth ? DRP.fmt.dateOnly(employee.date_of_birth) : ''),
            fact('Anniversary', employee.anniversary_date ? DRP.fmt.dateOnly(employee.anniversary_date) : ''), fact('Blood group', employee.blood_group),
            fact("Mother's name", employee.mother_name), fact("Father's name", employee.father_name), fact("Spouse's name", employee.spouse_name),
        ])));
        sections.push(documentsSection(employee, summary, canManage));
        sections.push(sectionCard('Bank details', factsBody([
            fact('Bank name', employee.bank_name), fact('Account number', employee.bank_account), fact('Branch name', employee.bank_branch),
            fact('Bank or branch code', employee.bank_code), fact('Bank proof', (summary && summary.documents || []).some(function (d) { return d.kind === 'bank_proof'; }) ? 'Uploaded' : 'Not uploaded'),
        ])));
    }
    if (summary && summary.salary) sections.push(salarySection(employee, summary.salary, canManage));
    if (summary && summary.emergency_contacts) sections.push(contactsSection(employee, summary.emergency_contacts, canManage));
    if (summary && DRP.can('hr.asset.view')) sections.push(assetsSection(employee, summary.assets));
    sections.push(leaveSection(summary));
    document.getElementById('emp-sections').replaceChildren(...sections);
}

// ---- Documents ------------------------------------------------------------------
function documentsSection(employee, summary, canManage) {
    const documents = summary && summary.documents ? summary.documents : [];
    const rows = documents.filter(function (d) { return d.kind !== 'photo'; });
    const body = rows.length ? DRP.el('div', { class: 'drp-table-wrap' }, DRP.el('table', { class: 'table align-middle mb-0' }, [
        DRP.el('thead', {}, DRP.el('tr', {}, ['Document', 'Number', 'Expires', 'File', ''].map(function (h) { return DRP.el('th', { scope: 'col', text: h }); }))),
        DRP.el('tbody', {}, rows.map(function (d) {
            const expired = d.expiry_date && new Date(d.expiry_date) < new Date();
            return DRP.el('tr', {}, [
                DRP.el('td', { text: d.kind === 'identity' ? d.identity_type_name : (d.title || d.kind_label) }), DRP.el('td', { class: 'font-monospace', text: d.number || '—' }),
                DRP.el('td', {}, d.expiry_date ? DRP.el('span', {}, [DRP.fmt.dateOnly(d.expiry_date), ' ', expired ? DRP.badge('Expired', 'danger') : null]) : '—'),
                DRP.el('td', {}, d.has_file ? DRP.el('a', { href: d.download_url, target: '_blank', rel: 'noopener', text: d.original_name || 'Open' }) : 'Not uploaded'),
                DRP.el('td', { class: 'text-end' }, canManage ? DRP.el('button', { type: 'button', class: 'btn btn-icon is-danger', title: 'Remove', 'aria-label': 'Remove ' + (d.title || d.kind_label), onClick: function () { removeDocument(d); } }, DRP.icon('x')) : null),
            ]);
        })),
    ])) : emptyBody('No documents added.');
    return sectionCard('Documents and identity', body, canManage ? smallButton('Add document', 'plus', function () { openDocumentForm(employee); }) : null);
}

async function openDocumentForm(employee, presetKind) {
    const types = await DRP.optionsFrom(DRP.ctx.urls.hr_identity_types, { active: 'true' });
    const form = DRP.openForm({
        title: 'Add a document for ' + employee.full_name, submitText: 'Upload', size: 'md',
        values: { kind: presetKind || (types.length ? 'identity' : 'cv') },
        fields: [
            { name: 'kind', label: 'What is it', type: 'select', options: DOC_KINDS, required: true, col: 12 },
            { name: 'identity_type', label: 'Identity document type', type: 'select', options: types, col: 6, help: types.length ? '' : 'Add types under HR setup first.' },
            { name: 'number', label: 'Document number', type: 'text', maxlength: 80, col: 6 },
            { name: 'title', label: 'Title', type: 'text', maxlength: 150, col: 6, help: 'For CVs and other files.' },
            { name: 'expiry_date', label: 'Expiry date', type: 'date', col: 6 },
            { name: 'file', label: 'File', type: 'file', accept: '.pdf,.png,.jpg,.jpeg,.webp,.doc,.docx', col: 12, help: 'PDF, image or Word file, up to 5 MB. Photos must be images.' },
        ],
        onSubmit: function (values) {
            const data = new FormData();
            data.append('kind', values.kind || '');
            ['identity_type', 'number', 'title', 'expiry_date'].forEach(function (key) { if (values[key]) data.append(key, values[key]); });
            if (values.file) data.append('file', values.file);
            return DRP.upload('POST', EMP_API() + employee.id + '/documents/', data);
        },
        onSuccess: function () { DRP.toast('Document added.'); afterEmployeeChange(); },
    });
    return form;
}

async function removeDocument(document) {
    const confirmed = await DRP.confirm({ title: 'Remove this document?', message: 'The file is deleted.', confirmText: 'Remove', danger: true });
    if (!confirmed) return;
    const [ok, result] = await DRP.request('DELETE', DRP.ctx.urls.hr_documents + document.id + '/');
    if (ok) { DRP.toast('Document removed.'); afterEmployeeChange(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}

// ---- Salary structure -----------------------------------------------------------
function salarySection(employee, salary, canManage) {
    const rows = [['Basic pay', DRP.fmt.money(salary.basic), false]].concat(salary.items.map(function (i) {
        return [i.name + (i.custom ? ' (set for this person)' : ''), (i.kind === 'deduction' ? '-' : '') + DRP.fmt.money(i.amount), i.kind === 'deduction'];
    }));
    const body = DRP.el('div', { class: 'card-body' }, [
        DRP.el('div', { class: 'row g-3' }, [
            DRP.el('div', { class: 'col-lg-7' }, DRP.el('table', { class: 'table align-middle mb-0' }, DRP.el('tbody', {}, rows.map(function (r) {
                return DRP.el('tr', {}, [DRP.el('td', { text: r[0] }), DRP.el('td', { class: 'drp-num ' + (r[2] ? 'text-danger' : ''), text: r[1] })]);
            })))),
            DRP.el('dl', { class: 'drp-facts col-lg-5 mb-0' }, [
                fact('Gross pay', DRP.fmt.money(salary.gross)), fact('Total deductions', DRP.fmt.money(salary.deductions)),
                fact('Take-home before absences', DRP.fmt.money(salary.net)), fact('Pay for one day', DRP.fmt.money(salary.per_day)),
            ]),
        ]),
    ]);
    return sectionCard('Salary structure (per month)', body, canManage ? smallButton('Edit pay components', 'edit', function () { openSalaryForm(employee); }) : null);
}

async function openSalaryForm(employee) {
    const [ok, result] = await DRP.request('GET', EMP_API() + employee.id + '/salary/');
    if (!ok) { DRP.toast(DRP.errorText(result), 'danger'); return; }
    const components = result.data.components;
    if (!components.length) { DRP.toast('No pay components are set up yet. Add them under HR setup.', 'danger'); return; }
    const fields = [];
    const values = {};
    components.forEach(function (c) {
        const unit = c.calculation === 'fixed' ? 'amount a month' : (c.calculation === 'percent_basic' ? '% of basic' : '% of gross');
        fields.push({ name: 'on_' + c.id, label: c.name + ' (' + c.kind + ')', type: 'checkbox', col: 6 });
        fields.push({ name: 'val_' + c.id, label: 'Value, ' + unit, type: 'number', step: '0.0001', min: '0', col: 6, help: 'Standard: ' + Number(c.value) + '. Leave empty to use it.' });
        values['on_' + c.id] = c.enabled;
        values['val_' + c.id] = c.custom_value !== null ? Number(c.custom_value) : null;
    });
    DRP.openForm({
        title: 'Pay components for ' + employee.full_name, submitText: 'Save', size: 'lg', fields: fields, values: values,
        onSubmit: function (body) {
            const choices = components.filter(function (c) { return body['on_' + c.id] !== c.applies_to_all || body['val_' + c.id] !== null; }).map(function (c) {
                return { component_id: c.id, enabled: Boolean(body['on_' + c.id]), value: body['val_' + c.id] };
            });
            return DRP.request('PUT', EMP_API() + employee.id + '/salary/', { components: choices });
        },
        onSuccess: function () { DRP.toast('Pay components saved.'); afterEmployeeChange(); },
    });
}

// ---- Emergency contacts ------------------------------------------------------------
function contactsSection(employee, contacts, canManage) {
    const body = contacts.length ? DRP.el('div', { class: 'drp-table-wrap' }, DRP.el('table', { class: 'table align-middle mb-0' }, [
        DRP.el('thead', {}, DRP.el('tr', {}, ['Name', 'Relationship', 'Phone', 'Email', ''].map(function (h) { return DRP.el('th', { scope: 'col', text: h }); }))),
        DRP.el('tbody', {}, contacts.map(function (c) {
            return DRP.el('tr', {}, [
                DRP.el('td', {}, DRP.el('span', { class: 'drp-cell-title' }, [c.name, ' ', c.is_primary ? DRP.badge('Primary', 'primary') : null])), DRP.el('td', { text: c.relationship || '—' }),
                DRP.el('td', { text: c.phone }), DRP.el('td', { text: c.email || '—' }),
                DRP.el('td', { class: 'text-end text-nowrap' }, canManage ? [
                    DRP.el('button', { type: 'button', class: 'btn btn-icon', title: 'Edit', 'aria-label': 'Edit ' + c.name, onClick: function () { openContactForm(employee, c); } }, DRP.icon('edit')),
                    DRP.el('button', { type: 'button', class: 'btn btn-icon is-danger', title: 'Remove', 'aria-label': 'Remove ' + c.name, onClick: function () { removeContact(employee, c); } }, DRP.icon('x')),
                ] : null),
            ]);
        })),
    ])) : emptyBody('None added.');
    return sectionCard('Emergency contacts', body, canManage ? smallButton('Add contact', 'plus', function () { openContactForm(employee, null); }) : null);
}

function openContactForm(employee, contact) {
    DRP.openForm({
        title: contact ? 'Edit ' + contact.name : 'Add an emergency contact', submitText: contact ? 'Save changes' : 'Add contact', size: 'md',
        values: contact || {},
        fields: [
            { name: 'name', label: 'Name', type: 'text', required: true, maxlength: 150, col: 6 },
            { name: 'relationship', label: 'Relationship', type: 'text', maxlength: 60, col: 6, placeholder: 'For example spouse or parent' },
            { name: 'phone', label: 'Phone', type: 'tel', required: true, maxlength: 30, col: 6 },
            { name: 'email', label: 'Email', type: 'email', maxlength: 254, col: 6 },
            { name: 'is_primary', label: 'Call this person first', type: 'checkbox', col: 12 },
        ],
        onSubmit: function (body) {
            return contact ? DRP.request('PUT', EMP_API() + employee.id + '/emergency-contacts/' + contact.id + '/', body)
                           : DRP.request('POST', EMP_API() + employee.id + '/emergency-contacts/', body);
        },
        onSuccess: function () { DRP.toast('Contact saved.'); afterEmployeeChange(); },
    });
}

async function removeContact(employee, contact) {
    const confirmed = await DRP.confirm({ title: 'Remove ' + contact.name + '?', message: 'They are taken off the emergency contacts.', confirmText: 'Remove', danger: true });
    if (!confirmed) return;
    const [ok, result] = await DRP.request('DELETE', EMP_API() + employee.id + '/emergency-contacts/' + contact.id + '/');
    if (ok) { DRP.toast('Contact removed.'); afterEmployeeChange(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}

// ---- Assets ----------------------------------------------------------------------------
function assetsSection(employee, assets) {
    const body = assets.length ? DRP.el('div', { class: 'drp-table-wrap' }, DRP.el('table', { class: 'table align-middle mb-0' }, [
        DRP.el('thead', {}, DRP.el('tr', {}, ['Asset', 'Category', 'Serial number'].map(function (h) { return DRP.el('th', { scope: 'col', text: h }); }))),
        DRP.el('tbody', {}, assets.map(function (a) {
            return DRP.el('tr', {}, [DRP.el('td', {}, DRP.el('div', {}, [DRP.el('a', { class: 'drp-cell-title', href: '/hr/assets/' + a.id + '/', text: a.name }), DRP.el('span', { class: 'drp-cell-sub font-monospace', text: a.number })])),
                DRP.el('td', { text: a.category_name || '—' }), DRP.el('td', { class: 'font-monospace', text: a.serial_number || '—' })]);
        })),
    ])) : emptyBody('No assets assigned.');
    return sectionCard('Assets', body, DRP.el('a', { class: 'btn btn-sm btn-outline-secondary', href: '/hr/assets/log/?employee=' + employee.id }, [DRP.icon('history'), ' Full asset history']));
}

// ---- Leave and attendance -----------------------------------------------------------------
function leaveSection(summary) {
    if (!summary) return emptyBody('Leave and attendance are not available.');
    const balances = DRP.el('div', { class: 'drp-table-wrap' }, DRP.el('table', { class: 'table align-middle mb-0' }, [
        DRP.el('thead', {}, DRP.el('tr', {}, ['Type', 'Allowance', 'Used', 'Left'].map(function (h, i) { return DRP.el('th', { scope: 'col', class: i ? 'drp-num' : '', text: h }); }))),
        DRP.el('tbody', {}, summary.leave_balances.length ? summary.leave_balances.map(function (b) {
            return DRP.el('tr', {}, [DRP.el('td', { text: b.name + (b.paid ? '' : ' (unpaid)') }), DRP.el('td', { class: 'drp-num', text: b.allowance === null ? 'No limit' : DRP.fmt.quantity(b.allowance) }),
                DRP.el('td', { class: 'drp-num', text: DRP.fmt.quantity(b.used) }), DRP.el('td', { class: 'drp-num', text: b.remaining === null ? '—' : DRP.fmt.quantity(b.remaining) })]);
        }) : [DRP.el('tr', {}, DRP.el('td', { colspan: '4', class: 'text-muted text-center py-3', text: 'No leave types are set up.' }))]),
    ]));
    const a = summary.attendance;
    const attendance = DRP.el('div', { class: 'card-body' }, DRP.el('dl', { class: 'drp-facts mb-0' }, [
        fact('Working days', String(a.working_days)), fact('Present', String(a.present)), fact('Half days', String(a.half_day)),
        fact('Late', String(a.late || 0)), fact('Absent', String(a.absent)), fact('On leave', String(a.leave)),
    ]));
    const recent = summary.recent_leave.length ? DRP.el('div', { class: 'drp-table-wrap' }, DRP.el('table', { class: 'table align-middle mb-0' }, [
        DRP.el('thead', {}, DRP.el('tr', {}, ['Request', 'Type', 'Dates', 'Days', 'Status'].map(function (h, i) { return DRP.el('th', { scope: 'col', class: i === 3 ? 'drp-num' : '', text: h }); }))),
        DRP.el('tbody', {}, summary.recent_leave.map(function (r) {
            return DRP.el('tr', {}, [DRP.el('td', { class: 'font-monospace', text: r.number }), DRP.el('td', { text: r.leave_type_name }),
                DRP.el('td', { class: 'text-nowrap', text: DRP.fmt.dateOnly(r.start_date) + (r.end_date !== r.start_date ? ' to ' + DRP.fmt.dateOnly(r.end_date) : '') }),
                DRP.el('td', { class: 'drp-num', text: DRP.fmt.quantity(r.days) }), DRP.el('td', {}, leaveBadge(r))]);
        })),
    ])) : emptyBody('No leave requested yet.');
    return DRP.el('div', { class: 'd-flex flex-column gap-4' }, [
        DRP.el('div', { class: 'row g-4' }, [
            DRP.el('div', { class: 'col-lg-6' }, sectionCard('Leave balances ' + summary.year, balances)),
            DRP.el('div', { class: 'col-lg-6' }, sectionCard('Attendance this month', attendance)),
        ]),
        sectionCard('Recent leave', recent),
    ]);
}

// ---- Exit ---------------------------------------------------------------------------------
function openExitForm(employee) {
    DRP.openForm({
        title: 'Mark exit for ' + employee.full_name, submitText: 'Mark as left', size: 'md',
        values: { exit_date: new Date().toLocaleDateString('en-CA') },
        fields: [
            { name: 'exit_date', label: 'Last working day', type: 'date', required: true, col: 6 },
            { name: 'reason', label: 'Reason', type: 'text', maxlength: 255, col: 12, placeholder: 'Resigned, contract ended...' },
            { type: 'heading', label: 'After this date they leave attendance and payroll, and open leave is cancelled. Assets they hold must be returned first.' },
        ],
        onSubmit: function (body) { return DRP.request('POST', EMP_API() + employee.id + '/exit/', { exit_date: body.exit_date, reason: body.reason }); },
        onSuccess: function () { DRP.toast('Exit recorded.'); afterEmployeeChange(); },
    });
}

async function reinstateEmployee(employee) {
    const confirmed = await DRP.confirm({ title: 'Reinstate ' + employee.full_name + '?', message: 'They return to attendance and payroll. The exit date is cleared.', confirmText: 'Reinstate' });
    if (!confirmed) return;
    const [ok, result] = await DRP.request('POST', EMP_API() + employee.id + '/reinstate/', {});
    if (ok) { DRP.toast('Employee reinstated.'); afterEmployeeChange(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}
