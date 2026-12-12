"""Notifications: short messages for people about things that need them, shown behind the bell."""
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from AccessControl.constants import WILDCARD
from AccessControl.models import Membership
from utils import events

from .models import Notification


def users_with_permission(organization, code):
    """Active users whose roles grant `code` (directly or through full access)."""
    ids = (Membership.objects.filter(organization=organization, active=True, user__is_active=True, roles__active=True,
                                     roles__role_permissions__permission__code__in=[code, WILDCARD])
           .values_list('user_id', flat=True).distinct())
    from django.contrib.auth import get_user_model
    return list(get_user_model().objects.filter(pk__in=list(ids)))


def notify(organization, users, title, *, body='', link='', level=Notification.INFO, kind='', dedupe_key='', exclude=None):
    """Sends one notification to each user. A repeat of the same dedupe_key is not sent twice."""
    sent = 0
    seen = set()
    for user in users:
        if user is None or user.pk in seen or (exclude is not None and user.pk == exclude.pk):
            continue
        seen.add(user.pk)
        if dedupe_key and Notification.objects.filter(user=user, dedupe_key=dedupe_key).exists():
            continue
        Notification.objects.create(organization=organization, user=user, title=title[:200], body=body[:300], link=link[:300],
                                    level=level, kind=kind, dedupe_key=dedupe_key)
        sent += 1
    return sent


def unread_count(user):
    return Notification.objects.filter(user=user, read_at__isnull=True).count()


def mark_read(user, notification_id=None):
    rows = Notification.objects.filter(user=user, read_at__isnull=True)
    if notification_id is not None:
        rows = rows.filter(pk=notification_id)
    return rows.update(read_at=timezone.now())


# ---------------------------------------------------------------------------
# What the other modules tell us about
# ---------------------------------------------------------------------------
@events.on('procurement.request_submitted')
def request_submitted(purchase_request, user, **kwargs):
    from utils.approvals import requires_approval
    if requires_approval('procurement.request', purchase_request):
        return                                            # the approval workflow notifies its own approvers
    organization = purchase_request.organization
    notify(organization, users_with_permission(organization, 'procurement.request.approve'),
           f'Purchase request {purchase_request.number} is waiting', body=f'Submitted by {user.get_full_name() or user.email}.',
           link=f'/procurement/requests/{purchase_request.pk}/', level=Notification.WARNING, kind='procurement.request',
           dedupe_key=f'request-{purchase_request.pk}-submitted', exclude=user)


@events.on('hr.leave_requested')
def leave_requested(leave, user, **kwargs):
    from utils.approvals import requires_approval
    if leave.status != 'pending':
        return
    if requires_approval('hr.leave', leave):
        from . import approvals
        from .targets import get_target
        approvals.auto_submit(get_target('hr.leave'), leave, user)     # its approvers are told by the workflow
        return
    organization = leave.organization
    notify(organization, users_with_permission(organization, 'hr.leave.approve'),
           f'{leave.employee.full_name} asked for leave', body=f'{leave.leave_type.name}, {leave.start_date} to {leave.end_date} ({leave.days} days).',
           link='/hr/leave/?status=pending', level=Notification.WARNING, kind='hr.leave', dedupe_key=f'leave-{leave.pk}-requested', exclude=user)


@events.on('hr.leave_decided')
def leave_decided(leave, user, **kwargs):
    approved = leave.status == 'approved'
    people = [leave.employee.user, leave.created_by]
    notify(leave.organization, people, f'Your leave was {"approved" if approved else "rejected"}',
           body=f'{leave.leave_type.name}, {leave.start_date} to {leave.end_date}.' + (f' {leave.decision_note}' if leave.decision_note else ''),
           link='/hr/leave/', level=Notification.SUCCESS if approved else Notification.DANGER, kind='hr.leave',
           dedupe_key=f'leave-{leave.pk}-{leave.status}', exclude=user)


@events.on('hr.asset_assigned')
def asset_assigned(asset, employee, user, **kwargs):
    notify(asset.organization, [employee.user], f'{asset.name} was assigned to you', body=f'Asset tag {asset.number}.',
           link=f'/hr/assets/{asset.pk}/', kind='hr.asset', exclude=user)


@events.on('hr.payroll_approved')
def payroll_approved(run, user, **kwargs):
    organization = run.organization
    notify(organization, users_with_permission(organization, 'hr.payroll.pay'), f'Payroll {run.number} is approved and ready to pay',
           link=f'/hr/payroll/{run.pk}/', level=Notification.WARNING, kind='hr.payroll', dedupe_key=f'payroll-{run.pk}-approved', exclude=user)


# ---------------------------------------------------------------------------
# Reminders, for a daily scheduled run (python manage.py send_reminders)
# ---------------------------------------------------------------------------
def send_reminders(organization):
    """Tells the right people about overdue invoices, bills falling due and low stock. Safe to run often."""
    from AccessControl.services import get_enabled_module_keys
    modules = get_enabled_module_keys(organization)
    today = timezone.localdate()
    sent = 0

    if 'sales' in modules:
        from Sales.models import SalesInvoice
        overdue = SalesInvoice.objects.filter(organization=organization, status__in=SalesInvoice.OPEN, due_date__lt=today).count()
        if overdue:
            sent += notify(organization, users_with_permission(organization, 'sales.invoice.view'),
                           f'{overdue} invoice{"s" if overdue != 1 else ""} overdue', body='Customers have passed the due date.',
                           link='/sales/invoices/?overdue=true', level=Notification.DANGER, kind='reminder.invoices',
                           dedupe_key=f'reminder-invoices-{today}-{overdue}')
    if 'finance' in modules:
        from Finance.models import Bill
        soon = Bill.objects.filter(organization=organization, status__in=Bill.OPEN, due_date__lte=today + timedelta(days=3)).count()
        if soon:
            sent += notify(organization, users_with_permission(organization, 'finance.bill.view'),
                           f'{soon} bill{"s" if soon != 1 else ""} due within 3 days', link='/finance/bills/', level=Notification.WARNING,
                           kind='reminder.bills', dedupe_key=f'reminder-bills-{today}-{soon}')
    if 'inventory' in modules:
        from django.db.models import F, Sum
        from Inventory.models import Item
        low = (Item.objects.filter(organization=organization, active=True, reorder_level__gt=0)
               .annotate(on_hand=Sum('balances__quantity')).filter(Q(on_hand__lte=F('reorder_level')) | Q(on_hand__isnull=True)).count())
        if low:
            sent += notify(organization, users_with_permission(organization, 'inventory.stock.view'),
                           f'{low} item{"s" if low != 1 else ""} at or below the reorder level', link='/inventory/stock/',
                           level=Notification.WARNING, kind='reminder.stock', dedupe_key=f'reminder-stock-{today}-{low}')
    from .models import Task, TaskAssignee
    due = TaskAssignee.objects.filter(task__organization=organization, task__status__in=(Task.OPEN, Task.IN_PROGRESS), task__due_date__lte=today)
    for assignment in due.select_related('task', 'user'):
        late = assignment.task.due_date < today
        sent += notify(organization, [assignment.user], f'Task {"overdue" if late else "due today"}: {assignment.task.title}',
                       body=f'{assignment.task.number}, due {assignment.task.due_date}.', link=f'/tasks/{assignment.task.pk}/',
                       level=Notification.DANGER if late else Notification.WARNING, kind='reminder.task',
                       dedupe_key=f'reminder-task-{assignment.task.pk}-{assignment.user_id}-{today}')
    return sent
