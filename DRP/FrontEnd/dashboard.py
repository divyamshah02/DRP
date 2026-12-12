"""Figures for the home dashboard.

Each section appears only when its module is on and the user can see the whole organization's
data for it: a person limited to their own records would otherwise read company-wide totals.
Sections are built from the modules' own models, so a module that is switched off costs nothing.
"""
from datetime import date, timedelta

from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone

from AccessControl.constants import SCOPE_ORGANIZATION
from AccessControl.services import get_enabled_module_keys, get_scope

ZERO = 0
MONTHS_SHOWN = 6


def _org_wide(user, code):
    return get_scope(user, code) == SCOPE_ORGANIZATION


def _month_start(day, back=0):
    """First day of the month `back` months before `day`'s month."""
    index = day.year * 12 + day.month - 1 - back
    return date(index // 12, index % 12 + 1, 1)


def _total(queryset, expression):
    return queryset.aggregate(value=Sum(expression))['value'] or ZERO


def _change(current, previous):
    """Percentage change from last month, or None when there is nothing to compare with."""
    if not previous:
        return None
    return round((float(current) - float(previous)) / float(previous) * 100, 1)


def _month_series(rows, today, key='month'):
    """Totals for the last few months, with months that had nothing shown as zero."""
    totals = {row[key].date() if hasattr(row[key], 'date') else row[key]: row['value'] or ZERO for row in rows}
    series = []
    for back in range(MONTHS_SHOWN - 1, -1, -1):
        start = _month_start(today, back)
        series.append({'label': start.strftime('%b'), 'month': start.isoformat(), 'value': totals.get(start, ZERO)})
    return series


# ---------------------------------------------------------------------------
# Sales
# ---------------------------------------------------------------------------
def _sales(user, organization, today, attention):
    from Sales.models import SalesInvoice, SalesOrder
    from Sales.models import InvoicePayment

    section = {}
    this_month, last_month = _month_start(today), _month_start(today, 1)

    if _org_wide(user, 'sales.invoice.view'):
        net = ExpressionWrapper(F('total') - F('credited_amount'), output_field=DecimalField(max_digits=16, decimal_places=2))
        invoices = SalesInvoice.objects.for_organization(organization).filter(
            status__in=(SalesInvoice.ISSUED, SalesInvoice.PARTIAL, SalesInvoice.PAID, SalesInvoice.CREDITED))

        current = _total(invoices.filter(invoice_date__gte=this_month), net)
        previous = _total(invoices.filter(invoice_date__gte=last_month, invoice_date__lt=this_month), net)
        section['invoiced'] = {'value': current, 'previous': previous, 'change': _change(current, previous)}

        payments = InvoicePayment.objects.filter(invoice__organization=organization)
        collected = _total(payments.filter(payment_date__gte=this_month), 'amount')
        before = _total(payments.filter(payment_date__gte=last_month, payment_date__lt=this_month), 'amount')
        section['collected'] = {'value': collected, 'previous': before, 'change': _change(collected, before)}

        open_invoices = invoices.filter(status__in=SalesInvoice.OPEN)
        balance = ExpressionWrapper(F('total') - F('credited_amount') - F('paid_amount'),
                                    output_field=DecimalField(max_digits=16, decimal_places=2))
        overdue = open_invoices.filter(due_date__lt=today)
        section['receivables'] = {
            'value': _total(open_invoices, balance), 'count': open_invoices.count(),
            'overdue': _total(overdue, balance), 'overdue_count': overdue.count(),
        }
        if section['receivables']['overdue_count']:
            attention.append({
                'level': 'danger', 'href': '/sales/invoices/?overdue=true',
                'text': f"{section['receivables']['overdue_count']} overdue invoice(s) waiting to be paid",
                'amount': section['receivables']['overdue'],
            })

        monthly = (invoices.filter(invoice_date__gte=_month_start(today, MONTHS_SHOWN - 1))
                   .annotate(month=TruncMonth('invoice_date')).values('month').annotate(value=Sum(net)))
        section['monthly'] = _month_series(monthly, today)

        top = (invoices.filter(invoice_date__year=today.year).values('customer_id', 'customer__name')
               .annotate(value=Sum(net)).order_by('-value')[:5])
        section['top_customers'] = [{'id': r['customer_id'], 'name': r['customer__name'], 'value': r['value']} for r in top]

        drafts = SalesInvoice.objects.for_organization(organization).filter(status=SalesInvoice.DRAFT).count()
        if drafts:
            attention.append({'level': 'info', 'href': '/sales/invoices/?status=draft', 'text': f'{drafts} draft invoice(s) not issued yet'})

    if _org_wide(user, 'sales.order.view'):
        orders = SalesOrder.objects.for_organization(organization).filter(status__in=SalesOrder.DELIVERABLE)
        late = orders.filter(delivery_date__lt=today)
        section['orders'] = {'open': orders.count(), 'late': late.count()}
        if section['orders']['late']:
            attention.append({'level': 'warning', 'href': '/sales/reports/pending-deliveries/?overdue=true',
                              'text': f"{section['orders']['late']} sales order(s) past their delivery date"})
    return section or None


# ---------------------------------------------------------------------------
# Procurement
# ---------------------------------------------------------------------------
def _procurement(user, organization, today, attention):
    from Procurement.models import PurchaseOrder, PurchaseRequest

    section = {}
    this_month, last_month = _month_start(today), _month_start(today, 1)

    if _org_wide(user, 'procurement.order.view'):
        placed = PurchaseOrder.objects.for_organization(organization).exclude(status__in=(PurchaseOrder.DRAFT, PurchaseOrder.CANCELLED))
        current = _total(placed.filter(order_date__gte=this_month), 'total')
        previous = _total(placed.filter(order_date__gte=last_month, order_date__lt=this_month), 'total')
        section['ordered'] = {'value': current, 'previous': previous, 'change': _change(current, previous)}

        open_orders = placed.filter(status__in=PurchaseOrder.RECEIVABLE)
        late = open_orders.filter(expected_date__lt=today)
        section['open_orders'] = {'count': open_orders.count(), 'value': _total(open_orders, 'total'), 'late': late.count()}
        if section['open_orders']['late']:
            attention.append({'level': 'warning', 'href': '/procurement/reports/pending-deliveries/',
                              'text': f"{section['open_orders']['late']} purchase order(s) past their expected date"})

        monthly = (placed.filter(order_date__gte=_month_start(today, MONTHS_SHOWN - 1))
                   .annotate(month=TruncMonth('order_date')).values('month').annotate(value=Sum('total')))
        section['monthly'] = _month_series(monthly, today)

        top = (placed.filter(order_date__year=today.year).values('vendor_id', 'vendor__name')
               .annotate(value=Sum('total')).order_by('-value')[:5])
        section['top_vendors'] = [{'id': r['vendor_id'], 'name': r['vendor__name'], 'value': r['value']} for r in top]

    if _org_wide(user, 'procurement.request.view'):
        waiting = PurchaseRequest.objects.for_organization(organization).filter(status=PurchaseRequest.SUBMITTED).count()
        section['requests_waiting'] = waiting
        if waiting and user_can_approve(user):
            attention.append({'level': 'warning', 'href': '/procurement/requests/?status=submitted',
                              'text': f'{waiting} purchase request(s) waiting for approval'})
    return section or None


def user_can_approve(user):
    from AccessControl.services import get_scope as scope_of
    return scope_of(user, 'procurement.request.approve') is not None


# ---------------------------------------------------------------------------
# Inventory
# ---------------------------------------------------------------------------
def _inventory(user, organization, today, attention):
    from Inventory.models import Item, StockBalance

    if not _org_wide(user, 'inventory.stock.view'):
        return None
    value = ExpressionWrapper(F('quantity') * F('avg_cost'), output_field=DecimalField(max_digits=20, decimal_places=4))
    balances = StockBalance.objects.filter(organization=organization)

    by_warehouse = (balances.values('warehouse_id', 'warehouse__name').annotate(value=Sum(value))
                    .filter(value__gt=0).order_by('-value')[:6])
    items = Item.objects.filter(organization=organization, active=True)
    quantities = {r['item_id']: r['quantity'] for r in balances.values('item_id').annotate(quantity=Sum('quantity'))}
    low = []
    for item in items.filter(reorder_level__gt=0).order_by('name'):
        on_hand = quantities.get(item.pk, 0)
        if on_hand <= item.reorder_level:
            low.append({'id': item.pk, 'sku': item.sku, 'name': item.name, 'unit': item.unit,
                        'on_hand': on_hand, 'reorder_level': item.reorder_level})
    low.sort(key=lambda row: (row['on_hand'] / row['reorder_level']))

    if low:
        attention.append({'level': 'warning', 'href': '/inventory/stock/', 'text': f'{len(low)} item(s) at or below their reorder level'})
    return {
        'stock_value': _total(balances, value), 'item_count': items.count(),
        'warehouse_count': balances.values('warehouse_id').distinct().count(),
        'low_count': len(low), 'low_items': low[:6],
        'by_warehouse': [{'id': r['warehouse_id'], 'name': r['warehouse__name'], 'value': r['value']} for r in by_warehouse],
    }


# ---------------------------------------------------------------------------
# Finance
# ---------------------------------------------------------------------------
def _finance(user, organization, today, attention):
    from Finance import services as books
    from Finance.models import Bill

    if not _org_wide(user, 'finance.report.view'):
        return None
    this_month = _month_start(today)
    profit = books.income_statement(organization, this_month, today)
    last_start, last_end = _month_start(today, 1), this_month - timedelta(days=1)
    before = books.income_statement(organization, last_start, last_end)['net_profit']
    series = []
    for back in range(MONTHS_SHOWN - 1, -1, -1):
        start = _month_start(today, back)
        end = (_month_start(today, back - 1) - timedelta(days=1)) if back else today
        series.append({'label': start.strftime('%b'), 'month': start.isoformat(), 'value': books.income_statement(organization, start, end)['net_profit']})
    bills = Bill.objects.for_organization(organization).filter(status__in=Bill.OPEN)
    overdue = bills.filter(due_date__lt=today)
    if overdue.exists():
        attention.append({'level': 'danger', 'href': '/finance/bills/?overdue=true', 'text': f'{overdue.count()} supplier bill(s) past their due date',
                          'amount': _total(overdue, ExpressionWrapper(F('total') - F('paid_amount'), output_field=DecimalField(max_digits=16, decimal_places=2)))})
    return {
        'cash': books.account_balance(organization, books.CASH) + books.account_balance(organization, books.BANK),
        'receivable': books.account_balance(organization, books.RECEIVABLE),
        'payable': books.account_balance(organization, books.PAYABLE),
        'profit': {'value': profit['net_profit'], 'previous': before, 'change': _change(profit['net_profit'], before),
                   'income': profit['total_income'], 'expenses': profit['total_expenses']},
        'monthly': series,
        'bills': {'open': bills.count(), 'overdue': overdue.count()},
    }


# ---------------------------------------------------------------------------
# HR
# ---------------------------------------------------------------------------
def _hr(user, organization, today, attention):
    from HR.models import Attendance, Employee, LeaveRequest, PayrollRun

    if not _org_wide(user, 'hr.employee.view'):
        return None
    people = Employee.objects.filter(organization=organization, active=True)
    joined = people.filter(hire_date__gte=_month_start(today)).count()
    departments = list(people.values('department__name').annotate(count=Count('id')).order_by('-count')[:6])
    section = {
        'headcount': people.count(), 'joined_this_month': joined,
        'departments': [{'name': r['department__name'] or 'No department', 'value': r['count']} for r in departments],
    }
    todays = Attendance.objects.filter(organization=organization, work_date=today)
    section['today'] = {'present': todays.filter(status__in=(Attendance.PRESENT, Attendance.HALF_DAY)).count(),
                        'absent': todays.filter(status=Attendance.ABSENT).count(), 'on_leave': todays.filter(status=Attendance.LEAVE).count()}
    if _org_wide(user, 'hr.asset.view'):
        from HR.models import Asset
        assets = Asset.objects.for_organization(organization)
        section['assets'] = {'assigned': assets.filter(status=Asset.ASSIGNED).count(), 'available': assets.filter(status=Asset.AVAILABLE).count(),
                             'in_repair': assets.filter(status=Asset.IN_REPAIR).count()}
    if _org_wide(user, 'hr.leave.view'):
        pending = LeaveRequest.objects.for_organization(organization).filter(status=LeaveRequest.PENDING).count()
        section['pending_leave'] = pending
        if pending and get_scope(user, 'hr.leave.approve') is not None:
            attention.append({'level': 'warning', 'href': '/hr/leave/?status=pending', 'text': f'{pending} leave request(s) waiting for a decision'})
    if _org_wide(user, 'hr.payroll.view'):
        last = PayrollRun.objects.for_organization(organization).exclude(status=PayrollRun.CANCELLED).order_by('-period_year', '-period_month').first()
        section['payroll'] = ({'number': last.number, 'id': last.pk, 'period': last.period_start.strftime('%B %Y'), 'status': last.status,
                               'status_label': last.get_status_display(), 'net': last.total_net} if last else None)
        previous = _month_start(today, 1)
        if people.filter(basic_salary__gt=0).exists() and not PayrollRun.objects.for_organization(organization).filter(
                period_year=previous.year, period_month=previous.month).exclude(status=PayrollRun.CANCELLED).exists():
            attention.append({'level': 'info', 'href': '/hr/payroll/', 'text': f"Payroll for {previous.strftime('%B %Y')} has not been run"})
        elif last and last.status == PayrollRun.APPROVED:
            attention.append({'level': 'warning', 'href': f'/hr/payroll/{last.pk}/', 'text': f'Payroll {last.number} is approved but not paid yet', 'amount': last.total_net})
    return section


# ---------------------------------------------------------------------------
# Production
# ---------------------------------------------------------------------------
def _production(user, organization, today, attention):
    from Production import services as production
    from Production.models import WorkOrder

    if not _org_wide(user, 'production.workorder.view'):
        return None
    orders = WorkOrder.objects.for_organization(organization)
    open_orders = orders.filter(status__in=WorkOrder.OPEN)
    late = open_orders.filter(due_date__lt=today)
    finished = orders.filter(status=WorkOrder.COMPLETED, completed_at__date__gte=_month_start(today))
    section = {
        'in_progress': orders.filter(status=WorkOrder.IN_PROGRESS).count(), 'released': orders.filter(status=WorkOrder.RELEASED).count(),
        'draft': orders.filter(status=WorkOrder.DRAFT).count(), 'late': late.count(),
        'completed_this_month': finished.count(), 'units_this_month': _total(finished, 'produced_quantity'),
        'recent': [{'id': o.pk, 'number': o.number, 'item': o.item.name, 'unit': o.item.unit, 'quantity': o.quantity, 'produced': o.produced_quantity,
                    'status': o.status, 'status_label': o.get_status_display(), 'due_date': o.due_date}
                   for o in open_orders.select_related('item').order_by('due_date', 'id')[:5]],
    }
    if section['late']:
        attention.append({'level': 'warning', 'href': '/production/work-orders/?late=true', 'text': f"{section['late']} work order(s) past their due date"})
    if get_scope(user, 'production.report.view') is not None:
        short = [row for row in production.material_requirements(organization) if row['short'] > 0]
        section['short_materials'] = len(short)
        if short:
            attention.append({'level': 'warning', 'href': '/production/reports/materials/', 'text': f'{len(short)} material(s) short for open work orders'})
    return section


# ---------------------------------------------------------------------------
def build_dashboard(user, organization):
    today = timezone.localdate()
    enabled = get_enabled_module_keys(organization)
    attention = []
    sections = {}
    builders = (('sales', _sales), ('procurement', _procurement), ('production', _production), ('inventory', _inventory),
                ('finance', _finance), ('hr', _hr))
    for key, build in builders:
        if key in enabled:
            sections[key] = build(user, organization, today, attention)
    order = {'danger': 0, 'warning': 1, 'info': 2}
    from AccessControl.services import has_permission as _can
    if _can(user, 'core.task.view'):
        from Core.models import Task
        mine = Task.objects.filter(organization=organization, assignees__user=user, status__in=(Task.OPEN, Task.IN_PROGRESS))
        late = mine.filter(due_date__lt=today).distinct().count()
        today_count = mine.filter(due_date=today).distinct().count()
        if late:
            attention.append({'level': 'danger', 'href': '/tasks/', 'text': f'{late} task(s) of yours are overdue'})
        if today_count:
            attention.append({'level': 'warning', 'href': '/tasks/', 'text': f'{today_count} task(s) of yours are due today'})
    from Core.approvals import waiting_for
    waiting = waiting_for(user).count()
    if waiting:
        attention.append({'level': 'warning', 'href': '/approvals/', 'text': f'{waiting} document(s) waiting for your approval'})
    attention.sort(key=lambda row: order[row['level']])
    return {'date': today.isoformat(), 'sections': sections, 'attention': attention}
