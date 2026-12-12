import os
import uuid

from django.conf import settings
from django.db import models

from utils.models import TenantModel


# ---------------------------------------------------------------------------
# Audit log
# ---------------------------------------------------------------------------
class AuditEntry(models.Model):
    """What happened, to which record, who did it and from where. Written automatically and never edited."""

    CREATED, UPDATED, DELETED, SIGNED_IN, SIGNED_OUT, SIGN_IN_FAILED, OTHER = (
        'created', 'updated', 'deleted', 'signed_in', 'signed_out', 'sign_in_failed', 'other')
    ACTION_CHOICES = [(CREATED, 'Created'), (UPDATED, 'Changed'), (DELETED, 'Deleted'), (SIGNED_IN, 'Signed in'),
                      (SIGNED_OUT, 'Signed out'), (SIGN_IN_FAILED, 'Failed sign-in'), (OTHER, 'Other')]

    organization = models.ForeignKey('Organization.Organization', on_delete=models.CASCADE, related_name='+')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    user_label = models.CharField(max_length=254, blank=True, help_text='Who it was, kept even if the account is removed.')
    action = models.CharField(max_length=16, choices=ACTION_CHOICES)
    model_label = models.CharField(max_length=60, blank=True, help_text='For example Sales.SalesInvoice.')
    model_name = models.CharField(max_length=80, blank=True)
    object_id = models.CharField(max_length=40, blank=True)
    object_repr = models.CharField(max_length=200, blank=True)
    summary = models.CharField(max_length=300, blank=True)
    changes = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']
        indexes = [models.Index(fields=['organization', '-id']), models.Index(fields=['organization', 'model_label', 'object_id'])]


# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------
class Notification(models.Model):
    INFO, SUCCESS, WARNING, DANGER = 'info', 'success', 'warning', 'danger'
    LEVEL_CHOICES = [(INFO, 'Info'), (SUCCESS, 'Success'), (WARNING, 'Warning'), (DANGER, 'Urgent')]

    organization = models.ForeignKey('Organization.Organization', on_delete=models.CASCADE, related_name='+')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notifications')
    title = models.CharField(max_length=200)
    body = models.CharField(max_length=300, blank=True)
    link = models.CharField(max_length=300, blank=True)
    level = models.CharField(max_length=8, choices=LEVEL_CHOICES, default=INFO)
    kind = models.CharField(max_length=40, blank=True, help_text='What produced it, so repeats can be avoided.')
    dedupe_key = models.CharField(max_length=120, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']
        indexes = [models.Index(fields=['user', 'read_at', '-id'])]


# ---------------------------------------------------------------------------
# Approval workflows
# ---------------------------------------------------------------------------
class ApprovalFlow(TenantModel):
    """Who must sign a kind of document off before it can go ahead."""

    name = models.CharField(max_length=120)
    doc_type = models.CharField(max_length=40, help_text='For example procurement.order.')
    min_amount = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True,
                                     help_text='Only documents of at least this amount need it. Empty means every document.')
    allow_self_approval = models.BooleanField(default=False, help_text='Let the person who asked also approve.')
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['doc_type', '-min_amount', 'name']
        constraints = [models.UniqueConstraint(fields=['organization', 'name'], name='uniq_approval_flow_name')]

    def __str__(self):
        return self.name


class ApprovalFlowStep(models.Model):
    flow = models.ForeignKey(ApprovalFlow, on_delete=models.CASCADE, related_name='steps')
    position = models.PositiveSmallIntegerField()
    role = models.ForeignKey('AccessControl.Role', null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='+')

    class Meta:
        ordering = ['position']
        constraints = [models.UniqueConstraint(fields=['flow', 'position'], name='uniq_flow_step_position')]


class ApprovalRequest(TenantModel):
    PENDING, APPROVED, REJECTED, CANCELLED = 'pending', 'approved', 'rejected', 'cancelled'
    STATUS_CHOICES = [(PENDING, 'Waiting'), (APPROVED, 'Approved'), (REJECTED, 'Rejected'), (CANCELLED, 'Cancelled')]

    flow = models.ForeignKey(ApprovalFlow, null=True, blank=True, on_delete=models.SET_NULL, related_name='requests')
    flow_name = models.CharField(max_length=120)
    allow_self_approval = models.BooleanField(default=False)
    doc_type = models.CharField(max_length=40)
    object_id = models.PositiveIntegerField()
    doc_number = models.CharField(max_length=60)
    doc_title = models.CharField(max_length=200, blank=True)
    doc_url = models.CharField(max_length=200, blank=True)
    amount = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    note = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=PENDING)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-id']
        indexes = [models.Index(fields=['organization', 'doc_type', 'object_id'])]

    def __str__(self):
        return f'approval of {self.doc_number}'


class ApprovalStep(models.Model):
    """One step of a request, copied from the flow when it was sent so later edits to the flow do not change it."""

    WAITING, APPROVED, REJECTED = 'waiting', 'approved', 'rejected'

    request = models.ForeignKey(ApprovalRequest, on_delete=models.CASCADE, related_name='steps')
    position = models.PositiveSmallIntegerField()
    role = models.ForeignKey('AccessControl.Role', null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    label = models.CharField(max_length=150)
    decision = models.CharField(max_length=10, default=WAITING)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    decided_at = models.DateTimeField(null=True, blank=True)
    comment = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ['position']


# ---------------------------------------------------------------------------
# Document management
# ---------------------------------------------------------------------------
def _stored_path(instance, filename):
    extension = os.path.splitext(filename)[1].lower()
    return f'files/{instance.organization_id}/{uuid.uuid4().hex}{extension}'


def _version_path(instance, filename):
    extension = os.path.splitext(filename)[1].lower()
    return f'files/{instance.stored_file.organization_id}/{uuid.uuid4().hex}{extension}'


class StoredFile(TenantModel):
    """A file in the company library, or attached to a record (an invoice, an order, an employee...)."""

    title = models.CharField(max_length=200)
    description = models.CharField(max_length=500, blank=True)
    category = models.CharField(max_length=80, blank=True)
    link_type = models.CharField(max_length=60, blank=True, help_text='Which kind of record it is attached to, if any.')
    link_id = models.PositiveIntegerField(null=True, blank=True)
    link_label = models.CharField(max_length=120, blank=True)
    link_url = models.CharField(max_length=200, blank=True)
    current_version = models.PositiveSmallIntegerField(default=1)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')

    class Meta:
        ordering = ['-id']
        indexes = [models.Index(fields=['organization', 'link_type', 'link_id'])]

    def __str__(self):
        return self.title


class FileVersion(models.Model):
    stored_file = models.ForeignKey(StoredFile, on_delete=models.CASCADE, related_name='versions')
    number = models.PositiveSmallIntegerField()
    file = models.FileField(upload_to=_version_path)
    original_name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=100, blank=True)
    size = models.PositiveIntegerField(default=0)
    note = models.CharField(max_length=255, blank=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-number']
        constraints = [models.UniqueConstraint(fields=['stored_file', 'number'], name='uniq_file_version')]


# ---------------------------------------------------------------------------
# Bulk import
# ---------------------------------------------------------------------------
def _import_path(instance, filename):
    return f'imports/{instance.organization_id}/{uuid.uuid4().hex}.xlsx'


class ImportJob(TenantModel):
    """An uploaded spreadsheet: first checked row by row, then (if the user chooses) imported."""

    CHECKED, IMPORTED = 'checked', 'imported'

    kind = models.CharField(max_length=30)
    file = models.FileField(upload_to=_import_path)
    original_name = models.CharField(max_length=255)
    status = models.CharField(max_length=10, default=CHECKED)
    total_rows = models.PositiveIntegerField(default=0)
    ready_rows = models.PositiveIntegerField(default=0)
    imported_rows = models.PositiveIntegerField(default=0)
    results = models.JSONField(default=list, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')

    class Meta:
        ordering = ['-id']


# ---------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------
class Task(TenantModel):
    """Something one person asks one or more people to do, optionally about records in the system."""

    OPEN, IN_PROGRESS, DONE, CANCELLED = 'open', 'in_progress', 'done', 'cancelled'
    STATUS_CHOICES = [(OPEN, 'To do'), (IN_PROGRESS, 'In progress'), (DONE, 'Done'), (CANCELLED, 'Cancelled')]
    LOW, NORMAL, HIGH, URGENT = 'low', 'normal', 'high', 'urgent'
    PRIORITY_CHOICES = [(LOW, 'Low'), (NORMAL, 'Normal'), (HIGH, 'High'), (URGENT, 'Urgent')]

    number = models.CharField(max_length=30)
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    priority = models.CharField(max_length=8, choices=PRIORITY_CHOICES, default=NORMAL)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=OPEN)
    due_date = models.DateField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    completed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')

    class Meta:
        ordering = ['-id']
        constraints = [models.UniqueConstraint(fields=['organization', 'number'], name='uniq_task_number')]
        indexes = [models.Index(fields=['organization', 'status', 'due_date'])]

    def __str__(self):
        return f'{self.number} {self.title}'

    def get_status_display(self):
        return dict(self.STATUS_CHOICES).get(self.status, self.status)

    @classmethod
    def visible_for(cls, user, queryset):
        """People see the tasks they made or were given, unless they may manage every task."""
        from AccessControl.services import has_permission
        if has_permission(user, 'core.task.manage'):
            return queryset
        return queryset.filter(models.Q(created_by=user) | models.Q(assignees__user=user)).distinct()


class TaskAssignee(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='assignees')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')

    class Meta:
        constraints = [models.UniqueConstraint(fields=['task', 'user'], name='uniq_task_assignee')]
        ordering = ['id']


class TaskLink(models.Model):
    """A record in the system the task is about: an invoice, a vendor, a GRN, an employee, a production card..."""

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='links')
    link_type = models.CharField(max_length=60)
    link_id = models.PositiveIntegerField()
    label = models.CharField(max_length=200)
    kind_label = models.CharField(max_length=60)
    url = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['task', 'link_type', 'link_id'], name='uniq_task_link')]
        ordering = ['id']


class TaskComment(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='comments')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    body = models.CharField(max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']
