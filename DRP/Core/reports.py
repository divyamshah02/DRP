"""The management summary: the key figures of every module the reader may see, for a period.
Each section appears only when its module is on and the user can see that module's data company-wide."""
from decimal import Decimal

from django.db.models import Count, Sum
from django.utils import timezone

from AccessControl.constants import SCOPE_ORGANIZATION
from AccessControl.services import get_enabled_module_keys, get_scope

ZERO = Decimal('0')


def _wide(user, code):
    return get_scope(user, code) == SCOPE_ORGANIZATION


def management_summary(organization, user, date_from, date_to):
    modules = get_enabled_module_keys(organization)
    today = timezone.localdate()
    out = {'date_from': date_from, 'date_to': date_to, 'sections': {}}

    if 'sales' in modules and _wide(user, 'sales.invoice.view'):
        from Sales.models import CreditNote, InvoicePayment, SalesInvoice, SalesOrder
        invoices = SalesInvoice.objects.filter(organization=organization, status__in=(
            SalesInvoice.ISSUED, SalesInvoice.PARTIAL, SalesInvoice.PAID, SalesInvoice.CREDITED), invoice_date__range=(date_from, date_to))
        issued = invoices.aggregate(total=Sum('total'), count=Count('id'))
        credits = CreditNote.objects.filter(organization=organization, status=CreditNote.ISSUED, credit_date__range=(date_from, date_to)).aggregate(total=Sum('total'))
        collected = InvoicePayment.objects.filter(invoice__organization=organization, payment_date__range=(date_from, date_to)).aggregate(total=Sum('amount'))
        open_invoices = SalesInvoice.objects.filter(organization=organization, status__in=SalesInvoice.OPEN)
        owed = sum((i.balance for i in open_invoices), ZERO)
        overdue = sum((i.balance for i in open_invoices if i.due_date and i.due_date < today), ZERO)
        orders = SalesOrder.objects.filter(organization=organization, confirmed_at__date__range=(date_from, date_to)).aggregate(total=Sum('total'), count=Count('id'))
        out['sections']['sales'] = {
            'invoiced': issued['total'] or ZERO, 'invoice_count': issued['count'], 'credited': credits['total'] or ZERO,
            'collected': collected['total'] or ZERO, 'owed': owed, 'overdue': overdue,
            'orders_confirmed': orders['count'], 'orders_value': orders['total'] or ZERO}

    if 'procurement' in modules and _wide(user, 'procurement.order.view'):
        from Procurement.models import PurchaseOrder
        orders = PurchaseOrder.objects.filter(organization=organization, approved_at__date__range=(date_from, date_to)).aggregate(total=Sum('total'), count=Count('id'))
        open_orders = PurchaseOrder.objects.filter(organization=organization, status__in=(PurchaseOrder.APPROVED, PurchaseOrder.PARTIAL))
        out['sections']['procurement'] = {
            'ordered': orders['total'] or ZERO, 'order_count': orders['count'], 'open_orders': open_orders.count(),
            'open_value': open_orders.aggregate(total=Sum('total'))['total'] or ZERO}

    if 'finance' in modules and _wide(user, 'finance.report.view'):
        from Finance import services as finance
        statement = finance.income_statement(organization, date_from, date_to)
        out['sections']['finance'] = {
            'income': statement['total_income'], 'expenses': statement['total_expenses'], 'net_profit': statement['net_profit'],
            'cash': finance.account_balance(organization, finance.CASH, date_to) + finance.account_balance(organization, finance.BANK, date_to),
            'receivable': finance.account_balance(organization, finance.RECEIVABLE, date_to),
            'payable': finance.account_balance(organization, finance.PAYABLE, date_to)}

    if 'inventory' in modules and _wide(user, 'inventory.stock.view'):
        from Inventory.models import Item, StockBalance
        value = sum((b.quantity * b.avg_cost for b in StockBalance.objects.filter(organization=organization, quantity__gt=0)), ZERO)
        out['sections']['inventory'] = {'stock_value': value, 'items': Item.objects.filter(organization=organization, active=True).count()}

    if 'hr' in modules and _wide(user, 'hr.employee.view'):
        from HR.models import Employee, LeaveRequest, PayrollRun
        payroll = PayrollRun.objects.filter(organization=organization, period_end__range=(date_from, date_to)).exclude(status=PayrollRun.CANCELLED)
        leave = LeaveRequest.objects.filter(organization=organization, status=LeaveRequest.APPROVED, start_date__range=(date_from, date_to)).aggregate(days=Sum('days'))
        section = {'headcount': Employee.objects.filter(organization=organization, active=True).count(), 'leave_days': leave['days'] or ZERO}
        if _wide(user, 'hr.payroll.view'):
            section['payroll_net'] = payroll.aggregate(total=Sum('total_net'))['total'] or ZERO
        out['sections']['hr'] = section

    if 'production' in modules and _wide(user, 'production.workorder.view'):
        from Production.models import WorkOrder
        done = WorkOrder.objects.filter(organization=organization, status=WorkOrder.COMPLETED, completed_at__date__range=(date_from, date_to))
        out['sections']['production'] = {
            'completed': done.count(), 'units': done.aggregate(total=Sum('produced_quantity'))['total'] or ZERO,
            'in_progress': WorkOrder.objects.filter(organization=organization, status__in=(WorkOrder.RELEASED, WorkOrder.IN_PROGRESS)).count()}
    return out
