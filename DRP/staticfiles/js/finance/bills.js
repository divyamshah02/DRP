const BILL_API = () => DRP.ctx.urls.fin_bills;

function billStatusBadge(bill) {
    const badges = [DRP.statusBadge(bill.status, bill.status_label, { posted: 'primary', partially_paid: 'warning', paid: 'success' })];
    if (bill.is_overdue) badges.push(DRP.badge('Overdue', 'danger'));
    return DRP.el('span', { class: 'd-inline-flex gap-1 flex-wrap' }, badges);
}

function BillsListInit() {
    const canManage = DRP.can('finance.bill.manage');
    new DRP.DataTable({
        el: '#bills-table',
        url: BILL_API(),
        searchPlaceholder: 'Search number, supplier or reference',
        defaultOrdering: '-date',
        toolbarActions: canManage ? [DRP.el('a', { class: 'btn btn-primary', href: '/finance/bill-form/' }, [DRP.icon('plus'), ' New bill'])] : [],
        filters: [
            { key: 'status', label: 'All statuses', options: [{ value: 'draft', label: 'Draft' }, { value: 'posted', label: 'Posted' }, { value: 'partially_paid', label: 'Partially paid' }, { value: 'paid', label: 'Paid' }, { value: 'cancelled', label: 'Cancelled' }] },
            { key: 'overdue', label: 'All due dates', options: [{ value: 'true', label: 'Overdue only' }] },
            { key: 'date_from', label: 'From', type: 'date' },
            { key: 'date_to', label: 'To', type: 'date' },
        ],
        columns: [
            { key: 'number', label: 'Number', sort: 'number', class: 'text-nowrap', render: function (row) { return DRP.docLink(row.number, '/finance/bills/' + row.id + '/'); } },
            { key: 'supplier', label: 'Supplier', render: function (row) {
                return DRP.el('div', {}, [DRP.el('span', { class: 'drp-cell-title', text: row.supplier }), row.reference ? DRP.el('span', { class: 'drp-cell-sub', text: row.reference }) : null]);
            } },
            { key: 'bill_date', label: 'Date', sort: 'date', class: 'text-nowrap', render: function (row) { return DRP.fmt.dateOnly(row.bill_date); } },
            { key: 'due_date', label: 'Due', class: 'text-nowrap', render: function (row) { return row.due_date ? DRP.fmt.dateOnly(row.due_date) : '—'; } },
            { key: 'total', label: 'Total', class: 'drp-num', render: function (row) { return DRP.fmt.money(row.total); } },
            { key: 'balance', label: 'Balance', class: 'drp-num', render: function (row) { return ['posted', 'partially_paid'].includes(row.status) ? DRP.fmt.money(row.balance) : '—'; } },
            { key: 'status', label: 'Status', render: billStatusBadge },
        ],
        empty: { title: 'No bills yet', text: 'Record what suppliers bill you, then pay it from a bank or cash account.',
                 actionLabel: canManage ? 'New bill' : null, onAction: function () { window.location.href = '/finance/bill-form/'; } },
    });
}

function BillDetailInit(id) {
    const post = function (action) { return function () { return DRP.request('POST', BILL_API() + id + '/' + action + '/', {}); }; };
    let page = null;

    const removePayment = async function (payment) {
        const confirmed = await DRP.confirm({ title: 'Remove this payment?', message: DRP.fmt.money(payment.amount) + ' paid on ' + DRP.fmt.dateOnly(payment.payment_date) + ' is taken off the bill.', confirmText: 'Remove', danger: true });
        if (!confirmed) return;
        const [ok, result] = await DRP.request('DELETE', BILL_API() + id + '/payments/' + payment.id + '/');
        if (ok) { DRP.toast('Payment removed.'); page.load(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
    };

    const openPaymentForm = async function (doc) {
        const accounts = (await DRP.fetchOptions(DRP.ctx.urls.fin_accounts, { active: 'true', type: 'asset' }))
            .map(function (a) { return { value: a.id, label: a.code + ' · ' + a.name }; });
        const bank = accounts.find(function (a) { return a.label.startsWith('1010'); });
        DRP.openForm({
            title: 'Pay ' + doc.number, submitText: 'Record payment', size: 'md',
            values: { amount: Number(doc.balance), payment_date: new Date().toLocaleDateString('en-CA'), paid_from_id: bank ? bank.value : null },
            fields: [
                { name: 'amount', label: 'Amount', type: 'number', step: '0.01', min: '0.01', required: true, col: 6, help: 'Up to ' + DRP.fmt.money(doc.balance) + ' is still owed.' },
                { name: 'payment_date', label: 'Date paid', type: 'date', required: true, col: 6 },
                { name: 'paid_from_id', label: 'Paid from', type: 'select', options: accounts, required: true, col: 6 },
                { name: 'reference', label: 'Reference', type: 'text', maxlength: 100, col: 6 },
            ],
            onSubmit: function (values) { return DRP.request('POST', BILL_API() + id + '/payments/', values); },
            onSuccess: function () { DRP.toast('Payment recorded.'); page.load(); },
        });
    };

    page = new DRP.DocumentDetail({
        approvalType: 'finance.bill',
        api: BILL_API(), id: id, backUrl: '/finance/bills/', backLabel: 'Bills and expenses',
        eyebrow: function () { return 'Bill'; },
        title: function (doc) { return doc.number; },
        status: billStatusBadge,
        facts: function (doc) {
            return [['Supplier', doc.supplier], ["Supplier's reference", doc.reference], ['Bill date', DRP.fmt.dateOnly(doc.bill_date)],
                    ['Due date', doc.due_date ? DRP.fmt.dateOnly(doc.due_date) : ''], ['Entered by', doc.created_by_name],
                    doc.posted_at ? ['Posted', DRP.fmt.datetime(doc.posted_at) + (doc.posted_by_name ? ' by ' + doc.posted_by_name : '')] : null];
        },
        lineColumns: [
            { label: 'Description', render: function (l) { return l.description; } },
            { label: 'Account', render: function (l) { return l.account_code + ' · ' + l.account_name; } },
            { label: 'Amount', class: 'drp-num', render: function (l) { return DRP.fmt.money(l.amount); } },
            { label: 'Tax', class: 'drp-num', render: function (l) { return Number(l.tax_amount) ? DRP.fmt.money(l.tax_amount) : ''; } },
        ],
        totals: function (doc) {
            const totals = [['Subtotal', DRP.fmt.money(doc.subtotal)], ['Tax', DRP.fmt.money(doc.tax_total)], ['Total', DRP.fmt.money(doc.total)]];
            if (['posted', 'partially_paid', 'paid'].includes(doc.status)) totals.push(['Paid', DRP.fmt.money(doc.paid_amount)], ['Balance due', DRP.fmt.money(doc.balance)]);
            return totals;
        },
        notes: function (doc) { return doc.notes; },
        actions: function (doc) {
            return [
                { label: 'Edit', icon: 'edit', href: '/finance/bill-form/?id=' + doc.id, show: doc.status === 'draft' && DRP.can('finance.bill.manage') },
                { gated: true, label: 'Post bill', icon: 'check', kind: 'primary', show: doc.status === 'draft' && DRP.can('finance.bill.post'), run: post('post'), success: 'Bill posted.',
                  confirm: { title: 'Post ' + doc.number + '?', message: DRP.fmt.money(doc.total) + ' is booked as a cost and as owed to ' + doc.supplier + '. It can no longer be edited.', confirmText: 'Post bill' } },
                { label: 'Record payment', icon: 'wallet', kind: 'primary', show: ['posted', 'partially_paid'].includes(doc.status) && DRP.can('finance.payment.manage'),
                  run: function () { openPaymentForm(doc); return Promise.resolve([false, { cancelled: true }]); } },
                { label: 'Print', icon: 'printer', run: function () { window.print(); return Promise.resolve([false, { cancelled: true }]); } },
                { label: doc.status === 'draft' ? 'Discard draft' : 'Cancel bill', icon: 'x', kind: 'danger', show: ['draft', 'posted'].includes(doc.status) && DRP.can('finance.bill.post'),
                  run: post('cancel'), success: 'Bill cancelled.',
                  confirm: { title: 'Cancel ' + doc.number + '?', message: doc.status === 'draft' ? 'The draft is discarded.' : 'The entry in the books is reversed.', danger: true } },
            ];
        },
        related: [{
            title: 'Payments', show: function (doc) { return doc.status !== 'draft'; },
            load: async function (doc) { return doc.payments.map(function (p) { return Object.assign({ cancelled: doc.status === 'cancelled' }, p); }); },
            columns: [
                { label: 'Date', render: function (p) { return DRP.fmt.dateOnly(p.payment_date); } },
                { label: 'Paid from', render: function (p) { return p.paid_from_name; } },
                { label: 'Reference', render: function (p) { return p.reference; } },
                { label: 'Recorded by', render: function (p) { return p.created_by_name; } },
                { label: 'Amount', class: 'drp-num', render: function (p) { return DRP.fmt.money(p.amount); } },
                { label: '', class: 'text-end', render: function (p) {
                    if (!DRP.can('finance.payment.manage') || p.cancelled) return DRP.el('span');
                    return DRP.el('button', { type: 'button', class: 'btn btn-icon is-danger', 'aria-label': 'Remove payment of ' + DRP.fmt.money(p.amount), title: 'Remove', onClick: function () { removePayment(p); } }, DRP.icon('x'));
                } },
            ],
        }],
    });
}

function BillFormInit(id) {
    new DRP.DocumentFormPage({
        api: BILL_API(), id: id, backUrl: '/finance/bills/',
        detailUrl: function (doc) { return '/finance/bills/' + doc.id + '/'; },
        editable: function (doc) { return doc.status === 'draft'; },
        heading: function (doc) { return doc ? 'Edit ' + doc.number : 'New bill'; },
        subtitle: 'What a supplier is charging you and which accounts it belongs to.',
        prepare: async function () {
            const accounts = await DRP.fetchOptions(DRP.ctx.urls.fin_accounts, { active: 'true' });
            return { accounts: accounts.filter(function (a) { return a.code !== '2000'; }).map(function (a) { return { value: a.id, label: a.code + ' · ' + a.name }; }) };
        },
        header: function () {
            return [
                { name: 'supplier', label: 'Supplier', type: 'text', required: true, maxlength: 200, col: 4 },
                { name: 'reference', label: "Supplier's invoice number", type: 'text', maxlength: 100, col: 3 },
                { name: 'bill_date', label: 'Bill date', type: 'date', required: true, col: 2 },
                { name: 'due_date', label: 'Due date', type: 'date', col: 3, help: 'Empty means due on the bill date.' },
                { name: 'notes', label: 'Notes', type: 'textarea', col: 12, maxlength: 2000 },
            ];
        },
        headerValues: function (doc) {
            return doc ? { supplier: doc.supplier, reference: doc.reference, bill_date: doc.bill_date, due_date: doc.due_date, notes: doc.notes }
                       : { bill_date: new Date().toLocaleDateString('en-CA') };
        },
        lineColumns: function (context) {
            return [
                { name: 'description', label: 'Description', type: 'text', required: true, maxlength: 255, width: '16rem' },
                { name: 'account_id', label: 'Account', type: 'select', options: context.accounts, required: true, width: '16rem', placeholder: 'Choose an account' },
                { name: 'amount', label: 'Amount', type: 'number', step: '0.01', min: '0', required: true, class: 'drp-num', width: '8rem' },
                { name: 'tax_amount', label: 'Tax', type: 'number', step: '0.01', min: '0', class: 'drp-num', width: '7rem' },
            ];
        },
        lines: function (doc) {
            if (!doc) return [{}];
            return doc.lines.map(function (l) { return { description: l.description, account_id: l.account, amount: Number(l.amount), tax_amount: Number(l.tax_amount) || null }; });
        },
        footer: function (rows) {
            let net = 0;
            let tax = 0;
            rows.forEach(function (row) { net += row.get('amount') || 0; tax += row.get('tax_amount') || 0; });
            const line = function (label, value, strong) {
                return DRP.el('div', { class: 'd-flex justify-content-between gap-4' + (strong ? ' fw-semibold border-top pt-2 mt-1' : '') }, [
                    DRP.el('span', { class: strong ? '' : 'text-muted', text: label }), DRP.el('span', { class: 'drp-num', text: DRP.fmt.money(value) })]);
            };
            return DRP.el('div', { style: 'min-width:14rem' }, [line('Subtotal', net), line('Tax', tax), line('Total', net + tax, true)]);
        },
        toPayload: function (header, lines) {
            return { supplier: header.supplier, reference: header.reference, bill_date: header.bill_date, due_date: header.due_date || null, notes: header.notes,
                     lines: lines.map(function (l) { return { description: l.description, account_id: l.account_id, amount: l.amount, tax_amount: l.tax_amount || 0 }; }) };
        },
        buttons: [{ label: 'Save and post', icon: 'check', primary: true, show: function () { return DRP.can('finance.bill.post'); },
                    then: function (saved) { return DRP.request('POST', BILL_API() + saved.id + '/post/', {}); }, notice: 'Bill posted.' }],
    });
}
