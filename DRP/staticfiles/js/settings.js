// Company settings: one page, a tab per area. Each tab saves on its own.
const CURRENCIES = ['USD', 'EUR', 'GBP', 'INR', 'AED', 'SAR', 'SGD', 'AUD', 'CAD', 'NZD', 'JPY', 'CNY', 'HKD', 'CHF', 'SEK', 'NOK', 'DKK', 'ZAR', 'NGN', 'KES', 'GHS', 'EGP', 'BRL', 'MXN', 'ARS', 'CLP', 'COP', 'PEN', 'TRY', 'PLN', 'CZK', 'IDR', 'MYR', 'PHP', 'THB', 'VND', 'PKR', 'BDT', 'LKR', 'NPR'];
const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

let settingsData = null;
let hrData = null;

function SettingsInit() {
    load();
}

async function load() {
    const [ok, result] = await DRP.request('GET', DRP.ctx.urls.org_settings);
    if (!ok) { showError(DRP.errorText(result)); return; }
    settingsData = result.data;
    if (DRP.hasModule('hr') && DRP.can('hr.setup.view')) {
        const [hrOk, hrResult] = await DRP.request('GET', DRP.ctx.urls.hr_settings);
        hrData = hrOk ? hrResult.data : null;
    }
    render();
}

function showError(message) {
    const box = document.getElementById('settings-error');
    box.textContent = message;
    box.classList.toggle('d-none', !message);
}

function timeZones() {
    try { return Intl.supportedValuesOf('timeZone'); } catch (error) { return ['UTC', 'Europe/London', 'Europe/Paris', 'America/New_York', 'America/Los_Angeles', 'Asia/Dubai', 'Asia/Kolkata', 'Asia/Singapore', 'Australia/Sydney']; }
}

function options(list) { return list.map(function (v) { return { value: v, label: v }; }); }

// A tab: a Fields form and its own Save button. `save(values)` returns [ok, result].
function panel(title, intro, fields, values, save, extra) {
    const form = new DRP.Fields(fields, values);
    const button = DRP.el('button', { type: 'submit', class: 'btn btn-primary' }, 'Save changes');
    const node = DRP.el('form', { novalidate: true, class: 'card' }, [
        DRP.el('div', { class: 'card-body d-flex flex-column gap-3' }, [
            DRP.el('div', {}, [DRP.el('h2', { class: 'h5 mb-1', text: title }), DRP.el('p', { class: 'text-muted small mb-0', text: intro })]),
            form.node, extra || null,
        ]),
        DRP.el('div', { class: 'card-footer d-flex justify-content-end' }, button),
    ]);
    node.addEventListener('submit', async function (event) {
        event.preventDefault();
        showError('');
        const body = form.collect();
        if (!body) return;
        button.disabled = true;
        const [ok, result] = await save(body);
        button.disabled = false;
        if (ok) { DRP.toast('Settings saved.'); } else { showError(DRP.errorText(result)); window.scrollTo({ top: 0, behavior: 'smooth' }); }
    });
    return node;
}

function savedLocale() { return settingsData.settings; }

function linkCards(items) {
    return DRP.el('div', { class: 'row g-3' }, items.filter(function (i) { return i.show; }).map(function (i) {
        return DRP.el('div', { class: 'col-md-6 col-xl-4' }, DRP.el('a', { class: 'card h-100 text-decoration-none drp-link-card', href: i.href }, DRP.el('div', { class: 'card-body d-flex gap-3' }, [
            DRP.el('span', { class: 'drp-tile' }, DRP.icon(i.icon)),
            DRP.el('div', {}, [DRP.el('h3', { class: 'h6 mb-1', text: i.title }), DRP.el('p', { class: 'text-muted small mb-0', text: i.text })]),
        ])));
    }));
}

// The company logo: shown on printed documents when "Show the logo" is on.
function logoCard(s) {
    const input = DRP.el('input', { type: 'file', class: 'form-control w-auto', accept: 'image/png,image/jpeg,image/webp', 'aria-label': 'Logo image' });
    const preview = DRP.el('div', { class: 'mb-3' }, s.logo_url ? DRP.el('img', { src: s.logo_url, alt: 'Current logo', style: 'max-height:64px;max-width:240px' }) : DRP.el('span', { class: 'text-muted', text: 'No logo yet. Documents show the company name.' }));
    const save = async function (body) {
        const [ok, result] = await DRP.upload('POST', DRP.ctx.urls.org_settings, body);
        if (!ok) { DRP.toast(DRP.errorText(result), 'danger'); return; }
        DRP.toast('Logo saved.');
        settingsData = result.data;
        render();
    };
    return DRP.el('section', { class: 'card' }, DRP.el('div', { class: 'card-body' }, [
        DRP.el('h3', { class: 'h6', text: 'Logo' }),
        DRP.el('p', { class: 'text-muted small', text: 'A PNG, JPEG or WebP image up to 2 MB. A wide logo with a transparent background works best.' }),
        preview,
        DRP.el('div', { class: 'd-flex flex-wrap gap-2 align-items-center' }, [
            input,
            DRP.el('button', { type: 'button', class: 'btn btn-outline-primary', onClick: function () {
                if (!input.files[0]) { DRP.toast('Choose an image first.', 'warning'); return; }
                const data = new FormData(); data.append('logo', input.files[0]); save(data);
            } }, 'Upload logo'),
            s.logo_url ? DRP.el('button', { type: 'button', class: 'btn btn-outline-danger', onClick: function () { const data = new FormData(); data.append('remove_logo', 'true'); save(data); } }, 'Remove logo') : null,
        ]),
    ]));
}

function render() {
    const s = savedLocale();
    const info = settingsData.organization;
    const canUpdate = DRP.can('core.settings.update');
    const tabs = [];

    tabs.push({ key: 'company', label: 'Company', node: panel('Company details', 'Printed on invoices and other documents.', [
        { name: 'name', label: 'Company name', type: 'text', required: true, maxlength: 150, col: 6 },
        { name: 'legal_name', label: 'Legal name', type: 'text', maxlength: 200, col: 6 },
        { name: 'email', label: 'Email', type: 'email', maxlength: 254, col: 4 },
        { name: 'contact_number', label: 'Phone', type: 'tel', maxlength: 20, col: 4 },
        { name: 'website', label: 'Website', type: 'text', maxlength: 200, col: 4 },
        { name: 'address', label: 'Address', type: 'text', maxlength: 255, col: 6 },
        { name: 'city', label: 'City', type: 'text', maxlength: 100, col: 3 },
        { name: 'state', label: 'State or region', type: 'text', maxlength: 100, col: 3 },
        { name: 'country', label: 'Country', type: 'text', maxlength: 100, col: 4 },
        { name: 'postal_code', label: 'Postal code', type: 'text', maxlength: 20, col: 4 },
        { name: 'tax_id', label: 'Tax or company registration number', type: 'text', maxlength: 50, col: 4 },
    ], Object.assign({}, info, s), function (body) { return DRP.request('POST', DRP.ctx.urls.org_settings, body); }) });

    tabs.push({ key: 'regional', label: 'Currency and region', node: panel('Currency and regional formats', 'Every amount, date and number in the system follows these.', [
        { name: 'currency', label: 'Currency', type: 'select', options: options(Array.from(new Set(CURRENCIES.concat([s.currency])))), required: true, col: 4, help: 'Amounts everywhere use this currency.' },
        { name: 'number_format', label: 'Number format', type: 'select', options: settingsData.choices.number_formats.map(function (f) { return { value: f.key, label: f.example }; }), required: true, col: 4 },
        { name: 'date_format', label: 'Date format', type: 'select', options: options(settingsData.choices.date_formats), required: true, col: 4 },
        { name: 'timezone', label: 'Time zone', type: 'select', options: options(Array.from(new Set(timeZones().concat([s.timezone])))), required: true, col: 6 },
        { name: 'fiscal_year_start_month', label: 'Financial year starts in', type: 'select', options: MONTHS.map(function (m, i) { return { value: i + 1, label: m }; }), required: true, col: 6 },
    ], s, function (body) { body.fiscal_year_start_month = Number(body.fiscal_year_start_month); return DRP.request('POST', DRP.ctx.urls.org_settings, body); }, null) });

    tabs.push({ key: 'documents', label: 'Printed documents', node: DRP.el('div', { class: 'd-flex flex-column gap-3' }, [
        panel('Printed documents', 'How quotations, invoices, delivery challans, purchase orders and production cards look when printed or saved as PDF.', [
            { name: 'print_layout', label: 'Layout', type: 'select', required: true, col: 4, options: settingsData.choices.templates.map(function (t) { return { value: t.key, label: t.label }; }),
                help: 'People can still switch layout on the print view.' },
            { name: 'print_show_logo', label: 'Show the logo (otherwise only the company name)', type: 'checkbox', col: 8 },
            { name: 'print_footer', label: 'Closing note', type: 'textarea', maxlength: 500, col: 12, help: 'Printed at the bottom, for example bank details or payment terms.' },
        ], s, function (body) { return DRP.request('POST', DRP.ctx.urls.org_settings, body); }),
        DRP.can('core.branding.update') ? logoCard(s) : null,
    ]) });

    if (DRP.can('core.branding.update')) {
        tabs.push({ key: 'branding', label: 'Branding', node: panel('Branding', 'Colours used across the app. Reload the page after saving to see them everywhere.', [
            { name: 'brand_primary', label: 'Main colour', type: 'text', maxlength: 7, required: true, col: 4, placeholder: '#0E6B6B' },
            { name: 'brand_accent', label: 'Accent colour', type: 'text', maxlength: 7, required: true, col: 4, placeholder: '#F2A93B' },
            { name: 'default_theme', label: 'Default mode', type: 'select', options: [{ value: 'light', label: 'Light' }, { value: 'dark', label: 'Dark' }], required: true, col: 4 },
            { name: 'template', label: 'Look and feel', type: 'select', options: settingsData.choices.templates.map(function (t) { return { value: t.key, label: t.label }; }), required: true, col: 12,
                help: 'The style of cards, tables, buttons and forms for everyone in the company. People can still pick their own from the account menu.' },
        ], s, function (body) { return DRP.request('POST', DRP.ctx.urls.org_settings, body); }) });
    }

    if (hrData) {
        const h = hrData.settings;
        const hhmm = function (value) { return value ? value.slice(0, 5) : ''; };
        const canHr = DRP.can('hr.setup.manage');
        tabs.push({ key: 'attendance', label: 'Attendance and leave', node: panel('Attendance and leave rules', 'Used when attendance is recorded and when leave is requested.', [
            { type: 'heading', label: 'Working day' },
            { name: 'work_start', label: 'Work starts', type: 'time', required: true, col: 3 },
            { name: 'work_end', label: 'Work ends', type: 'time', required: true, col: 3 },
            { name: 'weekly_off_days', label: 'Weekly off days', type: 'checklist', options: WEEKDAYS.map(function (d, i) { return { value: i, label: d }; }), col: 6 },
            { type: 'heading', label: 'Half day' },
            { name: 'half_day_enabled', label: 'Count late arrivals and early departures as a half day', type: 'checkbox', col: 12 },
            { name: 'half_day_after', label: 'Half-day cut-off', type: 'time', col: 4, help: 'Arriving after this time, or leaving before it, is a half day. Used when attendance is set to "Auto from times".' },
            { type: 'heading', label: 'Lateness' },
            { name: 'late_enabled', label: 'Flag people who arrive late', type: 'checkbox', col: 12 },
            { name: 'late_after', label: 'Late after', type: 'time', col: 4 },
            { type: 'heading', label: 'Leave' },
            { name: 'leave_needs_approval', label: 'Leave requests need approval', type: 'checkbox', col: 12, help: 'Turn off to approve every request automatically.' },
        ], { work_start: hhmm(h.work_start), work_end: hhmm(h.work_end), weekly_off_days: h.weekly_off_days, half_day_enabled: h.half_day_enabled,
             half_day_after: hhmm(h.half_day_after), late_enabled: h.late_enabled, late_after: hhmm(h.late_after), leave_needs_approval: h.leave_needs_approval },
        function (body) {
            const payload = Object.assign({}, body, { weekly_off_days: (body.weekly_off_days || []).map(Number) });
            ['half_day_after', 'late_after'].forEach(function (key) { if (!payload[key]) delete payload[key]; });
            return canHr ? DRP.request('POST', DRP.ctx.urls.hr_settings, payload) : Promise.resolve([false, { error: 'You can look at these rules but not change them.' }]);
        }) });

        tabs.push({ key: 'payroll', label: 'Payroll', node: panel('Payroll rules', 'How a day of pay is worked out. Allowances and deductions such as tax are pay components.', [
            { name: 'payroll_basis', label: 'A day of pay is a month\'s salary divided by', type: 'select', required: true, col: 6,
              options: hrData.choices.payroll_basis, help: 'It sets the deduction for an absent day and the pay of someone who joins part way through a month.' },
            { name: 'payroll_fixed_days', label: 'Fixed number of days', type: 'number', min: '1', max: '31', col: 3, help: 'Only used for "A fixed number of days".' },
        ], { payroll_basis: h.payroll_basis, payroll_fixed_days: h.payroll_fixed_days }, function (body) {
            return canHr ? DRP.request('POST', DRP.ctx.urls.hr_settings, { payroll_basis: body.payroll_basis, payroll_fixed_days: Number(body.payroll_fixed_days) || 30 })
                         : Promise.resolve([false, { error: 'You can look at these rules but not change them.' }]);
        }, DRP.can('hr.setup.view') ? DRP.el('div', {}, [
            DRP.el('h3', { class: 'h6', text: 'Allowances, taxes and other deductions' }),
            DRP.el('p', { class: 'text-muted small', text: 'Add the pay components your company uses. Each one can be a fixed amount or a percentage, for everyone or for chosen people.' }),
            DRP.el('a', { class: 'btn btn-outline-secondary', href: '/hr/pay-components/' }, [DRP.icon('wallet'), ' Manage pay components']),
        ]) : null) });
    }

    const lists = [
        { title: 'Pay components', text: 'Allowances, taxes and deductions.', icon: 'wallet', href: '/hr/pay-components/', show: DRP.hasModule('hr') && DRP.can('hr.setup.view') },
        { title: 'Identity document types', text: 'National ID, passport, permits.', icon: 'file-text', href: '/hr/id-types/', show: DRP.hasModule('hr') && DRP.can('hr.setup.view') },
        { title: 'Leave types', text: 'Annual, sick, unpaid and more.', icon: 'tag', href: '/hr/leave-types/', show: DRP.hasModule('hr') && DRP.can('hr.setup.view') },
        { title: 'Holidays', text: 'Days nobody is expected to work.', icon: 'layers', href: '/hr/holidays/', show: DRP.hasModule('hr') && DRP.can('hr.setup.view') },
        { title: 'Asset categories', text: 'Laptops, phones, vehicles.', icon: 'box', href: '/hr/asset-categories/', show: DRP.hasModule('hr') && DRP.can('hr.setup.view') },
        { title: 'Document numbering', text: 'Prefixes, digits and branch numbering.', icon: 'tag', href: '/administration/numbering/', show: DRP.can('core.settings.view') },
        { title: 'Tax rates', text: 'Rates used on sales and purchases.', icon: 'receipt', href: '/settings/tax-rates/', show: DRP.can('core.tax.view') },
        { title: 'Departments', text: 'How the company is organised.', icon: 'layers', href: '/departments/', show: DRP.can('core.department.view') },
        { title: 'Branches', text: 'Offices and sites.', icon: 'map-pin', href: '/branches/', show: DRP.can('core.branch.view') },
        { title: 'Roles and access', text: 'Who can see and do what.', icon: 'shield', href: '/administration/roles/', show: DRP.can('core.role.view') },
    ];
    if (lists.some(function (l) { return l.show; })) tabs.push({ key: 'lists', label: 'Lists and setup', node: linkCards(lists) });

    const root = document.getElementById('settings-root');
    const hash = window.location.hash.replace('#', '');
    let active = tabs.some(function (t) { return t.key === hash; }) ? hash : tabs[0].key;
    const nav = DRP.el('ul', { class: 'nav nav-tabs mb-3', role: 'tablist' });
    const body = DRP.el('div', {});
    const show = function (key) {
        active = key;
        window.history.replaceState(null, '', '#' + key);
        showError('');
        nav.replaceChildren(...tabs.map(function (t) {
            return DRP.el('li', { class: 'nav-item', role: 'presentation' }, DRP.el('button', {
                type: 'button', class: 'nav-link' + (t.key === active ? ' active' : ''), role: 'tab', 'aria-selected': t.key === active ? 'true' : 'false',
                onClick: function () { show(t.key); } }, t.label));
        }));
        body.replaceChildren(tabs.find(function (t) { return t.key === active; }).node);
    };
    root.replaceChildren(nav, body);
    show(active);
    if (!canUpdate) showError('You can look at these settings but your role does not allow changing them.');
}
