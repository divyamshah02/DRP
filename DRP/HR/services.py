"""Business rules for people: leave, attendance and payroll. Views only validate the shape of a
request and call these functions.

  Leave request : pending -> approved | rejected                  (or cancelled)
                  Approving marks the working days as leave in the attendance sheet.
  Payroll run   : draft -> approved -> paid                        (or cancelled before it is paid)
                  A run is worked out from salaries and attendance; approving it posts it to Finance.

Working days are every day except the company's weekly off days and holidays (both set in HR settings).
"""
import calendar
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from AccessControl.constants import SCOPE_ORGANIZATION
from AccessControl.services import get_scope
from Organization.numbering import next_number
from utils import approvals
from utils import events
from utils.doc_services import ZERO, money as _money, require_status as _require_status, set_fields as _set_fields
from utils.exceptions import ServiceError

from .models import (
    Asset, AssetCategory, AssetMovement, Attendance, EmergencyContact, Employee, EmployeeComponent, EmployeeDocument, Holiday,
    HRSettings, IdentityType, LeaveRequest, LeaveType, PayrollItem, PayrollLine, PayrollRun, SalaryComponent,
)

HALF = Decimal('0.5')


def next_employee_code(organization):
    return next_number(organization, 'hr.employee', 'E', yearly=False)


def get_settings(organization):
    """The company's HR rules, created with sensible defaults the first time they are needed."""
    found = HRSettings.objects.filter(organization=organization).first()
    if found is None:
        found = HRSettings.objects.create(organization=organization, weekly_off_days=[5, 6])
    return found


def payroll_pool(organization):
    """Everyone who has ever been on the payroll and whose exit, if any, has a date."""
    return Employee.objects.filter(organization=organization).filter(Q(active=True) | Q(end_date__isnull=False))


# ---------------------------------------------------------------------------
# Working days
# ---------------------------------------------------------------------------
def holiday_dates(organization, start, end):
    return set(Holiday.objects.filter(organization=organization, active=True, holiday_date__range=(start, end))
               .values_list('holiday_date', flat=True))


def working_dates(organization, start, end):
    """The days between two dates (inclusive) on which people are expected to work."""
    if end < start:
        return []
    holidays = holiday_dates(organization, start, end)
    weekly_off = set(get_settings(organization).weekly_off_days or [])
    days, day = [], start
    while day <= end:
        if day.weekday() not in weekly_off and day not in holidays:
            days.append(day)
        day += timedelta(days=1)
    return days


# ---------------------------------------------------------------------------
# Leave
# ---------------------------------------------------------------------------
def leave_used(employee, leave_type, year, *, exclude=None):
    requests = LeaveRequest.objects.filter(employee=employee, leave_type=leave_type, start_date__year=year,
                                           status__in=(LeaveRequest.PENDING, LeaveRequest.APPROVED))
    if exclude is not None:
        requests = requests.exclude(pk=exclude.pk)
    return requests.aggregate(total=Sum('days'))['total'] or ZERO


def leave_balances(employee, year):
    """Allowance, used and remaining days for every active leave type. Remaining is None when unlimited."""
    rows = []
    for leave_type in LeaveType.objects.filter(organization=employee.organization, active=True):
        used = leave_used(employee, leave_type, year)
        unlimited = leave_type.annual_days <= 0
        rows.append({'leave_type': leave_type.pk, 'name': leave_type.name, 'paid': leave_type.paid,
                     'allowance': None if unlimited else leave_type.annual_days, 'used': used,
                     'remaining': None if unlimited else leave_type.annual_days - used})
    return rows


def _employee(organization, employee_id):
    employee = Employee.objects.filter(organization=organization, pk=employee_id, active=True).first()
    if employee is None:
        raise ServiceError('Employee not found.', 404)
    return employee


@transaction.atomic
def create_leave(organization, user, data):
    employee = _employee(organization, data.get('employee_id'))
    leave_type = LeaveType.objects.filter(organization=organization, pk=data.get('leave_type_id'), active=True).first()
    if leave_type is None:
        raise ServiceError('Leave type not found.', 404)
    if get_scope(user, 'hr.leave.manage') != SCOPE_ORGANIZATION and employee.user_id != user.pk:
        raise ServiceError('You can only request leave for yourself.', 403)

    start, end = data.get('start_date'), data.get('end_date') or data.get('start_date')
    if start is None:
        raise ServiceError('Choose the first day of leave.')
    if end < start:
        raise ServiceError('The last day cannot be before the first.')
    if start.year != end.year:
        raise ServiceError('Request leave within one calendar year. Split it at the new year.')
    days = Decimal(len(working_dates(organization, start, end)))
    if days <= 0:
        raise ServiceError('That period has no working days.')
    if LeaveRequest.objects.filter(employee=employee, status__in=(LeaveRequest.PENDING, LeaveRequest.APPROVED),
                                   start_date__lte=end, end_date__gte=start).exists():
        raise ServiceError(f'{employee.full_name} already has leave that overlaps these dates.')
    if leave_type.annual_days > 0:
        remaining = leave_type.annual_days - leave_used(employee, leave_type, start.year)
        if days > remaining:
            raise ServiceError(f'{employee.full_name} has {remaining} day(s) of {leave_type.name} left in {start.year}.')

    leave = LeaveRequest.objects.create(
        organization=organization, number=next_number(organization, 'hr.leave', 'LV', start), status=LeaveRequest.PENDING,
        created_by=user, employee=employee, leave_type=leave_type, start_date=start, end_date=end, days=days,
        reason=(data.get('reason') or '')[:255], notes=data.get('notes', ''))
    if not get_settings(organization).leave_needs_approval and not approvals.requires_approval('hr.leave', leave):
        leave = approve_leave(leave, user, 'Approved automatically', auto=True)
    events.emit('hr.leave_requested', leave=leave, user=user)
    return leave


def update_leave(request_obj, user, data):
    raise ServiceError('Leave requests cannot be edited. Cancel it and request again.')


@transaction.atomic
def approve_leave(leave, user, note='', auto=False):
    leave = LeaveRequest.objects.select_for_update().get(pk=leave.pk)
    _require_status(leave, (LeaveRequest.PENDING,), 'approved')
    if not auto:
        approvals.gate('hr.leave', leave, user)
    if not auto and leave.employee.user_id and leave.employee.user_id == user.pk and not user.is_superuser:
        raise ServiceError('You cannot approve your own leave.', 403)
    if leave.leave_type.annual_days > 0:
        remaining = leave.leave_type.annual_days - leave_used(leave.employee, leave.leave_type, leave.start_date.year, exclude=leave)
        if leave.days > remaining:
            raise ServiceError(f'Only {remaining} day(s) of {leave.leave_type.name} are left.')
    for day in working_dates(leave.organization, leave.start_date, leave.end_date):
        Attendance.objects.update_or_create(
            employee=leave.employee, work_date=day,
            defaults={'organization': leave.organization, 'status': Attendance.LEAVE, 'leave_request': leave,
                      'check_in': None, 'check_out': None, 'notes': leave.leave_type.name})
    leave.status, leave.decided_by, leave.decided_at, leave.decision_note = LeaveRequest.APPROVED, user, timezone.now(), (note or '')[:255]
    leave.save()
    events.emit('hr.leave_decided', leave=leave, user=user)
    return leave


@transaction.atomic
def reject_leave(leave, user, note=''):
    leave = LeaveRequest.objects.select_for_update().get(pk=leave.pk)
    _require_status(leave, (LeaveRequest.PENDING,), 'rejected')
    leave.status, leave.decided_by, leave.decided_at, leave.decision_note = LeaveRequest.REJECTED, user, timezone.now(), (note or '')[:255]
    leave.save()
    events.emit('hr.leave_decided', leave=leave, user=user)
    return leave


@transaction.atomic
def cancel_leave(leave, user):
    leave = LeaveRequest.objects.select_for_update().get(pk=leave.pk)
    _require_status(leave, (LeaveRequest.PENDING, LeaveRequest.APPROVED), 'cancelled')
    if get_scope(user, 'hr.leave.manage') != SCOPE_ORGANIZATION and leave.created_by_id != user.pk:
        raise ServiceError('You can only cancel your own requests.', 403)
    Attendance.objects.filter(leave_request=leave).delete()
    leave.status = LeaveRequest.CANCELLED
    leave.save(update_fields=['status', 'updated_at'])
    return leave


# ---------------------------------------------------------------------------
# Attendance
# ---------------------------------------------------------------------------
def _on_payroll(organization, day):
    """People expected to work on `day`: joined by then and not yet gone."""
    return payroll_pool(organization).filter(hire_date__lte=day).exclude(end_date__lt=day)


def attendance_rules(organization):
    config = get_settings(organization)
    return {'work_start': config.work_start, 'work_end': config.work_end, 'half_day_enabled': config.half_day_enabled,
            'half_day_after': config.half_day_after, 'late_enabled': config.late_enabled, 'late_after': config.late_after,
            'weekly_off_days': list(config.weekly_off_days or [])}


def derive_status(config, check_in, check_out):
    """What the clock times say about the day: (status, is_late). A half day follows the company's own cut-off."""
    if check_in is None:
        raise ServiceError('Enter the check-in time, or choose a status.')
    half = config.half_day_enabled and (check_in > config.half_day_after or (check_out is not None and check_out < config.half_day_after))
    late = bool(config.late_enabled and check_in > config.late_after)
    return (Attendance.HALF_DAY if half else Attendance.PRESENT), late and not half


def day_sheet(organization, day):
    """Everyone expected on `day`, with what has been recorded for them."""
    employees = _on_payroll(organization, day).select_related('department')
    records = {a.employee_id: a for a in Attendance.objects.filter(organization=organization, work_date=day)}
    holiday = Holiday.objects.filter(organization=organization, active=True, holiday_date=day).first()
    rules = attendance_rules(organization)
    rows = []
    for employee in employees:
        record = records.get(employee.pk)
        rows.append({
            'employee': employee.pk, 'code': employee.code, 'name': employee.full_name,
            'department': employee.department.name if employee.department else '',
            'status': record.status if record else None, 'check_in': record.check_in if record else None,
            'check_out': record.check_out if record else None, 'notes': record.notes if record else '',
            'is_late': bool(record and record.is_late), 'on_leave': bool(record and record.leave_request_id),
        })
    return {'date': day, 'holiday': holiday.name if holiday else None, 'weekend': day.weekday() in rules['weekly_off_days'],
            'rules': rules, 'rows': rows}


@transaction.atomic
def save_day(organization, user, day, entries):
    """Saves a day's sheet. A status of "auto" works it out from the clock times and the company's half-day rule."""
    if day > timezone.localdate():
        raise ServiceError('Attendance cannot be recorded for a future date.')
    config = get_settings(organization)
    valid = {e.pk: e for e in _on_payroll(organization, day)}
    existing = {a.employee_id: a for a in Attendance.objects.select_for_update().filter(organization=organization, work_date=day)}
    allowed = {code for code, _ in Attendance.STATUS_CHOICES} | {'auto'}
    saved = 0
    for entry in entries:
        employee = valid.get(entry.get('employee_id'))
        if employee is None:
            raise ServiceError('One of the employees is not on the payroll on that date.', 404)
        status = entry.get('status')
        record = existing.get(employee.pk)
        if not status:
            if record is not None and record.leave_request_id:
                continue
            if record is not None:
                record.delete()
            continue
        if status not in allowed:
            raise ServiceError(f'Unknown status "{status}".')
        if record is not None and record.leave_request_id and status not in (Attendance.LEAVE, 'auto'):
            raise ServiceError(f'{employee.full_name} is on approved leave. Cancel the leave request to change this day.')
        if record is not None and record.leave_request_id:
            continue
        if status == Attendance.LEAVE:
            raise ServiceError('Leave is recorded by approving a leave request.')
        check_in, check_out = entry.get('check_in'), entry.get('check_out')
        if check_in and check_out and check_out < check_in:
            raise ServiceError(f'{employee.full_name}: check-out is before check-in.')
        late = bool(config.late_enabled and check_in and check_in > config.late_after and status == Attendance.PRESENT)
        if status == 'auto':
            status, late = derive_status(config, check_in, check_out)
        Attendance.objects.update_or_create(
            employee=employee, work_date=day,
            defaults={'organization': organization, 'status': status, 'check_in': check_in, 'check_out': check_out,
                      'is_late': late, 'notes': (entry.get('notes') or '')[:255]})
        saved += 1
    return saved


def month_summary(organization, year, month):
    """Days present, absent, half days and leave for every employee in a month."""
    start = date(year, month, 1)
    end = date(year, month, calendar.monthrange(year, month)[1])
    expected = len(working_dates(organization, start, end))
    employees = payroll_pool(organization).filter(hire_date__lte=end).exclude(end_date__lt=start)
    counts = {}
    for record in Attendance.objects.filter(organization=organization, work_date__range=(start, end)):
        row = counts.setdefault(record.employee_id, {Attendance.PRESENT: 0, Attendance.ABSENT: 0, Attendance.HALF_DAY: 0, Attendance.LEAVE: 0, 'late': 0})
        row[record.status] += 1
        row['late'] += 1 if record.is_late else 0
    rows = []
    for employee in employees.select_related('department'):
        row = counts.get(employee.pk, {})
        rows.append({'employee': employee.pk, 'code': employee.code, 'name': employee.full_name,
                     'department': employee.department.name if employee.department else '',
                     'present': row.get(Attendance.PRESENT, 0), 'absent': row.get(Attendance.ABSENT, 0),
                     'half_day': row.get(Attendance.HALF_DAY, 0), 'leave': row.get(Attendance.LEAVE, 0), 'late': row.get('late', 0)})
    return {'year': year, 'month': month, 'working_days': expected, 'rows': rows}


# ---------------------------------------------------------------------------
# Pay components and salary structure
# ---------------------------------------------------------------------------
def applicable_components(employee, explicit=None, catalog=None):
    """The components an employee is paid or charged: those that apply to everyone (unless opted out) plus their own."""
    if explicit is None:
        explicit = {ec.component_id: ec for ec in employee.components.all()}
    if catalog is None:
        catalog = list(SalaryComponent.objects.filter(organization=employee.organization, active=True))
    chosen = []
    for component in catalog:
        own = explicit.get(component.pk)
        if own is not None:
            if own.enabled:
                chosen.append((component, own.value if own.value is not None else component.value))
        elif component.applies_to_all:
            chosen.append((component, component.value))
    return chosen


def compute_components(components, basic, ratio=Decimal(1)):
    """Amounts for each component given the basic pay. Fixed amounts shrink with `ratio` for part months.
    Earnings come first; deductions that are a percent of gross are taken from basic plus earnings."""
    items, earnings = [], ZERO
    for component, value in components:
        if component.kind != SalaryComponent.EARNING:
            continue
        amount = _money(value * ratio) if component.calculation == SalaryComponent.FIXED else _money(basic * value / 100)
        items.append({'component': component, 'name': component.name, 'kind': component.kind, 'amount': amount})
        earnings += amount
    gross = basic + earnings
    deductions = ZERO
    for component, value in components:
        if component.kind != SalaryComponent.DEDUCTION:
            continue
        if component.calculation == SalaryComponent.FIXED:
            amount = _money(value * ratio)
        elif component.calculation == SalaryComponent.PERCENT_GROSS:
            amount = _money(gross * value / 100)
        else:
            amount = _money(basic * value / 100)
        items.append({'component': component, 'name': component.name, 'kind': component.kind, 'amount': amount})
        deductions += amount
    return items, earnings, deductions


def rate_divisor(organization, start, end):
    """Days a month's salary is spread over, for a day's pay: the company's own choice."""
    config = get_settings(organization)
    if config.payroll_basis == 'fixed_days':
        return Decimal(max(config.payroll_fixed_days, 1))
    if config.payroll_basis == 'calendar_days':
        return Decimal((end - start).days + 1)
    return Decimal(max(len(working_dates(organization, start, end)), 1))


def salary_structure(employee, on=None):
    """Monthly pay for one employee: basic, each component, gross and the net before absences."""
    today = on or timezone.localdate()
    start, end = today.replace(day=1), today.replace(day=calendar.monthrange(today.year, today.month)[1])
    items, earnings, deductions = compute_components(applicable_components(employee), employee.basic_salary)
    gross = employee.basic_salary + earnings
    explicit = {ec.component_id: ec for ec in employee.components.all()}
    return {
        'basic': employee.basic_salary, 'items': [{'component': i['component'].pk, 'name': i['name'], 'kind': i['kind'], 'amount': i['amount'],
                                                   'custom': i['component'].pk in explicit} for i in items],
        'gross': gross, 'deductions': deductions, 'net': gross - deductions,
        'per_day': _money(gross / rate_divisor(employee.organization, start, end)),
    }


@transaction.atomic
def set_employee_components(employee, user, entries):
    """Replaces the employee's own component choices. Each entry: component_id, enabled, value (empty = standard)."""
    catalog = {c.pk: c for c in SalaryComponent.objects.filter(organization=employee.organization, active=True)}
    seen = set()
    for entry in entries:
        component = catalog.get(entry.get('component_id'))
        if component is None:
            raise ServiceError('That pay component was not found.', 404)
        if component.pk in seen:
            raise ServiceError(f'{component.name} is listed twice.')
        seen.add(component.pk)
        value = entry.get('value')
        if value is not None and value < 0:
            raise ServiceError(f'{component.name}: the amount cannot be negative.')
    employee.components.all().delete()
    EmployeeComponent.objects.bulk_create([
        EmployeeComponent(employee=employee, component=catalog[e['component_id']], enabled=bool(e.get('enabled', True)), value=e.get('value'))
        for e in entries])
    return employee


# ---------------------------------------------------------------------------
# Payroll
# ---------------------------------------------------------------------------
def _recompute_line(line):
    gross = line.basic_salary + line.earnings_total + line.allowances
    line.net_pay = gross - line.absence_deduction - line.deductions_total - line.other_deductions


def _apply_totals(run):
    lines = list(run.lines.all())
    run.total_gross = sum((l.gross_pay for l in lines), ZERO)
    run.total_deductions = sum((l.deductions for l in lines), ZERO)
    run.total_net = sum((l.net_pay for l in lines), ZERO)


@transaction.atomic
def generate_payroll(organization, user, data):
    year, month = data.get('year'), data.get('month')
    if not year or not month or not 1 <= month <= 12:
        raise ServiceError('Choose the month to pay.')
    start, end = date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
    if PayrollRun.objects.filter(organization=organization, period_year=year, period_month=month).exclude(status=PayrollRun.CANCELLED).exists():
        raise ServiceError(f'Payroll for {start.strftime("%B %Y")} already exists. Cancel it first to start again.')
    month_days = working_dates(organization, start, end)
    if not month_days:
        raise ServiceError('That month has no working days.')

    config = get_settings(organization)
    by_working_days = config.payroll_basis == 'working_days'
    month_total = Decimal(len(month_days)) if by_working_days else Decimal((end - start).days + 1)
    divisor = rate_divisor(organization, start, end)

    employees = list(payroll_pool(organization).filter(hire_date__lte=end, basic_salary__gt=0).exclude(end_date__lt=start))
    if not employees:
        raise ServiceError('There are no employees with a salary to pay for that month.')

    run = PayrollRun.objects.create(
        organization=organization, number=next_number(organization, 'hr.payroll', 'PAY', end), status=PayrollRun.DRAFT,
        created_by=user, period_year=year, period_month=month, period_start=start, period_end=end,
        pay_date=data.get('pay_date'), working_days=len(month_days), notes=data.get('notes', ''))

    records = {}
    for record in Attendance.objects.filter(organization=organization, work_date__range=(start, end)).select_related('leave_request__leave_type'):
        records.setdefault(record.employee_id, []).append(record)
    catalog = list(SalaryComponent.objects.filter(organization=organization, active=True))
    explicit = {}
    for choice in EmployeeComponent.objects.filter(employee__in=employees):
        explicit.setdefault(choice.employee_id, {})[choice.component_id] = choice

    for employee in employees:
        first, last = max(employee.hire_date, start), min(employee.end_date or end, end)
        payable = Decimal(len(working_dates(organization, first, last))) if by_working_days else Decimal(max((last - first).days + 1, 0))
        ratio = min(payable / month_total, Decimal(1))
        basic = _money(employee.basic_salary * ratio)
        absent = ZERO
        for record in records.get(employee.pk, []):
            if not first <= record.work_date <= last:
                continue
            if record.status == Attendance.ABSENT:
                absent += 1
            elif record.status == Attendance.HALF_DAY:
                absent += HALF
            elif record.status == Attendance.LEAVE and record.leave_request and not record.leave_request.leave_type.paid:
                absent += 1
        absence = min(basic, _money(employee.basic_salary / divisor * absent))
        items, earnings, deductions = compute_components(
            applicable_components(employee, explicit.get(employee.pk, {}), catalog), basic, ratio)
        deductions = min(deductions, basic + earnings - absence)          # deductions never take pay below zero
        line = PayrollLine.objects.create(run=run, employee=employee, payable_days=payable, absent_days=absent, basic_salary=basic,
                                          earnings_total=earnings, absence_deduction=absence, deductions_total=max(deductions, ZERO))
        _recompute_line(line)
        line.save()
        PayrollItem.objects.bulk_create([PayrollItem(line=line, component=i['component'], name=i['name'], kind=i['kind'], amount=i['amount']) for i in items])
    _apply_totals(run)
    run.save()
    return run


@transaction.atomic
def update_payroll(run, user, data):
    run = PayrollRun.objects.select_for_update().get(pk=run.pk)
    _require_status(run, (PayrollRun.DRAFT,), 'edited')
    _set_fields(run, data, ('pay_date', 'notes'))
    lines = {l.pk: l for l in run.lines.all()}
    for entry in data.get('lines') or []:
        line = lines.get(entry.get('id'))
        if line is None:
            raise ServiceError('That payslip is not on this payroll run.', 404)
        allowances, other = _money(entry.get('allowances') or 0), _money(entry.get('other_deductions') or 0)
        if allowances < 0 or other < 0:
            raise ServiceError('Allowances and deductions cannot be negative.')
        line.allowances, line.other_deductions = allowances, other
        if 'notes' in entry:
            line.notes = (entry['notes'] or '')[:255]
        _recompute_line(line)
        if line.net_pay < 0:
            raise ServiceError(f'{line.employee.full_name}: the deductions are more than the pay.')
        line.save()
    _apply_totals(run)
    run.save()
    return run


@transaction.atomic
def approve_payroll(run, user):
    run = PayrollRun.objects.select_for_update().get(pk=run.pk)
    _require_status(run, (PayrollRun.DRAFT,), 'approved')
    approvals.gate('hr.payroll', run, user)
    if not run.lines.exists():
        raise ServiceError('The payroll run has no payslips.')
    run.pay_date = run.pay_date or timezone.localdate()
    run.status, run.approved_by, run.approved_at = PayrollRun.APPROVED, user, timezone.now()
    run.save()
    events.emit('hr.payroll_approved', run=run, user=user)
    return run


@transaction.atomic
def pay_payroll(run, user, data):
    run = PayrollRun.objects.select_for_update().get(pk=run.pk)
    _require_status(run, (PayrollRun.APPROVED,), 'paid')
    payment_date = data.get('payment_date') or timezone.localdate()
    method = data.get('method') or 'bank'
    run.status, run.paid_at, run.paid_method = PayrollRun.PAID, timezone.now(), method
    run.save()
    events.emit('hr.payroll_paid', run=run, user=user, payment_date=payment_date, method=method)
    return run


@transaction.atomic
def cancel_payroll(run, user):
    run = PayrollRun.objects.select_for_update().get(pk=run.pk)
    _require_status(run, (PayrollRun.DRAFT, PayrollRun.APPROVED), 'cancelled')
    was_approved = run.status == PayrollRun.APPROVED
    run.status = PayrollRun.CANCELLED
    run.save(update_fields=['status', 'updated_at'])
    if was_approved:
        events.emit('hr.payroll_cancelled', run=run, user=user)
    return run


# ---------------------------------------------------------------------------
# Employees: exit, contacts, documents
# ---------------------------------------------------------------------------
@transaction.atomic
def mark_exit(employee, user, data):
    """Records that someone has left. Their assets must be back first; open leave is cancelled."""
    employee = Employee.objects.select_for_update().get(pk=employee.pk)
    if not employee.active:
        raise ServiceError(f'{employee.full_name} has already left.')
    day = data.get('exit_date') or timezone.localdate()
    if day < employee.hire_date:
        raise ServiceError('The last day cannot be before the day they joined.')
    holding = employee.assets.filter(status=Asset.ASSIGNED).count()
    if holding:
        raise ServiceError(f'{employee.full_name} still holds {holding} asset(s). Return them before recording the exit.')
    for leave in employee.leave_requests.filter(status__in=(LeaveRequest.PENDING, LeaveRequest.APPROVED), end_date__gt=day):
        Attendance.objects.filter(leave_request=leave, work_date__gt=day).delete()
        leave.status = LeaveRequest.CANCELLED
        leave.save(update_fields=['status', 'updated_at'])
    employee.end_date, employee.exit_reason, employee.active = day, (data.get('reason') or '')[:255], False
    employee.save()
    return employee


@transaction.atomic
def reinstate_employee(employee, user):
    employee = Employee.objects.select_for_update().get(pk=employee.pk)
    if employee.active:
        raise ServiceError(f'{employee.full_name} is already active.')
    employee.end_date, employee.exit_reason, employee.active = None, '', True
    employee.save()
    return employee


@transaction.atomic
def save_emergency_contact(employee, data, contact=None):
    contact = contact or EmergencyContact(employee=employee)
    for field in ('name', 'relationship', 'phone', 'email'):
        if field in data:
            setattr(contact, field, (data[field] or '').strip())
    if 'is_primary' in data:
        contact.is_primary = bool(data['is_primary'])
    if not contact.name:
        raise ServiceError('Enter the contact name.')
    if not contact.phone:
        raise ServiceError('Enter a phone number they can be reached on.')
    contact.save()
    if contact.is_primary:
        employee.emergency_contacts.exclude(pk=contact.pk).update(is_primary=False)
    return contact


DOCUMENT_EXTENSIONS = {'.pdf', '.png', '.jpg', '.jpeg', '.webp', '.doc', '.docx'}
IMAGE_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.webp'}
MAX_DOCUMENT_BYTES = 5 * 1024 * 1024


@transaction.atomic
def add_document(employee, user, data, upload=None):
    """Attaches an identity document, photo, CV or other file to an employee. Everything is optional except what the kind needs."""
    import os

    kind = data.get('kind')
    if kind not in {code for code, _ in EmployeeDocument.KIND_CHOICES}:
        raise ServiceError('Choose what kind of document this is.')
    identity_type = None
    if kind == EmployeeDocument.IDENTITY:
        identity_type = IdentityType.objects.filter(organization=employee.organization, pk=data.get('identity_type'), active=True).first()
        if identity_type is None:
            raise ServiceError('Choose the type of identity document.', 404)
        if not (data.get('number') or '').strip() and upload is None:
            raise ServiceError('Enter the document number or attach a copy.')
        if identity_type.requires_expiry and not data.get('expiry_date'):
            raise ServiceError(f'{identity_type.name} needs an expiry date.')
    elif upload is None:
        raise ServiceError('Choose a file to upload.')
    original = ''
    if upload is not None:
        extension = os.path.splitext(upload.name)[1].lower()
        allowed = IMAGE_EXTENSIONS if kind == EmployeeDocument.PHOTO else DOCUMENT_EXTENSIONS
        if extension not in allowed:
            raise ServiceError('Upload ' + ('an image (png, jpg or webp).' if kind == EmployeeDocument.PHOTO else 'a PDF, image or Word file.'))
        if upload.size > MAX_DOCUMENT_BYTES:
            raise ServiceError('The file is larger than 5 MB.')
        original = os.path.basename(upload.name)[:255]
    if kind == EmployeeDocument.PHOTO:
        for old in employee.documents.filter(kind=EmployeeDocument.PHOTO):
            old.file.delete(save=False)
            old.delete()
    document = EmployeeDocument(
        organization=employee.organization, employee=employee, kind=kind, identity_type=identity_type,
        title=(data.get('title') or '')[:150], number=(data.get('number') or '').strip()[:80],
        expiry_date=data.get('expiry_date'), original_name=original, uploaded_by=user)
    if upload is not None:
        document.file = upload
    document.save()
    return document


@transaction.atomic
def delete_document(document):
    if document.file:
        document.file.delete(save=False)
    document.delete()


def missing_profile_fields(employee):
    """Optional details nobody has filled in yet, for the reminder at the top of a profile."""
    checks = [
        ('Position', employee.designation), ('Department', employee.department_id), ('Reporting to', employee.reporting_to_id),
        ('Personal mobile', employee.personal_phone), ('Current address', employee.address), ('Permanent address', employee.permanent_address),
        ('Date of birth', employee.date_of_birth), ('Marital status', employee.marital_status), ('Blood group', employee.blood_group),
        ('Bank name', employee.bank_name), ('Account number', employee.bank_account), ('Branch name', employee.bank_branch),
        ('Bank code', employee.bank_code),
    ]
    missing = [label for label, value in checks if not value]
    kinds = set(employee.documents.values_list('kind', flat=True))
    for label, kind in (('Photo', EmployeeDocument.PHOTO), ('CV or resume', EmployeeDocument.CV), ('Bank proof', EmployeeDocument.BANK_PROOF),
                        ('Identity document', EmployeeDocument.IDENTITY)):
        if kind not in kinds:
            missing.append(label)
    if not employee.emergency_contacts.exists():
        missing.append('Emergency contact')
    return missing


# ---------------------------------------------------------------------------
# Assets
# ---------------------------------------------------------------------------
def _asset_category(organization, category_id):
    if not category_id:
        return None
    category = AssetCategory.objects.filter(organization=organization, pk=category_id, active=True).first()
    if category is None:
        raise ServiceError('Asset category not found.', 404)
    return category


def _log_movement(asset, user, kind, *, day=None, from_employee=None, to_employee=None, data=None):
    day = day or timezone.localdate()
    if day > timezone.localdate():
        raise ServiceError('The date cannot be in the future.')
    data = data or {}
    return AssetMovement.objects.create(
        asset=asset, kind=kind, movement_date=day, from_employee=from_employee, to_employee=to_employee,
        condition=(data.get('condition') or '')[:100], notes=(data.get('notes') or '')[:255], created_by=user)


@transaction.atomic
def create_asset(organization, user, data):
    name = (data.get('name') or '').strip()
    if not name:
        raise ServiceError('Enter the asset name.')
    cost = _money(data.get('purchase_cost') or 0)
    if cost < 0:
        raise ServiceError('The cost cannot be negative.')
    serial = (data.get('serial_number') or '').strip()
    if serial and Asset.objects.filter(organization=organization, serial_number__iexact=serial).exclude(status=Asset.RETIRED).exists():
        raise ServiceError(f'An asset with serial number {serial} is already on record.')
    asset = Asset.objects.create(
        organization=organization, number=next_number(organization, 'hr.asset', 'AST', yearly=False), status=Asset.AVAILABLE,
        created_by=user, name=name[:200], category=_asset_category(organization, data.get('category_id')), serial_number=serial,
        make_model=(data.get('make_model') or '')[:150], purchase_date=data.get('purchase_date'), purchase_cost=cost,
        warranty_until=data.get('warranty_until'), notes=data.get('notes', ''))
    _log_movement(asset, user, AssetMovement.ADDED, day=data.get('purchase_date') or timezone.localdate(), data={'notes': 'Added to the register'})
    return asset


@transaction.atomic
def update_asset(asset, user, data):
    asset = Asset.objects.select_for_update().get(pk=asset.pk)
    if data.get('name') is not None and not data['name'].strip():
        raise ServiceError('Enter the asset name.')
    _set_fields(asset, data, ('name', 'serial_number', 'make_model', 'purchase_date', 'warranty_until', 'notes'))
    if 'purchase_cost' in data:
        cost = _money(data['purchase_cost'] or 0)
        if cost < 0:
            raise ServiceError('The cost cannot be negative.')
        asset.purchase_cost = cost
    if 'category_id' in data:
        asset.category = _asset_category(asset.organization, data['category_id'])
    asset.save()
    return asset


def _asset_employee(organization, employee_id):
    employee = Employee.objects.filter(organization=organization, pk=employee_id, active=True).first()
    if employee is None:
        raise ServiceError('Choose an active employee.', 404)
    return employee


def _locked_asset(asset, allowed, action):
    asset = Asset.objects.select_for_update().get(pk=asset.pk)
    if asset.status not in allowed:
        raise ServiceError(f'{asset.number} is {asset.get_status_display().lower()} and cannot be {action}.')
    return asset


@transaction.atomic
def assign_asset(asset, user, data):
    asset = _locked_asset(asset, (Asset.AVAILABLE,), 'assigned')
    employee = _asset_employee(asset.organization, data.get('employee_id'))
    asset.status, asset.holder = Asset.ASSIGNED, employee
    asset.save()
    _log_movement(asset, user, AssetMovement.ASSIGNED, day=data.get('movement_date'), to_employee=employee, data=data)
    events.emit('hr.asset_assigned', asset=asset, employee=employee, user=user)
    return asset


@transaction.atomic
def return_asset(asset, user, data):
    asset = _locked_asset(asset, (Asset.ASSIGNED,), 'returned')
    previous = asset.holder
    asset.status, asset.holder = Asset.AVAILABLE, None
    asset.save()
    _log_movement(asset, user, AssetMovement.RETURNED, day=data.get('movement_date'), from_employee=previous, data=data)
    return asset


@transaction.atomic
def transfer_asset(asset, user, data):
    asset = _locked_asset(asset, (Asset.ASSIGNED,), 'transferred')
    employee = _asset_employee(asset.organization, data.get('employee_id'))
    if employee.pk == asset.holder_id:
        raise ServiceError(f'{employee.full_name} already holds {asset.number}.')
    previous = asset.holder
    asset.holder = employee
    asset.save()
    _log_movement(asset, user, AssetMovement.TRANSFERRED, day=data.get('movement_date'), from_employee=previous, to_employee=employee, data=data)
    return asset


@transaction.atomic
def send_to_repair(asset, user, data):
    asset = _locked_asset(asset, (Asset.AVAILABLE, Asset.ASSIGNED), 'sent for repair')
    previous = asset.holder
    asset.status, asset.holder = Asset.IN_REPAIR, None
    asset.save()
    _log_movement(asset, user, AssetMovement.REPAIR_OUT, day=data.get('movement_date'), from_employee=previous, data=data)
    return asset


@transaction.atomic
def repair_done(asset, user, data):
    asset = _locked_asset(asset, (Asset.IN_REPAIR,), 'marked as repaired')
    asset.status = Asset.AVAILABLE
    asset.save()
    _log_movement(asset, user, AssetMovement.REPAIR_BACK, day=data.get('movement_date'), data=data)
    return asset


@transaction.atomic
def retire_asset(asset, user, data):
    asset = _locked_asset(asset, (Asset.AVAILABLE, Asset.IN_REPAIR), 'retired')
    asset.status = Asset.RETIRED
    asset.save()
    _log_movement(asset, user, AssetMovement.RETIRED, day=data.get('movement_date'), data=data)
    return asset


@transaction.atomic
def mark_asset_lost(asset, user, data):
    asset = _locked_asset(asset, (Asset.AVAILABLE, Asset.ASSIGNED, Asset.IN_REPAIR), 'marked lost')
    previous = asset.holder
    asset.status, asset.holder = Asset.LOST, None
    asset.save()
    _log_movement(asset, user, AssetMovement.LOST, day=data.get('movement_date'), from_employee=previous, data=data)
    return asset


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
@transaction.atomic
def update_settings(organization, data):
    config = get_settings(organization)
    for field in ('work_start', 'work_end', 'half_day_after', 'late_after'):
        if data.get(field) is not None:
            setattr(config, field, data[field])
    for field in ('half_day_enabled', 'late_enabled', 'leave_needs_approval'):
        if data.get(field) is not None:
            setattr(config, field, bool(data[field]))
    if config.work_end <= config.work_start:
        raise ServiceError('The working day must end after it starts.')
    if config.half_day_enabled and not config.work_start < config.half_day_after < config.work_end:
        raise ServiceError('The half-day time must fall inside the working day.')
    if config.late_enabled and not config.work_start <= config.late_after < config.work_end:
        raise ServiceError('The late time must fall inside the working day.')
    if data.get('weekly_off_days') is not None:
        days = sorted(set(data['weekly_off_days']))
        if any(d not in range(7) for d in days):
            raise ServiceError('Weekly off days must be weekdays.')
        if len(days) >= 7:
            raise ServiceError('At least one day of the week must be a working day.')
        config.weekly_off_days = days
    if data.get('payroll_basis') is not None:
        if data['payroll_basis'] not in {key for key, _ in HRSettings.BASIS_CHOICES}:
            raise ServiceError('Choose how a day of pay is worked out.')
        config.payroll_basis = data['payroll_basis']
    if data.get('payroll_fixed_days') is not None:
        if not 1 <= data['payroll_fixed_days'] <= 31:
            raise ServiceError('Fixed days must be between 1 and 31.')
        config.payroll_fixed_days = data['payroll_fixed_days']
    config.save()
    return config
