let vendorsTable = null;

const VENDOR_FIELDS = function () {
    return [
        { name: 'name', label: 'Vendor name', type: 'text', required: true, maxlength: 200 },
        { name: 'code', label: 'Code', type: 'text', maxlength: 30, help: 'Leave empty to number it automatically.' },
        { name: 'email', label: 'Email', type: 'email', maxlength: 254 },
        { name: 'phone', label: 'Phone', type: 'tel', maxlength: 30 },
        { name: 'tax_number', label: 'Tax number', type: 'text', maxlength: 50 },
        { name: 'payment_terms_days', label: 'Payment terms (days)', type: 'number', min: '0', help: '0 means payment is due immediately.' },
        { name: 'address', label: 'Address', type: 'textarea', col: 12 },
        { name: 'notes', label: 'Notes', type: 'textarea', col: 12 },
    ];
};

function vendorBody(values) {
    const body = Object.assign({}, values);
    if (body.payment_terms_days === null) body.payment_terms_days = 0;
    if (!body.code) delete body.code;
    return body;
}

function VendorsListInit() {
    const canManage = DRP.can('procurement.vendor.manage');
    const addBtn = canManage
        ? DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: function () { openVendorForm(null); } }, [DRP.icon('plus'), ' Add vendor'])
        : null;

    vendorsTable = new DRP.DataTable({
        el: '#vendors-table',
        url: DRP.ctx.urls.proc_vendors,
        searchPlaceholder: 'Search name, code, email or phone',
        defaultOrdering: 'name',
        toolbarActions: addBtn ? [addBtn] : [],
        filters: [{ key: 'active', label: 'All statuses', options: [{ value: 'true', label: 'Active' }, { value: 'false', label: 'Inactive' }] }],
        columns: [
            { key: 'code', label: 'Code', sort: 'code', class: 'text-nowrap', render: function (row) { return DRP.el('span', { class: 'font-monospace', text: row.code }); } },
            { key: 'name', label: 'Vendor', sort: 'name', render: function (row) {
                return DRP.el('a', { href: '/procurement/vendors/' + row.id + '/', class: 'drp-cell-title', text: row.name });
            } },
            { key: 'primary_contact', label: 'Contact', render: function (row) { return row.primary_contact || '—'; } },
            { key: 'email', label: 'Email', render: function (row) { return row.email || '—'; } },
            { key: 'phone', label: 'Phone', render: function (row) { return row.phone || '—'; } },
            { key: 'payment_terms_days', label: 'Payment terms', class: 'drp-num', render: function (row) { return row.payment_terms_days ? row.payment_terms_days + ' days' : 'Immediate'; } },
            { key: 'active', label: 'Status', render: DRP.activeBadge },
        ],
        actions: function (row) {
            return [
                { label: 'Open vendor', icon: 'users', onClick: function () { window.location.href = '/procurement/vendors/' + row.id + '/'; } },
                { label: 'Edit vendor', icon: 'edit', hidden: !canManage, onClick: openVendorForm },
                { label: 'Deactivate vendor', icon: 'ban', danger: true, hidden: !canManage || !row.active, onClick: deactivateVendor },
                { label: 'Reactivate vendor', icon: 'rotate-ccw', hidden: !canManage || row.active, onClick: reactivateVendor },
            ];
        },
        empty: { title: 'No vendors yet', text: 'Add the companies you buy from.', actionLabel: canManage ? 'Add vendor' : null, onAction: function () { openVendorForm(null); } },
    });
}

function openVendorForm(row, onDone) {
    const editing = row !== null;
    DRP.openForm({
        title: editing ? 'Edit vendor' : 'Add vendor', submitText: editing ? 'Save changes' : 'Create vendor',
        values: row ? Object.assign({}, row, { payment_terms_days: row.payment_terms_days }) : { payment_terms_days: 0 },
        fields: VENDOR_FIELDS(),
        onSubmit: function (values) {
            const body = vendorBody(values);
            return editing
                ? DRP.request('PUT', DRP.ctx.urls.proc_vendors + row.id + '/', body)
                : DRP.request('POST', DRP.ctx.urls.proc_vendors, body);
        },
        onSuccess: function () {
            DRP.toast(editing ? 'Vendor updated.' : 'Vendor created.');
            if (onDone) onDone(); else vendorsTable.reload();
        },
    });
}

async function deactivateVendor(row, onDone) {
    const confirmed = await DRP.confirm({
        title: 'Deactivate ' + row.name + '?',
        message: 'You can no longer create new documents for this vendor. Past documents stay as they are.',
        confirmText: 'Deactivate', danger: true,
    });
    if (!confirmed) return;
    const [ok, result] = await DRP.request('DELETE', DRP.ctx.urls.proc_vendors + row.id + '/');
    if (ok) { DRP.toast('Vendor deactivated.'); if (typeof onDone === 'function') onDone(); else vendorsTable.reload(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}

async function reactivateVendor(row, onDone) {
    const [ok, result] = await DRP.request('PUT', DRP.ctx.urls.proc_vendors + row.id + '/', { active: true });
    if (ok) { DRP.toast('Vendor reactivated.'); if (typeof onDone === 'function') onDone(); else vendorsTable.reload(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}

// ---- Vendor page: profile, contacts and recent orders -------------------------
let currentVendor = null;
let currentVendorId = 0;

function VendorDetailInit(vendorId) {
    currentVendorId = vendorId;
    document.getElementById('btn-retry').addEventListener('click', loadVendor);
    document.getElementById('btn-add-contact').addEventListener('click', function () { openContactForm(null); });
    loadVendor();
}

function vendorState(name) {
    ['loading', 'error', 'content'].forEach(function (state) {
        document.getElementById('state-' + state).classList.toggle('d-none', state !== name);
    });
}

async function loadVendor() {
    vendorState('loading');
    const [ok, result] = await DRP.request('GET', DRP.ctx.urls.proc_vendors + currentVendorId + '/');
    if (!ok) { document.getElementById('error-text').textContent = DRP.errorText(result); vendorState('error'); return; }
    currentVendor = result.data;
    renderVendor();
    vendorState('content');
    loadVendorOrders();
}

function renderVendor() {
    const vendor = currentVendor;
    const canManage = DRP.can('procurement.vendor.manage');
    document.getElementById('vendor-name').textContent = vendor.name;
    document.getElementById('vendor-code').textContent = vendor.code;
    document.getElementById('vendor-status').replaceChildren(DRP.activeBadge(vendor));
    document.title = vendor.name + ' | ' + document.title.split('|').pop().trim();

    const fact = function (label, value) { return DRP.el('div', {}, [DRP.el('dt', { text: label }), DRP.el('dd', { text: value || '—' })]); };
    document.getElementById('vendor-facts').replaceChildren(
        fact('Email', vendor.email), fact('Phone', vendor.phone), fact('Tax number', vendor.tax_number),
        fact('Payment terms', vendor.payment_terms_days ? vendor.payment_terms_days + ' days' : 'Immediate'),
        fact('Address', vendor.address), fact('Notes', vendor.notes));

    const actions = [];
    if (canManage) {
        actions.push(DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary', onClick: function () { openVendorForm(vendor, loadVendor); } }, [DRP.icon('edit'), ' Edit']));
        actions.push(vendor.active
            ? DRP.el('button', { type: 'button', class: 'btn btn-outline-danger', onClick: function () { deactivateVendor(vendor, loadVendor); } }, [DRP.icon('ban'), ' Deactivate'])
            : DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary', onClick: function () { reactivateVendor(vendor, loadVendor); } }, [DRP.icon('rotate-ccw'), ' Reactivate']));
    }
    if (DRP.can('procurement.order.manage') && vendor.active) {
        actions.push(DRP.el('a', { class: 'btn btn-primary', href: '/procurement/order-form/' }, [DRP.icon('cart'), ' New purchase order']));
    }
    document.getElementById('vendor-actions').replaceChildren(...actions);
    document.getElementById('btn-add-contact').classList.toggle('d-none', !canManage);

    const body = document.getElementById('contacts-body');
    if (!vendor.contacts.length) {
        body.replaceChildren(DRP.el('tr', {}, DRP.el('td', { colspan: '5', class: 'text-muted text-center py-4', text: 'No contacts yet.' })));
    } else {
        body.replaceChildren(...vendor.contacts.map(function (contact) {
            const buttons = canManage ? DRP.el('div', { class: 'd-flex gap-1 justify-content-end' }, [
                DRP.el('button', { type: 'button', class: 'btn btn-icon', 'aria-label': 'Edit ' + contact.name, title: 'Edit contact', onClick: function () { openContactForm(contact); } }, DRP.icon('edit')),
                DRP.el('button', { type: 'button', class: 'btn btn-icon is-danger', 'aria-label': 'Remove ' + contact.name, title: 'Remove contact', onClick: function () { removeContact(contact); } }, DRP.icon('x')),
            ]) : null;
            return DRP.el('tr', {}, [
                DRP.el('td', {}, [DRP.el('span', { class: 'drp-cell-title', text: contact.name }), contact.is_primary ? DRP.badge('Primary', 'primary') : null]),
                DRP.el('td', { text: contact.designation || '—' }),
                DRP.el('td', { text: contact.email || '—' }),
                DRP.el('td', { text: contact.phone || '—' }),
                DRP.el('td', { class: 'text-end' }, buttons),
            ]);
        }));
    }
}

function openContactForm(contact) {
    const editing = contact !== null;
    const base = DRP.ctx.urls.proc_vendors + currentVendorId + '/contacts/';
    DRP.openForm({
        title: editing ? 'Edit contact' : 'Add contact', submitText: editing ? 'Save changes' : 'Add contact', size: 'md',
        values: contact || { is_primary: !currentVendor.contacts.length },
        fields: [
            { name: 'name', label: 'Name', type: 'text', required: true, maxlength: 150 },
            { name: 'designation', label: 'Designation', type: 'text', maxlength: 100 },
            { name: 'email', label: 'Email', type: 'email', maxlength: 254 },
            { name: 'phone', label: 'Phone', type: 'tel', maxlength: 30 },
            { name: 'is_primary', label: 'Primary contact', type: 'checkbox', col: 12 },
        ],
        onSubmit: function (values) {
            return editing ? DRP.request('PUT', base + contact.id + '/', values) : DRP.request('POST', base, values);
        },
        onSuccess: function () { DRP.toast(editing ? 'Contact updated.' : 'Contact added.'); loadVendor(); },
    });
}

async function removeContact(contact) {
    const confirmed = await DRP.confirm({ title: 'Remove ' + contact.name + '?', message: 'This contact is deleted from the vendor.', confirmText: 'Remove', danger: true });
    if (!confirmed) return;
    const [ok, result] = await DRP.request('DELETE', DRP.ctx.urls.proc_vendors + currentVendorId + '/contacts/' + contact.id + '/');
    if (ok) { DRP.toast('Contact removed.'); loadVendor(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}

async function loadVendorOrders() {
    const card = document.getElementById('vendor-orders-card');
    if (!DRP.can('procurement.order.view')) { card.classList.add('d-none'); return; }
    const rows = await DRP.fetchOptions(DRP.ctx.urls.proc_orders, { vendor: currentVendorId, page_size: 5 });
    card.classList.toggle('d-none', !rows.length);
    document.getElementById('vendor-orders-body').replaceChildren(...rows.map(function (o) {
        return DRP.el('tr', {}, [
            DRP.el('td', {}, DRP.docLink(o.number, '/procurement/orders/' + o.id + '/')),
            DRP.el('td', { text: DRP.fmt.dateOnly(o.order_date) }),
            DRP.el('td', { class: 'drp-num', text: DRP.fmt.money(o.total) }),
            DRP.el('td', {}, DRP.statusBadge(o.status, o.status_label)),
        ]);
    }));
}
