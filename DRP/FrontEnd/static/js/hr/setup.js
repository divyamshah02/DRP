function simpleSetup(config) {
    const canManage = DRP.can('hr.setup.manage');
    let table = null;
    const open = function (row) {
        const editing = row !== null;
        DRP.openForm({
            title: (editing ? 'Edit ' : 'Add ') + config.noun, submitText: editing ? 'Save changes' : 'Create ' + config.noun, size: 'md',
            values: row ? config.valuesOf(row) : (config.defaults || {}), fields: config.fields,
            onSubmit: function (body) { return editing ? DRP.request('PUT', config.url() + row.id + '/', body) : DRP.request('POST', config.url(), body); },
            onSuccess: function () { DRP.toast(config.noun.charAt(0).toUpperCase() + config.noun.slice(1) + (editing ? ' updated.' : ' created.')); table.reload(); },
        });
    };
    const deactivate = async function (row) {
        const confirmed = await DRP.confirm({ title: 'Deactivate ' + config.nameOf(row) + '?', message: config.deactivateNote, confirmText: 'Deactivate', danger: true });
        if (!confirmed) return;
        const [ok, result] = await DRP.request('DELETE', config.url() + row.id + '/');
        if (ok) { DRP.toast('Deactivated.'); table.reload(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
    };
    const reactivate = async function (row) {
        const [ok, result] = await DRP.request('PUT', config.url() + row.id + '/', { active: true });
        if (ok) { DRP.toast('Reactivated.'); table.reload(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
    };
    table = new DRP.DataTable({
        el: config.el, url: config.url(), searchPlaceholder: config.search, defaultOrdering: config.ordering,
        toolbarActions: canManage ? [DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: function () { open(null); } }, [DRP.icon('plus'), ' Add ' + config.noun])] : [],
        filters: [{ key: 'active', label: 'All statuses', options: [{ value: 'true', label: 'Active' }, { value: 'false', label: 'Inactive' }] }],
        columns: config.columns,
        actions: function (row) {
            return [
                { label: 'Edit ' + config.noun, icon: 'edit', hidden: !canManage, onClick: open },
                { label: 'Deactivate', icon: 'ban', danger: true, hidden: !canManage || !row.active, onClick: deactivate },
                { label: 'Reactivate', icon: 'rotate-ccw', hidden: !canManage || row.active, onClick: reactivate },
            ];
        },
        empty: { title: config.emptyTitle, text: config.emptyText, actionLabel: canManage ? 'Add ' + config.noun : null, onAction: function () { open(null); } },
    });
}

function LeaveTypesInit() {
    simpleSetup({
        el: '#leave-types-table', url: function () { return DRP.ctx.urls.hr_leave_types; }, noun: 'leave type', search: 'Search leave types', ordering: 'name',
        nameOf: function (row) { return row.name; }, deactivateNote: 'It can no longer be requested. Existing leave keeps it.',
        valuesOf: function (row) { return { name: row.name, annual_days: Number(row.annual_days), paid: row.paid }; }, defaults: { annual_days: 0, paid: true },
        fields: [
            { name: 'name', label: 'Name', type: 'text', required: true, maxlength: 100, col: 12, placeholder: 'For example Annual leave' },
            { name: 'annual_days', label: 'Days a year', type: 'number', step: '0.5', min: '0', col: 6, help: '0 means no limit.' },
            { name: 'paid', label: 'Paid leave', type: 'checkbox', col: 6, help: 'Unpaid leave is deducted from salary.' },
        ],
        columns: [
            { key: 'name', label: 'Leave type', sort: 'name', render: function (row) { return DRP.el('span', { class: 'drp-cell-title', text: row.name }); } },
            { key: 'annual_days', label: 'Days a year', sort: 'annual_days', class: 'drp-num', render: function (row) { return Number(row.annual_days) ? DRP.fmt.quantity(row.annual_days) : 'No limit'; } },
            { key: 'paid', label: 'Pay', render: function (row) { return row.paid ? DRP.badge('Paid', 'success') : DRP.badge('Unpaid', 'warning'); } },
            { key: 'active', label: 'Status', render: DRP.activeBadge },
        ],
        emptyTitle: 'No leave types yet', emptyText: 'Add the kinds of leave people can take, such as annual or sick leave.',
    });
}

function HolidaysInit() {
    simpleSetup({
        el: '#holidays-table', url: function () { return DRP.ctx.urls.hr_holidays; }, noun: 'holiday', search: 'Search holidays', ordering: 'holiday_date',
        nameOf: function (row) { return row.name; }, deactivateNote: 'The day counts as a normal working day again.',
        valuesOf: function (row) { return { name: row.name, holiday_date: row.holiday_date }; },
        fields: [
            { name: 'name', label: 'Name', type: 'text', required: true, maxlength: 150, col: 12 },
            { name: 'holiday_date', label: 'Date', type: 'date', required: true, col: 12 },
        ],
        columns: [
            { key: 'holiday_date', label: 'Date', sort: 'holiday_date', class: 'text-nowrap', render: function (row) { return DRP.fmt.dateOnly(row.holiday_date); } },
            { key: 'name', label: 'Holiday', sort: 'name', render: function (row) { return DRP.el('span', { class: 'drp-cell-title', text: row.name }); } },
            { key: 'active', label: 'Status', render: DRP.activeBadge },
        ],
        emptyTitle: 'No holidays yet', emptyText: 'Add public holidays so they are not counted as working days.',
    });
}

function PayComponentsInit() {
    const kinds = [{ value: 'earning', label: 'Earning (added to pay)' }, { value: 'deduction', label: 'Deduction (taken from pay)' }];
    const calcs = [{ value: 'fixed', label: 'Fixed amount a month' }, { value: 'percent_basic', label: 'Percent of basic salary' }, { value: 'percent_gross', label: 'Percent of gross pay (deductions only)' }];
    simpleSetup({
        el: '#components-table', url: function () { return DRP.ctx.urls.hr_components; }, noun: 'pay component', search: 'Search pay components', ordering: 'kind',
        nameOf: function (row) { return row.name; }, deactivateNote: 'It is left out of future payroll runs. Past payslips keep it.',
        valuesOf: function (row) { return { name: row.name, kind: row.kind, calculation: row.calculation, value: Number(row.value), applies_to_all: row.applies_to_all }; },
        defaults: { kind: 'earning', calculation: 'fixed', value: 0, applies_to_all: false },
        fields: [
            { name: 'name', label: 'Name', type: 'text', required: true, maxlength: 100, col: 12, placeholder: 'Housing allowance, income tax, pension, loan repayment...' },
            { name: 'kind', label: 'Type', type: 'select', options: kinds, required: true, col: 6 },
            { name: 'calculation', label: 'Worked out as', type: 'select', options: calcs, required: true, col: 6 },
            { name: 'value', label: 'Amount or percent', type: 'number', step: '0.0001', min: '0', required: true, col: 6, help: 'The amount in your currency, or the percentage.' },
            { name: 'applies_to_all', label: 'Applies to every employee', type: 'checkbox', col: 6, help: 'Otherwise choose who gets it on each employee page.' },
        ],
        columns: [
            { key: 'name', label: 'Component', sort: 'name', render: function (row) { return DRP.el('span', { class: 'drp-cell-title', text: row.name }); } },
            { key: 'kind', label: 'Type', sort: 'kind', render: function (row) { return row.kind === 'earning' ? DRP.badge('Earning', 'success') : DRP.badge('Deduction', 'warning'); } },
            { key: 'value', label: 'Value', class: 'drp-num', render: function (row) { return row.calculation === 'fixed' ? DRP.fmt.money(row.value) : Number(row.value) + '%'; } },
            { key: 'calculation', label: 'Worked out as', render: function (row) { return row.calculation_label; } },
            { key: 'applies_to_all', label: 'Given to', render: function (row) { return row.applies_to_all ? 'Everyone' : 'Chosen people'; } },
            { key: 'active', label: 'Status', render: DRP.activeBadge },
        ],
        emptyTitle: 'No pay components yet', emptyText: 'Add the allowances and deductions your company uses, such as a housing allowance or income tax.',
    });
}

function IdentityTypesInit() {
    simpleSetup({
        el: '#identity-types-table', url: function () { return DRP.ctx.urls.hr_identity_types; }, noun: 'document type', search: 'Search document types', ordering: 'name',
        nameOf: function (row) { return row.name; }, deactivateNote: 'It can no longer be added to employees. Existing records keep it.',
        valuesOf: function (row) { return { name: row.name, requires_expiry: row.requires_expiry }; }, defaults: { requires_expiry: false },
        fields: [
            { name: 'name', label: 'Name', type: 'text', required: true, maxlength: 100, col: 12, placeholder: 'National ID, passport, work permit, tax number...' },
            { name: 'requires_expiry', label: 'Needs an expiry date', type: 'checkbox', col: 12 },
        ],
        columns: [
            { key: 'name', label: 'Document type', sort: 'name', render: function (row) { return DRP.el('span', { class: 'drp-cell-title', text: row.name }); } },
            { key: 'requires_expiry', label: 'Expiry date', render: function (row) { return row.requires_expiry ? 'Required' : 'Optional'; } },
            { key: 'active', label: 'Status', render: DRP.activeBadge },
        ],
        emptyTitle: 'No document types yet', emptyText: 'Choose which identity documents your company records, for example a national ID or a passport. All of them are optional on each employee.',
    });
}

function AssetCategoriesInit() {
    simpleSetup({
        el: '#asset-categories-table', url: function () { return DRP.ctx.urls.hr_asset_categories; }, noun: 'category', search: 'Search categories', ordering: 'name',
        nameOf: function (row) { return row.name; }, deactivateNote: 'It can no longer be chosen for new assets. Existing assets keep it.',
        valuesOf: function (row) { return { name: row.name }; },
        fields: [{ name: 'name', label: 'Name', type: 'text', required: true, maxlength: 100, col: 12, placeholder: 'Laptop, mobile phone, vehicle, access card...' }],
        columns: [
            { key: 'name', label: 'Category', sort: 'name', render: function (row) { return DRP.el('span', { class: 'drp-cell-title', text: row.name }); } },
            { key: 'asset_count', label: 'Assets', class: 'drp-num' },
            { key: 'active', label: 'Status', render: DRP.activeBadge },
        ],
        emptyTitle: 'No asset categories yet', emptyText: 'Group assets into categories such as laptops, phones and vehicles.',
    });
}
