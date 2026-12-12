from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from utils.models import TenantModel

from .constants import SCOPE_CHOICES, SCOPE_ORGANIZATION


class Permission(models.Model):
    """Catalog of permission codes (synced from AccessControl.registry)."""

    code = models.CharField(max_length=100, unique=True)
    module_key = models.CharField(max_length=50, db_index=True)
    label = models.CharField(max_length=150)
    group = models.CharField(max_length=100)
    scopable = models.BooleanField(default=True)

    class Meta:
        ordering = ['module_key', 'group', 'code']

    def __str__(self):
        return self.code


class Role(TenantModel):
    """A set of permissions an organization defines for a job, department or purpose."""

    name = models.CharField(max_length=100)
    description = models.CharField(max_length=255, blank=True)
    is_system = models.BooleanField(default=False, help_text='System roles cannot be edited or deleted.')
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(fields=['organization', 'name'], name='uniq_role_name_per_org'),
        ]

    def __str__(self):
        return self.name


class RolePermission(models.Model):
    """One permission granted by a role, limited to a scope of records."""

    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name='role_permissions')
    permission = models.ForeignKey(Permission, on_delete=models.PROTECT, related_name='role_permissions')
    scope = models.CharField(max_length=15, choices=SCOPE_CHOICES, default=SCOPE_ORGANIZATION)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['role', 'permission'], name='uniq_role_permission'),
        ]

    def __str__(self):
        return f'{self.role} / {self.permission} / {self.scope}'


class Membership(TenantModel):
    """Links a user to their organization and defines where they sit: department,
    manager, branches and roles. All access decisions start from this record."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='membership')
    employee_code = models.CharField(max_length=30, blank=True)
    designation = models.CharField(max_length=100, blank=True)
    department = models.ForeignKey('Organization.Department', null=True, blank=True,
                                   on_delete=models.PROTECT, related_name='members')
    reports_to = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name='direct_reports')
    branches = models.ManyToManyField('Organization.Branch', blank=True, related_name='members')
    all_branches = models.BooleanField(default=False, help_text='Can work across every branch.')
    roles = models.ManyToManyField(Role, blank=True, related_name='members')
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['user__email']
        constraints = [
            models.UniqueConstraint(
                fields=['organization', 'employee_code'], name='uniq_employee_code_per_org',
                condition=~models.Q(employee_code=''),
            ),
        ]

    def clean(self):
        errors = {}
        if self.department_id and self.department.organization_id != self.organization_id:
            errors['department'] = 'The department must belong to the same organization.'
        if self.reports_to_id:
            manager = self.reports_to
            if manager.organization_id != self.organization_id:
                errors['reports_to'] = 'The manager must belong to the same organization.'
            elif self.pk and self._creates_cycle(manager):
                errors['reports_to'] = 'This would create a reporting loop.'
        if errors:
            raise ValidationError(errors)

    def _creates_cycle(self, manager):
        seen = set()
        node = manager
        while node is not None and node.pk not in seen:
            if node.pk == self.pk:
                return True
            seen.add(node.pk)
            node = node.reports_to
        return False

    def __str__(self):
        return f'{self.user} @ {self.organization}'
