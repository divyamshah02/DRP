const LV_API = () => DRP.ctx.urls.hr_leave;
const LEAVE_BADGES = { pending: 'warning', approved: 'success', rejected: 'danger', cancelled: null };
let leaveTable = null;

function leaveBadge(row) { return DRP.badge(row.status_label, LEAVE_BADGES[row.status]); }

// A leave request form. `employee` fixes who it is for; otherwise the person is chosen, or is the signed-in user's own record.
async function openLeaveForm(employee, onDone) {
    const types = await DRP.optionsFrom(DRP.ctx.urls.hr_leave_types, { active: 'true' });
    let employees = [];
    let own = null;
    if (!employee) {
        if (DRP.can('hr.employee.view') || DRP.can('hr.attendance.view') || DRP.can('hr.leave.approve')) {
            employees = await DRP.optionsFrom(DRP.ctx.urls.hr_employees, { active: 'true' }, function (e) { return e.full_name + ' · ' + e.code; });
        } else {
            const [ok, result] = await DRP.request('GET', DRP.ctx.urls.hr_employees + 'me/');
            if (!ok) { DRP.toast(DRP.errorText(result), 'danger'); return; }
            own = result.data;
        }
    }
    DRP.openForm({
        title: 'Request leave' + (employee ? ' for ' + employee.full_name : ''), submitText: 'Send request', size: 'md',
        values: { start_date: new Date().toLocaleDateString('en-CA') },
        fields: [
            { name: 'employee_id', label: 'Employee', type: 'select', options: employees, required: true, col: 12, hidden: Boolean(employee || own) },
            { name: 'leave_type_id', label: 'Leave type', type: 'select', options: types, required: true, col: 12 },
            { name: 'start_date', label: 'First day', type: 'date', required: true, col: 6 },
            { name: 'end_date', label: 'Last day', type: 'date', col: 6, help: 'Leave empty for a single day.' },
            { name: 'reason', label: 'Reason', type: 'text', maxlength: 255, col: 12 },
        ],
        onSubmit: function (body) {
            if (employee) body.employee_id = employee.id;
            if (own) body.employee_id = own.id;
            if (!body.end_date) delete body.end_date;
            return DRP.request('POST', LV_API(), body);
        },
        onSuccess: function () { DRP.toast('Leave requested.'); if (onDone) onDone(); else if (leaveTable) leaveTable.reload(); else if (typeof afterEmployeeChange === 'function') afterEmployeeChange(); },
    });
}

function decideLeave(row, approve) {
    DRP.openForm({
        title: (approve ? 'Approve ' : 'Reject ') + row.number, submitText: approve ? 'Approve leave' : 'Reject leave', size: 'md',
        fields: [{ name: 'note', label: 'Note for ' + row.employee_name, type: 'text', maxlength: 255, col: 12, help: row.days + ' working day(s), ' + DRP.fmt.dateOnly(row.start_date) + ' to ' + DRP.fmt.dateOnly(row.end_date) + '.' }],
        onSubmit: function (body) { return DRP.request('POST', LV_API() + row.id + '/' + (approve ? 'approve' : 'reject') + '/', body); },
        onSuccess: function () { DRP.toast(approve ? 'Leave approved.' : 'Leave rejected.'); leaveTable.reload(); },
    });
}

async function cancelLeave(row) {
    const confirmed = await DRP.confirm({ title: 'Cancel ' + row.number + '?', message: row.status === 'approved' ? 'The days go back to normal working days.' : 'The request is withdrawn.', confirmText: 'Cancel request', danger: true });
    if (!confirmed) return;
    const [ok, result] = await DRP.request('POST', LV_API() + row.id + '/cancel/', {});
    if (ok) { DRP.toast('Request cancelled.'); leaveTable.reload(); } else { DRP.toast(DRP.errorText(result), 'danger'); }
}

function LeaveListInit() {
    const canRequest = DRP.can('hr.leave.manage');
    const canApprove = DRP.can('hr.leave.approve');
    const statusFromLink = new URLSearchParams(window.location.search).get('status');
    leaveTable = new DRP.DataTable({
        el: '#leave-table',
        url: LV_API(),
        searchPlaceholder: 'Search number, person or reason',
        defaultOrdering: '-date',
        toolbarActions: canRequest ? [DRP.el('button', { type: 'button', class: 'btn btn-primary', onClick: function () { openLeaveForm(null); } }, [DRP.icon('plus'), ' Request leave'])] : [],
        filters: [
            { key: 'status', label: 'All statuses', value: statusFromLink || '', options: [{ value: 'pending', label: 'Pending' }, { value: 'approved', label: 'Approved' }, { value: 'rejected', label: 'Rejected' }, { value: 'cancelled', label: 'Cancelled' }] },
            { key: 'type', label: 'All leave types', options: function () { return DRP.optionsFrom(DRP.ctx.urls.hr_leave_types, {}); } },
            { key: 'date_from', label: 'From', type: 'date' },
            { key: 'date_to', label: 'To', type: 'date' },
        ],
        columns: [
            { key: 'number', label: 'Request', sort: 'number', class: 'font-monospace text-nowrap', render: function (row) { return row.number; } },
            { key: 'employee_name', label: 'Employee', render: function (row) {
                return DRP.can('hr.employee.view') ? DRP.el('a', { class: 'drp-cell-title', href: '/hr/employees/' + row.employee + '/', text: row.employee_name }) : row.employee_name;
            } },
            { key: 'leave_type_name', label: 'Type' },
            { key: 'start_date', label: 'Dates', sort: 'date', class: 'text-nowrap', render: function (row) { return DRP.fmt.dateOnly(row.start_date) + (row.end_date !== row.start_date ? ' to ' + DRP.fmt.dateOnly(row.end_date) : ''); } },
            { key: 'days', label: 'Days', class: 'drp-num', render: function (row) { return DRP.fmt.quantity(row.days); } },
            { key: 'reason', label: 'Reason', render: function (row) { return row.reason || '—'; } },
            { key: 'status', label: 'Status', render: function (row) { return leaveBadge(row); } },
        ],
        actions: function (row) {
            return [
                { label: 'Approve', icon: 'check-circle', hidden: !canApprove || row.status !== 'pending', onClick: function () { decideLeave(row, true); } },
                { label: 'Reject', icon: 'ban', danger: true, hidden: !canApprove || row.status !== 'pending', onClick: function () { decideLeave(row, false); } },
                { label: 'Cancel request', icon: 'x', danger: true, hidden: !canRequest || !['pending', 'approved'].includes(row.status), onClick: cancelLeave },
            ];
        },
        empty: { title: 'No leave requests', text: 'Requests appear here for approval.', actionLabel: canRequest ? 'Request leave' : null, onAction: function () { openLeaveForm(null); } },
    });
}
