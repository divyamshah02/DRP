"""Tasks: one person asks others to do something, optionally about records in the system.

  open -> in progress -> done      (done and cancelled tasks can be reopened)
Who can see a task: the person who made it, the people it was given to, and anyone who may manage every task.
Records a task is about are checked against what the person adding them may see, and files are attached
with the same document library as everything else (see Core.files)."""
from datetime import date

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from AccessControl.models import Membership
from AccessControl.services import has_permission, require_organization
from Organization.numbering import next_number
from utils.exceptions import ServiceError

from . import files
from .models import Notification, Task, TaskAssignee, TaskComment, TaskLink
from .notifications import notify

TRANSITIONS = {
    Task.OPEN: (Task.IN_PROGRESS, Task.DONE, Task.CANCELLED),
    Task.IN_PROGRESS: (Task.OPEN, Task.DONE, Task.CANCELLED),
    Task.DONE: (Task.OPEN,),
    Task.CANCELLED: (Task.OPEN,),
}

# What a task can be about: (API path, what to call it, the page to open, and whether the page is the record's own).
LINKABLE = [
    ('procurement-api/vendors', 'Vendor', '/procurement/vendors/', False),
    ('procurement-api/requests', 'Purchase request', '/procurement/requests/{id}/', True),
    ('procurement-api/quotations', 'Vendor quotation', '/procurement/quotations/{id}/', True),
    ('procurement-api/orders', 'Purchase order', '/procurement/orders/{id}/', True),
    ('procurement-api/receipts', 'Goods receipt (GRN)', '/procurement/receipts/{id}/', True),
    ('procurement-api/returns', 'Purchase return', '/procurement/returns/{id}/', True),
    ('inventory-api/items', 'Item', '/inventory/items/', False),
    ('inventory-api/entries', 'Stock inward, outward or transfer', '/inventory/entries/{id}/', True),
    ('sales-api/customers', 'Customer', '/sales/customers/', False),
    ('sales-api/quotations', 'Sales quotation', '/sales/quotations/{id}/', True),
    ('sales-api/orders', 'Sales order', '/sales/orders/{id}/', True),
    ('sales-api/deliveries', 'Delivery challan', '/sales/deliveries/{id}/', True),
    ('sales-api/invoices', 'Sales invoice', '/sales/invoices/{id}/', True),
    ('sales-api/returns', 'Sales return', '/sales/returns/{id}/', True),
    ('sales-api/credit-notes', 'Credit note', '/sales/credit-notes/{id}/', True),
    ('finance-api/bills', 'Bill', '/finance/bills/{id}/', True),
    ('finance-api/journals', 'Journal entry', '/finance/journals/{id}/', True),
    ('hr-api/employees', 'Employee', '/hr/employees/{id}/', True),
    ('hr-api/assets', 'Asset', '/hr/assets/{id}/', True),
    ('production-api/work-orders', 'Production card', '/production/work-orders/{id}/', True),
    ('production-api/boms', 'Bill of materials', '/production/boms/{id}/', True),
]
LINK_INFO = {path: (label, url, own) for path, label, url, own in LINKABLE}
SEARCH_FIELDS = ('number', 'code', 'sku', 'name', 'full_name', 'title', 'email')


# ---------------------------------------------------------------------------
# Who may do what
# ---------------------------------------------------------------------------
def is_involved(user, task):
    return task.created_by_id == user.pk or task.assignees.filter(user=user).exists()


def can_edit(user, task):
    return task.created_by_id == user.pk or has_permission(user, 'core.task.manage')


def can_change_status(user, task):
    return is_involved(user, task) or has_permission(user, 'core.task.manage')


def visible(user, organization):
    return Task.visible_for(user, Task.objects.filter(organization=organization))


def get_task(user, organization, pk):
    task = visible(user, organization).filter(pk=pk).first()
    if task is None:
        raise ServiceError('Task not found.', 404)
    return task


# ---------------------------------------------------------------------------
# Creating and changing
# ---------------------------------------------------------------------------
def _assignees(organization, ids):
    ids = [int(i) for i in (ids or [])]
    if len(set(ids)) > 20:
        raise ServiceError('A task can be given to up to 20 people.')
    people = list(get_user_model().objects.filter(pk__in=ids, is_active=True, membership__organization=organization, membership__active=True).distinct())
    if len(people) != len(set(ids)):
        raise ServiceError('One of the people you chose is not available. Choose again.')
    return people


def _clean(data, partial=False):
    out = {}
    if 'title' in data or not partial:
        title = (data.get('title') or '').strip()
        if not title:
            raise ServiceError('Give the task a title.')
        out['title'] = title[:200]
    if 'description' in data:
        out['description'] = (data.get('description') or '')[:5000]
    if 'priority' in data:
        if data['priority'] not in dict(Task.PRIORITY_CHOICES):
            raise ServiceError('Choose a priority.')
        out['priority'] = data['priority']
    if 'due_date' in data:
        due = data['due_date']
        if due is not None and not isinstance(due, date):
            raise ServiceError('Enter the due date as a date.')
        out['due_date'] = due
    return out


def _link_record(user, organization, task, link_type, link_id):
    info = LINK_INFO.get(link_type)
    if info is None:
        raise ServiceError('That kind of record cannot be linked.')
    record = files.linked_record(user, organization, link_type, link_id)
    label, page, own = info
    TaskLink.objects.get_or_create(task=task, link_type=link_type, link_id=record.pk, defaults={
        'label': files.record_label(record), 'kind_label': label, 'url': page.format(id=record.pk) if own else page})


@transaction.atomic
def create_task(organization, user, data):
    if not has_permission(user, 'core.task.create'):
        raise ServiceError('You do not have permission to create tasks.', 403)
    values = _clean(data)
    people = _assignees(organization, data.get('assignee_ids'))
    if not people:
        people = [user]                                       # a task with nobody on it is for yourself
    if len(data.get('links') or []) > 20:
        raise ServiceError('A task can be about up to 20 records.')
    task = Task.objects.create(organization=organization, number=next_number(organization, 'core.task', 'TSK', yearly=False), created_by=user, **values)
    TaskAssignee.objects.bulk_create([TaskAssignee(task=task, user=p) for p in people])
    for link in data.get('links') or []:
        _link_record(user, organization, task, link.get('type'), int(link.get('id') or 0))
    _tell(task, people, user, f'{user.get_full_name() or user.email} gave you a task', task.title)
    return task


def _tell(task, people, actor, title, body=''):
    notify(task.organization, people, title, body=body, link=f'/tasks/{task.pk}/', level=Notification.INFO, kind='task', exclude=actor)


@transaction.atomic
def update_task(task, user, data):
    task = Task.objects.select_for_update().get(pk=task.pk)
    if not can_edit(user, task):
        raise ServiceError('Only the person who made the task can change it.', 403)
    for field, value in _clean(data, partial=True).items():
        setattr(task, field, value)
    task.save()
    if 'assignee_ids' in data:
        people = _assignees(task.organization, data['assignee_ids']) or [task.created_by]
        before = set(task.assignees.values_list('user_id', flat=True))
        task.assignees.exclude(user__in=people).delete()
        for person in people:
            TaskAssignee.objects.get_or_create(task=task, user=person)
        _tell(task, [p for p in people if p.pk not in before], user, f'{user.get_full_name() or user.email} gave you a task', task.title)
    return task


@transaction.atomic
def change_status(task, user, status):
    task = Task.objects.select_for_update().get(pk=task.pk)
    if not can_change_status(user, task):
        raise ServiceError('Only people on the task can change its status.', 403)
    if status not in TRANSITIONS.get(task.status, ()):
        raise ServiceError(f'A task that is {task.get_status_display().lower()} cannot be moved to that status.')
    task.status = status
    if status == Task.DONE:
        task.completed_at, task.completed_by = timezone.now(), user
    elif status == Task.OPEN:
        task.completed_at = task.completed_by = None
    task.save()
    if status in (Task.DONE, Task.CANCELLED):
        word = 'finished' if status == Task.DONE else 'cancelled'
        _tell(task, [task.created_by] + [a.user for a in task.assignees.select_related('user')], user,
              f'{user.get_full_name() or user.email} {word} a task', task.title)
    return task


@transaction.atomic
def add_link(task, user, link_type, link_id):
    if not can_edit(user, task):
        raise ServiceError('Only the person who made the task can change what it is about.', 403)
    if task.links.count() >= 20:
        raise ServiceError('A task can be about up to 20 records.')
    _link_record(user, task.organization, task, link_type, int(link_id or 0))
    return task


def remove_link(task, user, link_id):
    if not can_edit(user, task):
        raise ServiceError('Only the person who made the task can change what it is about.', 403)
    deleted, _ = task.links.filter(pk=link_id).delete()
    if not deleted:
        raise ServiceError('That link is not on this task.', 404)
    return task


@transaction.atomic
def add_comment(task, user, body):
    body = (body or '').strip()
    if not body:
        raise ServiceError('Write a comment first.')
    comment = TaskComment.objects.create(task=task, user=user, body=body[:1000])
    _tell(task, [task.created_by] + [a.user for a in task.assignees.select_related('user')], user,
          f'{user.get_full_name() or user.email} commented on a task', f'{task.title}: {body[:120]}')
    return comment


# ---------------------------------------------------------------------------
# Finding records to link
# ---------------------------------------------------------------------------
def link_types(user):
    """The kinds of record this person can link: those whose module is on and whose list they may see."""
    from AccessControl.services import get_enabled_module_keys, get_user_organization
    organization = get_user_organization(user)
    modules = get_enabled_module_keys(organization)
    types = []
    for path, label, _, _ in LINKABLE:
        target = files.resolve_link(path)
        if target and path.split('-')[0] in modules and has_permission(user, target[1]):
            types.append({'type': path, 'label': label})
    return types


def search_records(user, organization, link_type, text):
    if link_type not in LINK_INFO:
        raise ServiceError('That kind of record cannot be linked.')
    from AccessControl.services import apply_scope
    model, permission, owner = files.resolve_link(link_type)
    if not has_permission(user, permission):
        raise ServiceError('You cannot look up that kind of record.', 403)
    queryset = apply_scope(user, model.objects.filter(organization=organization), permission, owner_field=owner, branch_field=None, department_field=None)
    text = (text or '').strip()
    if text:
        field_names = {f.name for f in model._meta.concrete_fields}
        query = Q()
        for name in SEARCH_FIELDS:
            if name in field_names:
                query |= Q(**{f'{name}__icontains': text})
        if 'first_name' in field_names:
            query |= Q(first_name__icontains=text) | Q(last_name__icontains=text)
        queryset = queryset.filter(query)
    return [{'id': r.pk, 'label': files.record_label(r)} for r in queryset.order_by('-id')[:20]]


def people_choices(organization):
    rows = (Membership.objects.filter(organization=organization, active=True, user__is_active=True).select_related('user').order_by('user__first_name', 'user__email'))
    return [{'id': m.user_id, 'name': m.user.get_full_name() or m.user.email} for m in rows]
