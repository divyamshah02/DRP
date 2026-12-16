const REQ_API = () => DRP.ctx.urls.proc_requests;

function RequestsListInit() {
    const canManage = DRP.can('procurement.request.manage');
    new DRP.DataTable({
        el: '#requests-table',
        url: REQ_API(),
        searchPlaceholder: 'Search number or purpose',
        defaultOrdering: '-date',
        toolbarActions: canManage ? [DRP.el('a', { class: 'btn btn-primary', href: '/procurement/request-form/' }, [DRP.icon('plus'), ' New request'])] : [],
        filters: [
            { key: 'status', label: 'All statuses', options: [
                { value: 'draft', label: 'Draft' }, { value: 'submitted', label: 'Submitted' }, { value: 'approved', label: 'Approved' },
                { value: 'rejected', label: 'Rejected' }, { value: 'ordered', label: 'Ordered' }, { value: 'cancelled', label: 'Cancelled' }] },
            { key: 'date_from', label: 'From', type: 'date' },
            { key: 'date_to', label: 'To', type: 'date' },
        ],
        columns: [
            { key: 'number', label: 'Number', sort: 'number', class: 'text-nowrap', render: function (row) { return DRP.docLink(row.number, '/procurement/requests/' + row.id + '/'); } },
            { key: 'request_date', label: 'Date', sort: 'date', class: 'text-nowrap', render: function (row) { return DRP.fmt.dateOnly(row.request_date); } },
            { key: 'purpose', label: 'Purpose', render: function (row) { return row.purpose || '—'; } },
            { key: 'department_name', label: 'Department', render: function (row) { return row.department_name || '—'; } },
            { key: 'required_by', label: 'Needed by', class: 'text-nowrap', render: function (row) { return row.required_by ? DRP.fmt.dateOnly(row.required_by) : '—'; } },
            { key: 'line_count', label: 'Lines', class: 'drp-num' },
            { key: 'status', label: 'Status', render: function (row) { return DRP.statusBadge(row.status, row.status_label); } },
            { key: 'created_by_name', label: 'Requested by' },
        ],
        empty: { title: 'No purchase requests yet', text: 'Requests let teams ask for what they need before anything is ordered.',
                 actionLabel: canManage ? 'New request' : null, onAction: function () { window.location.href = '/procurement/request-form/'; } },
    });
}

function RequestDetailInit(id) {
    const base = REQ_API();
    const post = function (action, body) { return function () { return DRP.request('POST', base + id + '/' + action + '/', body || {}); }; };

    new DRP.DocumentDetail({
        approvalType: 'procurement.request',
        api: base, id: id, backUrl: '/procurement/requests/', backLabel: 'Purchase requests',
        eyebrow: function () { return 'Purchase request'; },
        title: function (doc) { return doc.number; },
        status: function (doc) { return DRP.statusBadge(doc.status, doc.status_label); },
        facts: function (doc) {
            return [
                ['Date', DRP.fmt.dateOnly(doc.request_date)],
                ['Needed by', doc.required_by ? DRP.fmt.dateOnly(doc.required_by) : ''],
                ['Department', doc.department_name],
                ['Purpose', doc.purpose],
                ['Requested by', doc.created_by_name],
                doc.decided_by_name ? [doc.status === 'rejected' ? 'Rejected by' : 'Approved by', doc.decided_by_name + (doc.decision_note ? ' (' + doc.decision_note + ')' : '')] : null,
            ];
        },
        lineColumns: DRP.detailLineColumns(false).concat([{ label: 'Remarks', render: function (line) { return line.remarks; } }]),
        notes: function (doc) { return doc.notes; },
        actions: function (doc) {
            const draft = doc.status === 'draft';
            return [
                { label: 'Edit', icon: 'edit', href: '/procurement/request-form/?id=' + doc.id, show: draft && DRP.can('procurement.request.manage') },
                { label: 'Submit for approval', icon: 'check', kind: 'primary', show: draft && DRP.can('procurement.request.manage'),
                  run: post('submit'), success: 'Request submitted.' },
                { gated: true, label: 'Approve', icon: 'check', kind: 'primary', show: doc.status === 'submitted' && DRP.can('procurement.request.approve'),
                  run: post('approve'), success: 'Request approved.',
                  confirm: { title: 'Approve ' + doc.number + '?', message: 'It can then be turned into a purchase order.' } },
                { label: 'Reject', icon: 'ban', kind: 'danger', show: doc.status === 'submitted' && DRP.can('procurement.request.approve'),
                  run: post('reject'), success: 'Request rejected.',
                  confirm: { title: 'Reject ' + doc.number + '?', message: 'The requester will see it as rejected.', danger: true } },
                { label: 'Create purchase order', icon: 'cart', kind: 'primary', show: doc.status === 'approved' && DRP.can('procurement.order.manage'),
                  run: function () { return chooseVendorAndOrder(doc); }, redirect: function (order) { return '/procurement/orders/' + order.id + '/?notice=' + encodeURIComponent('Draft purchase order created. Add the prices.'); } },
                { label: 'Cancel request', icon: 'x', kind: 'danger', show: ['draft', 'submitted', 'approved'].includes(doc.status) && DRP.can('procurement.request.manage'),
                  run: post('cancel'), success: 'Request cancelled.',
                  confirm: { title: 'Cancel ' + doc.number + '?', message: 'This cannot be undone.', danger: true } },
            ];
        },
        related: [{
            title: 'Purchase orders', show: function () { return DRP.can('procurement.order.view'); },
            load: function (doc) { return DRP.fetchOptions(DRP.ctx.urls.proc_orders, { request: doc.id }); },
            columns: [
                { label: 'Order', render: function (o) { return DRP.docLink(o.number, '/procurement/orders/' + o.id + '/'); } },
                { label: 'Vendor', render: function (o) { return o.vendor_name; } },
                { label: 'Total', class: 'drp-num', render: function (o) { return DRP.fmt.money(o.total); } },
                { label: 'Status', render: function (o) { return DRP.statusBadge(o.status, o.status_label); } },
            ],
        }],
    });
}

// Asks which vendor, then creates the draft purchase order. Resolves like a request: [ok, result].
function chooseVendorAndOrder(doc) {
    return new Promise(function (resolve) {
        let settled = false;
        DRP.openForm({
            title: 'Create purchase order', submitText: 'Create draft order', size: 'md',
            fields: [DRP.partyField('vendor_id', 'Vendor', DRP.ctx.urls.proc_vendors, null)].map(function (f) { return Object.assign(f, { col: 12 }); }),
            onSubmit: async function (values) {
                const [ok, result] = await DRP.request('POST', REQ_API() + doc.id + '/create-order/', { vendor_id: values.vendor_id });
                if (ok) { settled = true; resolve([ok, result]); }
                return [ok, result];
            },
            onSuccess: function () {},
        });
        // Closing the dialog without submitting leaves the page as it was.
        document.addEventListener('hidden.bs.modal', function () { if (!settled) resolve([false, { cancelled: true }]); }, { once: true });
    });
}

async function RequestFormInit(id) {
    new DRP.DocumentFormPage({
        api: REQ_API(), id: id, backUrl: '/procurement/requests/',
        detailUrl: function (doc) { return '/procurement/requests/' + doc.id + '/'; },
        editable: function (doc) { return doc.status === 'draft'; },
        heading: function (doc) { return doc ? 'Edit ' + doc.number : 'New purchase request'; },
        subtitle: 'Say what is needed and when. Approvers turn it into an order.',
        prepare: async function () {
            const departments = DRP.can('core.department.view') ? await DRP.optionsFrom(DRP.ctx.urls.departments, { active: 'true' }) : [];
            return { departments: departments };
        },
        header: function (context) {
            return [
                { name: 'request_date', label: 'Date', type: 'date', required: true, col: 3 },
                { name: 'required_by', label: 'Needed by', type: 'date', col: 3 },
                { name: 'department_id', label: 'Department', type: 'select', options: context.departments, col: 3, hidden: !context.departments.length },
                { name: 'purpose', label: 'Purpose', type: 'text', maxlength: 255, col: 12, placeholder: 'What is this for?' },
                { name: 'notes', label: 'Notes', type: 'textarea', col: 12, maxlength: 2000 },
            ];
        },
        headerValues: function (doc) {
            return doc ? { request_date: doc.request_date, required_by: doc.required_by, department_id: doc.department, purpose: doc.purpose, notes: doc.notes }
                       : { request_date: new Date().toLocaleDateString('en-CA') };
        },
        lineColumns: function () { return DRP.lineColumns({ priced: false }); },
        lines: function (doc) { return doc ? DRP.linesToForm(doc.lines) : []; },
        toPayload: function (header, lines) {
            return { request_date: header.request_date, required_by: header.required_by, department_id: header.department_id,
                     purpose: header.purpose, notes: header.notes, lines: DRP.linesToPayload(lines, false) };
        },
        buttons: [{ label: 'Save and submit', icon: 'check', primary: true, show: function () { return true; },
                    then: function (saved) { return DRP.request('POST', REQ_API() + saved.id + '/submit/', {}); }, notice: 'Request submitted for approval.' }],
    });
}
