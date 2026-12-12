from AccessControl.registry import PermissionDef, register_permissions

register_permissions('production', [
    PermissionDef('production.bom.view', 'View bills of materials', 'Bills of materials', scopable=False),
    PermissionDef('production.bom.manage', 'Create and edit bills of materials', 'Bills of materials', scopable=False),

    PermissionDef('production.workorder.view', 'View work orders', 'Work orders'),
    PermissionDef('production.workorder.manage', 'Create and edit draft work orders', 'Work orders'),
    PermissionDef('production.workorder.release', 'Release and cancel work orders', 'Work orders', scopable=False),
    PermissionDef('production.workorder.issue', 'Issue materials to work orders', 'Work orders', scopable=False),
    PermissionDef('production.workorder.output', 'Record finished goods and complete work orders', 'Work orders', scopable=False),

    PermissionDef('production.report.view', 'View production reports', 'Reports', scopable=False),
])
