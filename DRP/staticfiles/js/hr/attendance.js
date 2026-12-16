const ATT_STATUSES = [{ value: '', label: 'Not recorded' }, { value: 'auto', label: 'Auto from times' }, { value: 'present', label: 'Present' }, { value: 'half_day', label: 'Half day' }, { value: 'absent', label: 'Absent' }];
let attendanceRows = [];

function attView(show) {
    document.getElementById('att-error').classList.toggle('d-none', !show);
}

async function AttendanceInit() {
    const dateInputEl = document.getElementById('att-date');
    dateInputEl.value = new Date().toLocaleDateString('en-CA');
    dateInputEl.max = dateInputEl.value;
    dateInputEl.addEventListener('change', loadSheet);
    const canManage = DRP.can('hr.attendance.manage');
    document.getElementById('att-save').classList.toggle('d-none', !canManage);
    document.getElementById('att-all-present').classList.toggle('d-none', !canManage);
    document.getElementById('att-save').addEventListener('click', saveSheet);
    document.getElementById('att-all-present').addEventListener('click', function () {
        attendanceRows.forEach(function (row) { if (!row.on_leave && !row.statusEl.value) { row.statusEl.value = 'present'; } });
    });
    loadSheet();
}

async function loadSheet() {
    attView(false);
    const day = document.getElementById('att-date').value;
    const [ok, result] = await DRP.request('GET', DRP.url(DRP.ctx.urls.hr_attendance, { date: day }));
    const body = document.getElementById('att-body');
    if (!ok) { const box = document.getElementById('att-error'); box.textContent = DRP.errorText(result); attView(true); body.replaceChildren(); return; }
    const sheet = result.data;
    const banner = document.getElementById('att-banner');
    const rules = sheet.rules;
    const note = sheet.holiday ? sheet.holiday + ' is a holiday.' : (sheet.weekend ? 'This is a weekly off day.' : '');
    const rule = rules.half_day_enabled ? 'Half day: arriving after ' + rules.half_day_after.slice(0, 5) + ' or leaving before it.' : 'Half days are switched off in settings.';
    banner.textContent = [note, 'Hours ' + rules.work_start.slice(0, 5) + ' to ' + rules.work_end.slice(0, 5) + '. ' + rule + ' "Auto from times" applies it.'].filter(Boolean).join(' ');
    banner.classList.remove('d-none');

    const canManage = DRP.can('hr.attendance.manage');
    attendanceRows = sheet.rows.map(function (row) {
        const statusEl = DRP.el('select', { class: 'form-select form-select-sm', 'aria-label': 'Status for ' + row.name, disabled: !canManage || row.on_leave },
            ATT_STATUSES.map(function (s) { return DRP.el('option', { value: s.value, text: s.label }); }));
        statusEl.value = row.on_leave ? '' : (row.status || '');
        const inEl = DRP.el('input', { type: 'time', class: 'form-control form-control-sm', 'aria-label': 'Check-in for ' + row.name, value: row.check_in ? row.check_in.slice(0, 5) : '', disabled: !canManage || row.on_leave });
        const outEl = DRP.el('input', { type: 'time', class: 'form-control form-control-sm', 'aria-label': 'Check-out for ' + row.name, value: row.check_out ? row.check_out.slice(0, 5) : '', disabled: !canManage || row.on_leave });
        const notesEl = DRP.el('input', { type: 'text', class: 'form-control form-control-sm', maxlength: 255, 'aria-label': 'Notes for ' + row.name, value: row.on_leave ? '' : row.notes, disabled: !canManage || row.on_leave });
        return Object.assign({}, row, { statusEl: statusEl, inEl: inEl, outEl: outEl, notesEl: notesEl });
    });
    body.replaceChildren(...(attendanceRows.length ? attendanceRows.map(function (row) {
        return DRP.el('tr', {}, [
            DRP.el('td', {}, DRP.el('div', {}, [DRP.el('span', { class: 'drp-cell-title' }, [row.name, ' ', row.is_late ? DRP.badge('Late', 'warning') : null]), DRP.el('span', { class: 'drp-cell-sub', text: row.code + (row.department ? ' · ' + row.department : '') })])),
            DRP.el('td', { style: 'min-width:10rem' }, row.on_leave ? DRP.badge('On approved leave', 'primary') : row.statusEl),
            DRP.el('td', { style: 'width:8rem' }, row.inEl), DRP.el('td', { style: 'width:8rem' }, row.outEl), DRP.el('td', {}, row.notesEl),
        ]);
    }) : [DRP.el('tr', {}, DRP.el('td', { colspan: '5', class: 'text-center text-muted py-4', text: 'Nobody is on the payroll on this day.' }))]));
}

async function saveSheet() {
    attView(false);
    const day = document.getElementById('att-date').value;
    const entries = attendanceRows.filter(function (row) { return !row.on_leave; }).map(function (row) {
        return { employee_id: row.employee, status: row.statusEl.value || null, check_in: row.inEl.value || null, check_out: row.outEl.value || null, notes: row.notesEl.value };
    });
    const button = document.getElementById('att-save');
    button.disabled = true;
    const [ok, result] = await DRP.request('POST', DRP.ctx.urls.hr_attendance, { date: day, entries: entries });
    button.disabled = false;
    if (ok) { DRP.toast('Attendance saved.'); loadSheet(); } else { const box = document.getElementById('att-error'); box.textContent = DRP.errorText(result); attView(true); }
}

// ---- Monthly summary -------------------------------------------------------------------
function AttendanceSummaryInit() {
    const now = new Date();
    const monthEl = DRP.el('input', { type: 'month', class: 'form-control', id: 'sum-month', value: now.getFullYear() + '-' + String(now.getMonth() + 1).padStart(2, '0') });
    const bar = document.getElementById('report-filter-fields');
    bar.replaceChildren(DRP.el('label', { class: 'd-flex flex-column gap-1' }, [DRP.el('span', { class: 'small fw-semibold', text: 'Month' }), monthEl]),
        DRP.el('button', { type: 'submit', class: 'btn btn-primary' }, 'Show'),
        DRP.el('button', { type: 'button', class: 'btn btn-outline-secondary', onClick: function () { window.print(); } }, [DRP.icon('printer'), ' Print']));
    const run = async function () {
        const [year, month] = monthEl.value.split('-');
        const root = document.getElementById('report-root');
        const error = document.getElementById('report-error');
        error.classList.add('d-none');
        const [ok, result] = await DRP.request('GET', DRP.url(DRP.ctx.urls.hr_attendance_summary, { year: year, month: Number(month) }));
        if (!ok) { error.textContent = DRP.errorText(result); error.classList.remove('d-none'); root.replaceChildren(); return; }
        const data = result.data;
        const cell = function (value) { return DRP.el('td', { class: 'drp-num', text: value ? String(value) : '—' }); };
        root.replaceChildren(DRP.el('div', { class: 'card' }, [
            DRP.el('div', { class: 'card-header', text: data.working_days + ' working days in the month' }),
            DRP.el('div', { class: 'drp-table-wrap' }, DRP.el('table', { class: 'table align-middle mb-0' }, [
                DRP.el('thead', {}, DRP.el('tr', {}, [DRP.el('th', { scope: 'col', text: 'Employee' }), DRP.el('th', { scope: 'col', text: 'Department' }),
                    ...['Present', 'Half days', 'Late', 'Absent', 'On leave', 'Not recorded'].map(function (h) { return DRP.el('th', { scope: 'col', class: 'drp-num', text: h }); })])),
                DRP.el('tbody', {}, data.rows.map(function (r) {
                    const unrecorded = Math.max(data.working_days - r.present - r.half_day - r.absent - r.leave, 0);
                    return DRP.el('tr', {}, [DRP.el('td', {}, DRP.el('div', {}, [DRP.el('span', { class: 'drp-cell-title', text: r.name }), DRP.el('span', { class: 'drp-cell-sub font-monospace', text: r.code })])),
                        DRP.el('td', { text: r.department || '—' }), cell(r.present), cell(r.half_day), cell(r.late), cell(r.absent), cell(r.leave), cell(unrecorded)]);
                })),
            ])),
        ]));
    };
    document.getElementById('report-filters').addEventListener('submit', function (event) { event.preventDefault(); run(); });
    run();
}
