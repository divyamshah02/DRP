let customersTable = null;

const CUSTOMER_FIELDS = function () {
    return [
        { name: 'name', label: 'Customer name', type: 'text', required: true, maxlength: 200 },
        { name: 'code', label: 'Code', type: 'text', maxlength: 30, help: 'Leave empty to number it automatically.' },
        { name: 'email', label: 'Email', type: 'email', maxlength: 254 },
        { name: 'phone', label: 'Phone', type: 'tel', maxlength: 30 },
        { name: 'tax_number', label: 'Tax number', type: 'text', maxlength: 50 },
        { name: 'payment_terms_days', label: 'Payment terms (days)', type: 'number', min: '0', help: '0 means payment is due immediately.' },
        { name: 'address', label: 'Billing address', type: 'textarea', col: 6 },
        { name: 'shipping_address', label: 'Delivery address', type: 'textarea', col: 6, help: 'Leave empty when it is the same.' },
        { name: 'notes', label: 'Notes', type: 'textarea', col: 12 },
    ];
};

function customerBody(values) {
    const body = Object.assign({}, values);
    if (body.payment_terms_days === null) body.payment_terms_days = 0;
    if (!body.code) delete body.code;
    return body;
}

function CustomersListInit() {
    const canManage = DRP.can('sales.customer.manage');
    const addBtn = canManage
        ? DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: function () { openCustomerForm(null); } }, [DRP.icon('plus'), ' Add customer'])
        : null;

    customersTable = new DRP.DataTable({
        el: '#customers-table',
        url: DRP.ctx.urls.sales_customers,
        searchPlaceholder: 'Search name, code, email or phone',
        defaultOrdering: 'name',
        toolbarActions: addBtn ? [addBtn] : [],
        filters: [{ key: 'active', label: 'All statuses', options: [{ value: 'true', label: 'Active' }, { value: 'false', label: 'Inactive' }] }],
        columns: [
            { key: 'code', label: 'Code', sort: 'code', class: 'text-nowrap', render: function (row) { return DRP.el('span', { class: 'font-monospace', text: row.code }); } },
            { key: 'name', label: 'Customer', sort: 'name', render: function (row) {
                return DRP.el('a', { href: '/sales/customers/' + row.id + '/', class: 'drp-cell-title', text: row.name });
            } },
            { key: 'primary_contact', label: 'Contact', render: function (row) { return row.primary_contact || '—'; } },
            { key: 'email', label: 'Email', render: function (row) { return row.email || '—'; } },
            { key: 'phone', label: 'Phone', render: function (row) { return row.phone || '—'; } },
            { key: 'payment_terms_days', label: 'Payment terms', class: 'drp-num', render: function (row) { return row.payment_terms_days ? row.payment_terms_days + ' days' : 'Immediate'; } },
            { key: 'active', label: 'Status', render: DRP.activeBadge },
        ],
        actions: function (row) {
            return [
                { label: 'Open customer', icon: 'users', onClick: function () { window.location.href = '/sales/customers/' + row.id + '/'; } },
                { label: 'Edit customer', icon: 'edit', hidden: !canManage, onClick: openCustomerForm },
                { label: 'Deactivate customer', icon: 'ban', danger: true, hidden: !canManage || !row.active, onClick: deactivateCustomer },
                { label: 'Reactivate customer', icon: 'rotate-ccw', hidden: !canManage || row.active, onClick: reactivateCustomer },
            ];
        },
        empty: { title: 'No customers yet', text: 'Add the people and companies you sell to.', actionLabel: canManage ? 'Add customer' : null, onAction: function () { openCustomerForm(null); } },
    });
}

function openCustomerForm(row, onDone) {
    const editing = row !== null;
    DRP.openForm({
        title: editing ? 'Edit customer' : 'Add customer', submitText: editing ? 'Save changes' : 'Create customer',
        values: row ? Object.assign({}, row, { payment_terms_days: row.payment_terms_days }) : { payment_terms_days: 0 },
        fields: CUSTOMER_FIELDS(),
        onSubmit: function (values) {
            const body = customerBody(values);
            return editing
                ? DRP.request('PUT', DRP.ctx.urls.sales_customers + row.id + '/', body)
                : DRP.request('POST', DRP.ctx.urls.sales_customers, body);
        },
        onSuccess: function () {
            DRP.toast(editing ? 'Customer updated.' : 'Customer created.');
            if (onDone) onDone(); else customersTable.reload();
        },
    });
}

async function deactivateCustomer(row, onDone) {
    const confirmed = await DRP.confirm({
        title: 'Deactivate ' + row.name + '?',
        message: 'You can no longer create new documents for this customer. Past documents stay as they are.',
        confirmText: 'Deactivate', danger: true,
    });
    if (!confirmed) return;
    const [ok, result] = await DRP.request('DELETE', DRP.ctx.urls.sales_customers + row.id + '/');
    if (ok) { DRP.toast('Customer deactivated.'); if (typeof onDone === 'function') onDone(); else customersTable.reload(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}

async function reactivateCustomer(row, onDone) {
    const [ok, result] = await DRP.request('PUT', DRP.ctx.urls.sales_customers + row.id + '/', { active: true });
    if (ok) { DRP.toast('Customer reactivated.'); if (typeof onDone === 'function') onDone(); else customersTable.reload(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}

// ---- Customer page: profile, contacts and recent orders -------------------------
let currentCustomer = null;
let currentCustomerId = 0;

function CustomerDetailInit(customerId) {
    currentCustomerId = customerId;
    document.getElementById('btn-retry').addEventListener('click', loadCustomer);
    document.getElementById('btn-add-contact').addEventListener('click', function () { openContactForm(null); });
    loadCustomer();
}

function customerState(name) {
    ['loading', 'error', 'content'].forEach(function (state) {
        document.getElementById('state-' + state).classList.toggle('d-none', state !== name);
    });
}

async function loadCustomer() {
    customerState('loading');
    const [ok, result] = await DRP.request('GET', DRP.ctx.urls.sales_customers + currentCustomerId + '/');
    if (!ok) { document.getElementById('error-text').textContent = DRP.errorText(result); customerState('error'); return; }
    currentCustomer = result.data;
    renderCustomer();
    customerState('content');
    loadCustomerOrders();
}

function renderCustomer() {
    const customer = currentCustomer;
    const canManage = DRP.can('sales.customer.manage');
    document.getElementById('customer-name').textContent = customer.name;
    document.getElementById('customer-code').textContent = customer.code;
    document.getElementById('customer-status').replaceChildren(DRP.activeBadge(customer));
    document.title = customer.name + ' | ' + document.title.split('|').pop().trim();

    const fact = function (label, value) { return DRP.el('div', {}, [DRP.el('dt', { text: label }), DRP.el('dd', { text: value || '—' })]); };
    document.getElementById('customer-facts').replaceChildren(...[
        fact('Email', customer.email), fact('Phone', customer.phone), fact('Tax number', customer.tax_number),
        fact('Payment terms', customer.payment_terms_days ? customer.payment_terms_days + ' days' : 'Immediate'),
        fact('Billing address', customer.address), fact('Delivery address', customer.shipping_address), fact('Notes', customer.notes),
        DRP.can('sales.invoice.view') ? fact('Owes you', DRP.fmt.money(customer.outstanding) + (Number(customer.overdue) ? ' (' + DRP.fmt.money(customer.overdue) + ' overdue)' : '')) : null].filter(Boolean));

    const actions = [];
    if (canManage) {
        actions.push(DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary', onClick: function () { openCustomerForm(customer, loadCustomer); } }, [DRP.icon('edit'), ' Edit']));
        actions.push(customer.active
            ? DRP.el('button', { type: 'button', class: 'btn btn-outline-danger', onClick: function () { deactivateCustomer(customer, loadCustomer); } }, [DRP.icon('ban'), ' Deactivate'])
            : DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary', onClick: function () { reactivateCustomer(customer, loadCustomer); } }, [DRP.icon('rotate-ccw'), ' Reactivate']));
    }
    if (DRP.can('sales.order.manage') && customer.active) {
        actions.push(DRP.el('a', { class: 'btn btn-primary', href: '/sales/order-form/' }, [DRP.icon('cart'), ' New sales order']));
    }
    document.getElementById('customer-actions').replaceChildren(...actions);
    document.getElementById('btn-add-contact').classList.toggle('d-none', !canManage);

    const body = document.getElementById('contacts-body');
    if (!customer.contacts.length) {
        body.replaceChildren(DRP.el('tr', {}, DRP.el('td', { colspan: '5', class: 'text-muted text-center py-4', text: 'No contacts yet.' })));
    } else {
        body.replaceChildren(...customer.contacts.map(function (contact) {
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
    const base = DRP.ctx.urls.sales_customers + currentCustomerId + '/contacts/';
    DRP.openForm({
        title: editing ? 'Edit contact' : 'Add contact', submitText: editing ? 'Save changes' : 'Add contact', size: 'md',
        values: contact || { is_primary: !currentCustomer.contacts.length },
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
        onSuccess: function () { DRP.toast(editing ? 'Contact updated.' : 'Contact added.'); loadCustomer(); },
    });
}

async function removeContact(contact) {
    const confirmed = await DRP.confirm({ title: 'Remove ' + contact.name + '?', message: 'This contact is deleted from the customer.', confirmText: 'Remove', danger: true });
    if (!confirmed) return;
    const [ok, result] = await DRP.request('DELETE', DRP.ctx.urls.sales_customers + currentCustomerId + '/contacts/' + contact.id + '/');
    if (ok) { DRP.toast('Contact removed.'); loadCustomer(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}

async function loadCustomerOrders() {
    const card = document.getElementById('customer-orders-card');
    if (!DRP.can('sales.order.view')) { card.classList.add('d-none'); return; }
    const rows = await DRP.fetchOptions(DRP.ctx.urls.sales_orders, { customer: currentCustomerId, page_size: 5 });
    card.classList.toggle('d-none', !rows.length);
    document.getElementById('customer-orders-body').replaceChildren(...rows.map(function (o) {
        return DRP.el('tr', {}, [
            DRP.el('td', {}, DRP.docLink(o.number, '/sales/orders/' + o.id + '/')),
            DRP.el('td', { text: DRP.fmt.dateOnly(o.order_date) }),
            DRP.el('td', { class: 'drp-num', text: DRP.fmt.money(o.total) }),
            DRP.el('td', {}, DRP.statusBadge(o.status, o.status_label)),
        ]);
    }));
}
