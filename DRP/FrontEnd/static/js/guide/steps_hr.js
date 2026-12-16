// Guide steps: HR & Workforce. Departments, people, attendance, leave and payroll.
(function (G) {
    const S = G.S;
    const ch = G.change;
    const needEmployee = { ok: function () { return S.s.employees.length > 0; }, text: 'Add an employee first (or load sample data).', go: 'hr-employee' };
    const LEAVE = { Annual: 18, Sick: 10, Unpaid: 0 };
    const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

    function leaveTaken(employee, type) {
        return S.s.leaves.filter(function (l) { return l.employee === employee && l.type === type && l.status === 'Approved'; }).reduce(function (t, l) { return t + l.days; }, 0);
    }
    function monthOptions() {
        const now = new Date();
        return [0, 1, 2].map(function (back) {
            const d = new Date(now.getFullYear(), now.getMonth() - back, 1);
            return { value: d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0'), label: MONTHS[d.getMonth()] + ' ' + d.getFullYear() };
        });
    }
    function monthLabel(key) { const p = key.split('-'); return MONTHS[Number(p[1]) - 1] + ' ' + p[0]; }
    function payTable(run) {
        if (!run) return G.table('Payslips', [], [], 'No payroll yet.');
        return G.table('Payslips for ' + monthLabel(run.month) + ' (' + run.status + ')', [G.col('name', 'Employee'), G.col('basic', 'Basic', 'end'), G.col('absent', 'Days lost', 'end'), G.col('ded', 'Absence', 'end'), G.col('pf', 'PF', 'end'), G.col('pt', 'Tax', 'end'), G.col('net', 'Net pay', 'end')],
            run.lines.map(function (l) { return { name: G.name('employees', l.employee), basic: S.money(l.basic), absent: S.qty(l.absentDays), ded: S.money(l.absentDed), pf: S.money(l.pf), pt: S.money(l.pt), net: S.money(l.net) }; }));
    }

    G.addModule({
        key: 'hr', name: 'HR & Workforce', icon: 'users', order: 50, story: 'People', storyText: 'Pay the team that makes it happen.',
        tagline: 'Keep people records, attendance, leave and payroll in one place.',
        intro: function () { return 'From hiring to payslip. Attendance and approved leave feed payroll, so pay always matches what happened.' + (G.enabled('finance') ? ' Payroll posts to your books when it is paid.' : ' Finance is not part of this plan, so payroll is not posted to any books.'); },
        steps: [
            {
                id: 'hr-dept', title: 'Add a department', short: 'How people are grouped', perm: 'hr.employee.manage', open: { url: '/departments/', label: 'Open Departments' },
                what: 'Departments group people for reporting and approvals. Add the ones your company uses, such as Production, Sales or Accounts.',
                after: ['The department appears in the list and can be chosen on an employee.', 'Nothing else changes.'],
                fields: function () { return [{ name: 'name', label: 'Department', type: 'text', required: true, col: 6, eg: 'Production' }]; },
                action: 'Add department',
                run: function (S2, v) {
                    if (S.s.departments.some(function (d) { return d.name.toLowerCase() === v.name.trim().toLowerCase(); })) throw G.err('A department called "' + v.name.trim() + '" already exists.');
                    const before = S.s.departments.length;
                    S.s.departments.push({ id: S.id('departments'), name: v.name.trim() });
                    return { headline: v.name.trim() + ' added', changes: [ch('Departments', before, before + 1)] };
                },
                records: function () { return G.table('Departments', [G.col('name', 'Department'), G.col('people', 'People', 'end')], S.s.departments.map(function (d) { return { name: d.name, people: S.s.employees.filter(function (e) { return e.department === d.id; }).length }; })); },
            },
            {
                id: 'hr-employee', title: 'Add an employee', short: 'A person on the payroll', perm: 'hr.employee.manage', open: { url: '/hr/employees/', label: 'Open Employees' },
                what: 'An employee record holds who they are, where they work and what they are paid each month. Their pay is what payroll starts from.',
                after: ['The employee gets a code such as E-00001 and appears in the Employees list.', 'They can now be marked in attendance, request leave and appear on payroll.', 'Their monthly pay is used the next time payroll runs.'],
                fields: function () { return [{ name: 'name', label: 'Full name', type: 'text', required: true, col: 5, eg: 'Vikram Patel' }, { name: 'designation', label: 'Designation', type: 'text', col: 4, eg: 'Production Manager' }, { name: 'department', label: 'Department', type: 'select', col: 3, options: S.opts('departments', function (d) { return d.name; }), eg: 'first' }, { name: 'salary', label: 'Monthly pay', type: 'number', required: true, col: 4, eg: 62000 }, { name: 'joined', label: 'Joined on', type: 'date', col: 4, eg: function () { return S.today(-200); } }]; },
                action: 'Add employee',
                run: function (S2, v) {
                    if (!(v.salary > 0)) throw G.err('Monthly pay must be more than zero.');
                    const before = S.s.employees.length;
                    const employee = { id: S.id('employees'), code: S.number('EMP'), name: v.name.trim(), designation: v.designation || '', department: v.department, salary: v.salary, joined: v.joined || S.today() };
                    S.s.employees.push(employee);
                    return { headline: employee.name + ' added as ' + employee.code, changes: [ch('Employees', before, before + 1), ch('Monthly payroll cost', S.s.employees.slice(0, -1).reduce(function (t, e) { return t + e.salary; }, 0), S.s.employees.reduce(function (t, e) { return t + e.salary; }, 0), 'money')] };
                },
                records: function () { return G.table('Employees', [G.col('code', 'Code'), G.col('name', 'Name'), G.col('role', 'Designation'), G.col('dept', 'Department'), G.col('pay', 'Monthly pay', 'end')], S.s.employees.map(function (e) { return { code: e.code, name: e.name, role: e.designation, dept: G.name('departments', e.department), pay: S.money(e.salary) }; })); },
            },
            {
                id: 'hr-attendance', title: 'Mark attendance', short: 'Who was in today', perm: 'hr.attendance.manage', open: { url: '/hr/attendance/', label: 'Open Attendance' }, needs: [needEmployee],
                what: 'Record who was present, absent or on a half day. You can mark everyone present in one go and then fix the exceptions. Absences are what reduce pay at the end of the month.',
                after: ['The day\'s attendance is saved for each person marked.', 'Absent days and half days will be deducted when payroll runs.', 'A day marked again is replaced, never duplicated.'],
                fields: function () { return [{ name: 'date', label: 'Date', type: 'date', required: true, col: 4, eg: function () { return S.today(); } }, { name: 'who', label: 'Who', type: 'select', required: true, col: 5, options: [{ value: 'all', label: 'Everyone' }].concat(S.opts('employees', function (e) { return e.name; })), eg: 'all' }, { name: 'status', label: 'Status', type: 'select', required: true, col: 3, options: [{ value: 'Present', label: 'Present' }, { value: 'Absent', label: 'Absent' }, { value: 'Half day', label: 'Half day' }], eg: 'Present' }]; },
                action: 'Save attendance',
                run: function (S2, v) {
                    if (v.date > S.today()) throw G.err('You cannot mark attendance for a day that has not happened yet.');
                    const people = v.who === 'all' ? S.s.employees : [S.find('employees', v.who)];
                    people.forEach(function (e) {
                        const existing = S.s.attendance.find(function (a) { return a.employee === e.id && a.date === v.date; });
                        if (existing) existing.status = v.status; else S.s.attendance.push({ id: S.id('attendance'), employee: e.id, date: v.date, status: v.status });
                    });
                    const day = S.s.attendance.filter(function (a) { return a.date === v.date; });
                    return { headline: people.length + (people.length === 1 ? ' person' : ' people') + ' marked ' + v.status.toLowerCase() + ' on ' + S.date(v.date), changes: [ch('Present on ' + S.date(v.date), 0, day.filter(function (a) { return a.status === 'Present'; }).length), ch('Absent', 0, day.filter(function (a) { return a.status === 'Absent'; }).length), ch('Half day', 0, day.filter(function (a) { return a.status === 'Half day'; }).length)] };
                },
                records: function () { return G.table('Attendance, latest first', [G.col('date', 'Date'), G.col('name', 'Employee'), G.col('status', 'Status')], S.s.attendance.slice().reverse().map(function (a) { return { date: S.date(a.date), name: G.name('employees', a.employee), status: G.badge(a.status, a.status === 'Present' ? 'success' : a.status === 'Absent' ? 'danger' : 'warning') }; }), 'Nobody has been marked yet.', 10); },
            },
            {
                id: 'hr-leave', title: 'Ask for leave', short: 'A leave request', perm: 'hr.leave.manage', open: { url: '/hr/leave/', label: 'Open Leave requests' }, needs: [needEmployee],
                what: 'An employee asks for days off. The system counts only working days (Monday to Friday) and shows how much leave they would have left. The request waits for a manager.',
                after: ['A request is created with the number of working days, in the status Waiting.', 'It appears for the approver and counts towards their "leave waiting for a decision" alert.', 'Attendance and balances do not change until it is approved.'],
                fields: function () { return [{ name: 'employee', label: 'Employee', type: 'select', required: true, col: 4, options: S.opts('employees', function (e) { return e.name; }), eg: 'first' }, { name: 'type', label: 'Type', type: 'select', required: true, col: 2, options: Object.keys(LEAVE).map(function (k) { return { value: k, label: k }; }), eg: 'Annual' }, { name: 'from', label: 'From', type: 'date', required: true, col: 3, eg: function () { return S.today(3); } }, { name: 'to', label: 'To', type: 'date', required: true, col: 3, eg: function () { return S.today(5); } }, { name: 'reason', label: 'Reason', type: 'text', col: 12, eg: 'Family function' }]; },
                action: 'Send the request',
                run: function (S2, v) {
                    if (v.to < v.from) throw G.err('The last day cannot be before the first day.');
                    const days = G.workingDays(v.from, v.to);
                    if (!days) throw G.err('Those dates are all weekend, so there is no working day to take off.');
                    const left = LEAVE[v.type] - leaveTaken(v.employee, v.type);
                    if (v.type !== 'Unpaid' && days > left) throw G.err(G.name('employees', v.employee) + ' only has ' + S.qty(left) + ' days of ' + v.type.toLowerCase() + ' leave left, and this asks for ' + days + '.');
                    S.s.leaves.push({ id: S.id('leaves'), employee: v.employee, type: v.type, from: v.from, to: v.to, days: days, reason: v.reason || '', status: 'Waiting' });
                    return { headline: days + ' working day' + (days === 1 ? '' : 's') + ' of ' + v.type.toLowerCase() + ' leave requested', changes: [ch('Status', 'New', 'Waiting'), v.type === 'Unpaid' ? 'Unpaid leave will be deducted from pay.' : ch(v.type + ' leave left if approved', left, left - days, 'qty', 'days')] };
                },
                records: function () { return G.table('Leave requests', [G.col('name', 'Employee'), G.col('type', 'Type'), G.col('dates', 'Dates'), G.col('days', 'Days', 'end'), G.col('status', 'Status')], S.s.leaves.slice().reverse().map(function (l) { return { name: G.name('employees', l.employee), type: l.type, dates: S.date(l.from) + ' to ' + S.date(l.to), days: l.days, status: G.badge(l.status, l.status === 'Approved' ? 'success' : l.status === 'Rejected' ? 'danger' : 'warning') }; })); },
            },
            {
                id: 'hr-decide', title: 'Approve or reject the leave', short: 'The manager decides', perm: 'hr.leave.approve', open: { url: '/hr/leave/', label: 'Open Leave requests' },
                needs: [{ ok: function () { return S.s.leaves.some(function (l) { return l.status === 'Waiting'; }); }, text: 'There is no leave request waiting.', go: 'hr-leave' }],
                what: 'The manager approves or rejects. Approved leave is written into attendance for each working day, so payroll does not treat those days as absences (unless it is unpaid leave).',
                after: ['The request becomes Approved or Rejected and the employee is told.', 'Approved days appear in attendance as leave, and the leave balance falls.', 'Unpaid leave is deducted from that month\'s pay.'],
                fields: function () { return [{ name: 'leave', label: 'Request', type: 'select', required: true, col: 7, options: S.opts('leaves', function (l) { return G.name('employees', l.employee) + ' · ' + l.type + ' · ' + l.days + ' days from ' + S.date(l.from); }, function (l) { return l.status === 'Waiting'; }), eg: 'first' }, { name: 'decision', label: 'Decision', type: 'select', required: true, col: 5, options: [{ value: 'Approved', label: 'Approve' }, { value: 'Rejected', label: 'Reject' }], eg: 'Approved' }]; },
                action: 'Record the decision',
                run: function (S2, v) {
                    const leave = S.find('leaves', v.leave);
                    const before = LEAVE[leave.type] - leaveTaken(leave.employee, leave.type);
                    leave.status = v.decision;
                    if (v.decision === 'Approved') {
                        const cursor = new Date(leave.from + 'T12:00:00');
                        const end = new Date(leave.to + 'T12:00:00');
                        while (cursor <= end) {
                            const day = cursor.getDay();
                            if (day !== 0 && day !== 6) {
                                const iso = cursor.getFullYear() + '-' + String(cursor.getMonth() + 1).padStart(2, '0') + '-' + String(cursor.getDate()).padStart(2, '0');
                                const status = leave.type === 'Unpaid' ? 'Unpaid leave' : 'Leave';
                                const existing = S.s.attendance.find(function (a) { return a.employee === leave.employee && a.date === iso; });
                                if (existing) existing.status = status; else S.s.attendance.push({ id: S.id('attendance'), employee: leave.employee, date: iso, status: status });
                            }
                            cursor.setDate(cursor.getDate() + 1);
                        }
                    }
                    return { headline: G.name('employees', leave.employee) + '\'s leave ' + v.decision.toLowerCase(), changes: [ch('Status', 'Waiting', v.decision)].concat(v.decision === 'Approved' && leave.type !== 'Unpaid' ? [ch(leave.type + ' leave left', before, before - leave.days, 'qty', 'days'), leave.days + ' day(s) written into attendance as leave.'] : v.decision === 'Approved' ? [leave.days + ' day(s) marked as unpaid leave in attendance. They will be deducted from pay.'] : []) };
                },
                records: function () { return G.table('Leave requests', [G.col('name', 'Employee'), G.col('type', 'Type'), G.col('days', 'Days', 'end'), G.col('status', 'Status')], S.s.leaves.slice().reverse().map(function (l) { return { name: G.name('employees', l.employee), type: l.type, days: l.days, status: G.badge(l.status, l.status === 'Approved' ? 'success' : l.status === 'Rejected' ? 'danger' : 'warning') }; })); },
            },
            {
                id: 'hr-payroll', title: 'Run payroll', short: 'Work out everyone\'s pay', perm: 'hr.payroll.manage', open: { url: '/hr/payroll/', label: 'Open Payroll' }, needs: [needEmployee],
                what: 'Payroll takes each person\'s monthly pay, deducts days they were absent (and half of half days), then provident fund and professional tax, and shows the net pay. Nothing is paid yet: it is a draft you can check.',
                after: ['A payroll run is created as a draft with one payslip per employee.', 'Absent, half and unpaid days are deducted in proportion to the month\'s working days.', 'You see the total the company will pay out and the total it will hold back.'],
                fields: function () { return [{ name: 'month', label: 'Month', type: 'select', required: true, col: 5, options: monthOptions(), eg: 'first' }]; },
                action: 'Work out payroll',
                run: function (S2, v) {
                    if (S.s.payroll.some(function (p) { return p.month === v.month; })) throw G.err('Payroll for ' + monthLabel(v.month) + ' already exists. Pay it in the next step.');
                    const p = v.month.split('-');
                    const first = v.month + '-01';
                    const lastDay = String(new Date(Number(p[0]), Number(p[1]), 0).getDate()).padStart(2, '0');
                    const workDays = G.workingDays(first, v.month + '-' + lastDay) || 1;
                    const lines = S.s.employees.map(function (e) {
                        const rows = S.s.attendance.filter(function (a) { return a.employee === e.id && a.date >= first && a.date <= v.month + '-' + lastDay; });
                        const absent = rows.filter(function (a) { return a.status === 'Absent' || a.status === 'Unpaid leave'; }).length + rows.filter(function (a) { return a.status === 'Half day'; }).length * 0.5;
                        const ded = Math.round(e.salary / workDays * absent * 100) / 100;
                        const pf = Math.round((e.salary - ded) * 0.06 * 100) / 100;
                        const pt = e.salary > 12000 ? 200 : 0;
                        return { employee: e.id, basic: e.salary, absentDays: absent, absentDed: ded, pf: pf, pt: pt, net: Math.round((e.salary - ded - pf - pt) * 100) / 100 };
                    });
                    const run = { id: S.id('payroll'), no: S.number('PAY'), month: v.month, lines: lines, status: 'Draft' };
                    S.s.payroll.push(run);
                    const sum = function (k) { return lines.reduce(function (t, l) { return t + l[k]; }, 0); };
                    return { headline: run.no + ' worked out for ' + monthLabel(v.month), changes: [ch('Gross pay', 0, sum('basic'), 'money'), ch('Taken off for absence', 0, sum('absentDed'), 'money'), ch('Held back for PF and tax', 0, sum('pf') + sum('pt'), 'money'), ch('Net pay to employees', 0, sum('net'), 'money')], notes: ['Attendance you did not mark counts as present. Only marked absences, half days and unpaid leave reduce pay.'] };
                },
                records: function () { return payTable(S.s.payroll[S.s.payroll.length - 1]); },
            },
            {
                id: 'hr-pay', title: 'Approve and pay', short: 'Money leaves, books updated', perm: 'hr.payroll.approve', open: { url: '/hr/payroll/', label: 'Open Payroll' },
                needs: [{ ok: function () { return S.s.payroll.some(function (r) { return r.status === 'Draft'; }); }, text: 'There is no draft payroll to pay.', go: 'hr-payroll' }],
                what: 'After checking the payslips, approve and pay the run. It is then locked, so nobody can change a payslip after the money has gone.',
                after: function () { return ['The payroll run becomes Paid and can no longer be edited.', G.enabled('finance') ? 'Your books record salaries as an expense, the holdbacks as a liability, and the bank payment.' : 'Finance is not part of this plan, so nothing is posted to any books.', 'Each employee\'s payslip is ready to print.']; },
                fields: function () { return [{ name: 'run', label: 'Payroll run', type: 'select', required: true, col: 6, options: S.opts('payroll', function (r) { return r.no + ' · ' + monthLabel(r.month); }, function (r) { return r.status === 'Draft'; }), eg: 'first' }, { name: 'method', label: 'Paid from', type: 'select', required: true, col: 3, options: [{ value: '1010', label: 'Bank' }, { value: '1000', label: 'Cash' }], eg: '1010' }]; },
                action: 'Approve and pay',
                run: function (S2, v) {
                    const run = S.find('payroll', v.run);
                    const gross = run.lines.reduce(function (t, l) { return t + l.basic - l.absentDed; }, 0);
                    const hold = run.lines.reduce(function (t, l) { return t + l.pf + l.pt; }, 0);
                    const net = run.lines.reduce(function (t, l) { return t + l.net; }, 0);
                    run.status = 'Paid';
                    const a = S.post('Payroll ' + run.no + ' approved', [['6100', gross, 0], ['2200', 0, net], ['2210', 0, hold]], 'HR');
                    const b = S.post('Payroll ' + run.no + ' paid', [['2200', net, 0], [v.method, 0, net]], 'HR');
                    return { headline: run.no + ' paid: ' + S.money(net) + ' to ' + run.lines.length + ' people', changes: [ch('Payroll status', 'Draft', 'Paid'), ch('Salaries expense', 0, gross, 'money'), ch('Paid out', 0, net, 'money')], notes: [S.postText(a), b ? null : null] };
                },
                records: function () { return payTable(S.s.payroll[S.s.payroll.length - 1]); },
            },
        ],
    });
})(window.DRPGuide);
