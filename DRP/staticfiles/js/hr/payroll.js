const PAY_API = () => DRP.ctx.urls.hr_payroll;
const PAY_METHODS = [{ value: 'bank', label: 'Bank transfer' }, { value: 'cash', label: 'Cash' }, { value: 'cheque', label: 'Cheque' }, { value: 'card', label: 'Card' }, { value: 'other', label: 'Other' }];

function payrollBadge(row) { return DRP.statusBadge(row.status, row.status_label, { draft: null, approved: 'primary', paid: 'success' }); }

function PayrollListInit() {
    const canManage = DRP.can('hr.payroll.manage');
    const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
    const startRun = function () {
        const now = new Date();
        const previous = new Date(now.getFullYear(), now.getMonth() - 1, 1);
        DRP.openForm({
            title: 'Run payroll', submitText: 'Calculate payroll', size: 'md',
            values: { month: previous.getMonth() + 1, year: previous.getFullYear() },
            fields: [
                { name: 'month', label: 'Month', type: 'select', required: true, col: 6, options: MONTHS.map(function (m, i) { return { value: i + 1, label: m }; }) },
                { name: 'year', label: 'Year', type: 'number', required: true, min: '2000', max: '2100', col: 6 },
                { name: 'pay_date', label: 'Pay date', type: 'date', col: 12, help: 'When the money is due to be paid. Optional.' },
            ],
            onSubmit: function (body) { body.month = Number(body.month); if (!body.pay_date) delete body.pay_date; return DRP.request('POST', PAY_API(), body); },
            onSuccess: function (result) { window.location.href = '/hr/payroll/' + result.data.id + '/?notice=' + encodeURIComponent('Payroll calculated from salaries and attendance. Add allowances or deductions, then approve it.'); },
        });
    };
    new DRP.DataTable({
        el: '#payroll-table', url: PAY_API(), searchPlaceholder: 'Search payroll number', defaultOrdering: '-date',
        toolbarActions: canManage ? [DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: startRun }, [DRP.icon('plus'), ' Run payroll'])] : [],
        filters: [{ key: 'status', label: 'All statuses', options: [{ value: 'draft', label: 'Draft' }, { value: 'approved', label: 'Approved' }, { value: 'paid', label: 'Paid' }, { value: 'cancelled', label: 'Cancelled' }] }],
        columns: [
            { key: 'number', label: 'Number', sort: 'number', class: 'text-nowrap', render: function (row) { return DRP.docLink(row.number, '/hr/payroll/' + row.id + '/'); } },
            { key: 'period', label: 'Period', render: function (row) { return row.period_label; } },
            { key: 'employee_count', label: 'People', class: 'drp-num' },
            { key: 'total_gross', label: 'Gross', class: 'drp-num', render: function (row) { return DRP.fmt.money(row.total_gross); } },
            { key: 'total_deductions', label: 'Deductions', class: 'drp-num', render: function (row) { return Number(row.total_deductions) ? DRP.fmt.money(row.total_deductions) : '—'; } },
            { key: 'total_net', label: 'Net pay', class: 'drp-num', render: function (row) { return DRP.fmt.money(row.total_net); } },
            { key: 'status', label: 'Status', render: payrollBadge },
        ],
        empty: { title: 'No payroll runs yet', text: 'Run payroll once a month to work out everyone\'s pay.', actionLabel: canManage ? 'Run payroll' : null, onAction: startRun },
    });
}

function PayrollDetailInit(id) {
    const post = function (action) { return function () { return DRP.request('POST', PAY_API() + id + '/' + action + '/', {}); }; };
    let page = null;

    const adjust = function (line) {
        DRP.openForm({
            title: 'Adjust pay for ' + line.employee_name, submitText: 'Save payslip', size: 'md',
            values: { allowances: Number(line.allowances), other_deductions: Number(line.other_deductions), notes: line.notes },
            fields: [
                { name: 'allowances', label: 'Extra pay', type: 'number', step: '0.01', min: '0', col: 6, help: 'A one-off bonus or allowance added by hand.' },
                { name: 'other_deductions', label: 'Extra deductions', type: 'number', step: '0.01', min: '0', col: 6, help: 'A one-off deduction made by hand. Regular ones are pay components.' },
                { name: 'notes', label: 'Note', type: 'text', maxlength: 255, col: 12 },
            ],
            onSubmit: function (body) {
                return DRP.request('PUT', PAY_API() + id + '/', { lines: [{ id: line.id, allowances: body.allowances || 0, other_deductions: body.other_deductions || 0, notes: body.notes || '' }] });
            },
            onSuccess: function () { DRP.toast('Payslip updated.'); page.load(); },
        });
    };

    const markPaid = function (doc) {
        DRP.openForm({
            title: 'Pay ' + doc.number, submitText: 'Mark as paid', size: 'md',
            values: { payment_date: new Date().toLocaleDateString('en-CA'), method: 'bank' },
            fields: [
                { name: 'payment_date', label: 'Date paid', type: 'date', required: true, col: 6 },
                { name: 'method', label: 'Paid by', type: 'select', options: PAY_METHODS, required: true, col: 6, help: DRP.fmt.money(doc.total_net) + ' net pay to ' + doc.employee_count + ' people.' },
            ],
            onSubmit: function (body) { return DRP.request('POST', PAY_API() + id + '/pay/', body); },
            onSuccess: function () { DRP.toast('Payroll marked as paid.'); page.load(); },
        });
    };

    page = new DRP.DocumentDetail({
        approvalType: 'hr.payroll',
        api: PAY_API(), id: id, backUrl: '/hr/payroll/', backLabel: 'Payroll',
        eyebrow: function () { return 'Payroll'; },
        title: function (doc) { return doc.number; },
        status: payrollBadge,
        facts: function (doc) {
            return [['Period', doc.period_label], ['Working days', String(doc.working_days)], ['People paid', String(doc.employee_count)],
                    ['Pay date', doc.pay_date ? DRP.fmt.dateOnly(doc.pay_date) : ''], ['Prepared by', doc.created_by_name],
                    doc.approved_by_name ? ['Approved by', doc.approved_by_name + ' on ' + DRP.fmt.date(doc.approved_at)] : null,
                    doc.paid_at ? ['Paid', DRP.fmt.date(doc.paid_at) + ' by ' + doc.paid_method] : null];
        },
        lineColumns: [
            { label: 'Employee', render: function (l) {
                return DRP.el('div', {}, [DRP.el('span', { class: 'drp-cell-title', text: l.employee_name }),
                    DRP.el('span', { class: 'drp-cell-sub', text: l.employee_code + (l.designation ? ' · ' + l.designation : '') }),
                    l.items.length ? DRP.el('span', { class: 'drp-cell-sub', text: l.items.map(function (i) { return i.name + ' ' + (i.kind === 'deduction' ? '-' : '+') + DRP.fmt.money(i.amount); }).join(', ') }) : null]);
            } },
            { label: 'Days', class: 'drp-num', render: function (l) { return DRP.fmt.quantity(l.payable_days) + (Number(l.absent_days) ? ' (' + DRP.fmt.quantity(l.absent_days) + ' absent)' : ''); } },
            { label: 'Basic', class: 'drp-num', render: function (l) { return DRP.fmt.money(l.basic_salary); } },
            { label: 'Allowances', class: 'drp-num', render: function (l) { const total = Number(l.earnings_total) + Number(l.allowances); return total ? DRP.fmt.money(total) : ''; } },
            { label: 'Absence', class: 'drp-num', render: function (l) { return Number(l.absence_deduction) ? '-' + DRP.fmt.money(l.absence_deduction) : ''; } },
            { label: 'Tax and deductions', class: 'drp-num', render: function (l) { const total = Number(l.deductions_total) + Number(l.other_deductions); return total ? '-' + DRP.fmt.money(total) : ''; } },
            { label: 'Net pay', class: 'drp-num fw-semibold', render: function (l) { return DRP.fmt.money(l.net_pay); } },
            { label: '', class: 'text-end', render: function (l, doc) {
                return doc.status === 'draft' && DRP.can('hr.payroll.manage')
                    ? DRP.el('button', { type: 'button', class: 'btn btn-icon', 'aria-label': 'Adjust pay for ' + l.employee_name, title: 'Adjust', onClick: function () { adjust(l); } }, DRP.icon('edit')) : DRP.el('span');
            } },
        ],
        totals: function (doc) { return [['Gross pay', DRP.fmt.money(doc.total_gross)], ['Deductions', DRP.fmt.money(doc.total_deductions)], ['Net pay', DRP.fmt.money(doc.total_net)]]; },
        notes: function (doc) { return doc.notes; },
        actions: function (doc) {
            return [
                { gated: true, label: 'Approve payroll', icon: 'check', kind: 'primary', show: doc.status === 'draft' && DRP.can('hr.payroll.approve'), run: post('approve'), success: 'Payroll approved.',
                  confirm: { title: 'Approve ' + doc.number + '?', message: 'Net pay of ' + DRP.fmt.money(doc.total_net) + ' is locked in' + (DRP.hasModule('finance') ? ' and posted to the books' : '') + '. It can no longer be adjusted.', confirmText: 'Approve payroll' } },
                { label: 'Mark as paid', icon: 'wallet', kind: 'primary', show: doc.status === 'approved' && DRP.can('hr.payroll.pay'), run: function () { markPaid(doc); return Promise.resolve([false, { cancelled: true }]); } },
                { label: 'Print payslips', icon: 'printer', run: function () { window.print(); return Promise.resolve([false, { cancelled: true }]); } },
                { label: 'Cancel payroll', icon: 'x', kind: 'danger', show: ['draft', 'approved'].includes(doc.status) && DRP.can('hr.payroll.manage'), run: post('cancel'), success: 'Payroll cancelled.',
                  confirm: { title: 'Cancel ' + doc.number + '?', message: doc.status === 'approved' ? 'The entry in the books is reversed and the month can be run again.' : 'The month can be run again.', danger: true } },
            ];
        },
    });
}
