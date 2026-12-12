from .constants import WILDCARD
from .registry import PermissionDef, register_permissions

register_permissions('core', [
    PermissionDef(WILDCARD, 'Full access to everything', 'Administration', scopable=False),

    PermissionDef('core.user.view', 'View users', 'Users'),
    PermissionDef('core.user.create', 'Create users', 'Users', scopable=False),
    PermissionDef('core.user.update', 'Edit users and their access', 'Users'),
    PermissionDef('core.user.deactivate', 'Deactivate users', 'Users'),

    PermissionDef('core.role.view', 'View roles', 'Roles', scopable=False),
    PermissionDef('core.role.manage', 'Create and edit roles', 'Roles', scopable=False),

    PermissionDef('core.branch.view', 'View branches', 'Branches', scopable=False),
    PermissionDef('core.branch.manage', 'Create and edit branches', 'Branches', scopable=False),
    PermissionDef('core.department.view', 'View departments', 'Departments', scopable=False),
    PermissionDef('core.department.manage', 'Create and edit departments', 'Departments', scopable=False),

    PermissionDef('core.settings.view', 'View organization settings', 'Settings', scopable=False),
    PermissionDef('core.settings.update', 'Edit organization settings', 'Settings', scopable=False),
    PermissionDef('core.branding.update', 'Change logo, colours and template', 'Settings', scopable=False),
    PermissionDef('core.tax.view', 'View tax rates', 'Settings', scopable=False),
    PermissionDef('core.tax.manage', 'Create and edit tax rates', 'Settings', scopable=False),
    PermissionDef('core.module.view', 'View enabled modules', 'Settings', scopable=False),

    PermissionDef('core.audit.view', 'View the audit log', 'Audit log', scopable=False),

    PermissionDef('core.workflow.view', 'View approval workflows and every approval request', 'Workflows', scopable=False),
    PermissionDef('core.workflow.manage', 'Create and edit approval workflows', 'Workflows', scopable=False),

    PermissionDef('core.document.view', 'View the document library and attachments', 'Documents', scopable=False),
    PermissionDef('core.document.upload', 'Upload documents and new versions', 'Documents', scopable=False),
    PermissionDef('core.document.manage', 'Delete or change anyone\'s documents', 'Documents', scopable=False),

    PermissionDef('core.task.view', 'See tasks you made or were given', 'Tasks', scopable=False),
    PermissionDef('core.task.create', 'Create tasks and give them to people', 'Tasks', scopable=False),
    PermissionDef('core.task.manage', 'See, change and reassign every task', 'Tasks', scopable=False),
    PermissionDef('core.import.use', 'Import records from Excel files', 'Import and export', scopable=False),
    PermissionDef('core.report.view', 'View the management summary report', 'Reports', scopable=False),
])
