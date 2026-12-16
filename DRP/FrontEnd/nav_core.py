from .navigation import NavItem, register_api_urls, register_nav

register_api_urls({
    'dashboard_data': 'dashboard-data-list',
    'org_settings': 'org-settings-api-list',
    'core_notifications': 'core-notifications-api-list',
    'core_approvals': 'core-approvals-api-list',
    'core_workflows': 'core-workflows-api-list',
    'core_files': 'core-files-api-list',
    'core_audit': 'core-audit-api-list',
    'core_report_summary': 'core-reports-api-summary',
    'core_tasks': 'core-tasks-api-list',
    'org_numbering': 'numbering-api-list',
    'core_exports': 'core-exports-api-xlsx',
    'core_imports': 'core-imports-api-list',
})

register_nav(NavItem(
    key='dashboard', label='Dashboard', url_name='dashboard-list', icon='home',
    group='Overview', group_order=0, order=0,
))

register_nav(NavItem(
    key='core-users', label='Users', url_name='users-list', icon='users',
    permission='core.user.view', group='Administration', group_icon='settings', group_order=900, order=10,
))
register_nav(NavItem(
    key='core-branches', label='Branches', url_name='branches-list', icon='map-pin',
    permission='core.branch.view', group='Administration', group_icon='settings', group_order=900, order=20,
))
register_nav(NavItem(
    key='core-departments', label='Departments', url_name='departments-list', icon='layers',
    permission='core.department.view', group='Administration', group_icon='settings', group_order=900, order=30,
))
register_nav(NavItem(
    key='core-tax-rates', label='Tax rates', url_name='tax-rates-list', icon='receipt',
    permission='core.tax.view', group='Administration', group_icon='settings', group_order=900, order=40,
))

register_api_urls({'access_permissions': 'permissions-api-list'})
register_nav(NavItem(
    key='core-roles', label='Roles', url_name='roles-list', icon='shield', extra_paths=('/administration/role-form/',),
    permission='core.role.view', group='Administration', group_icon='settings', group_order=900, order=15,
))

register_nav(NavItem(
    key='core-settings', label='Company settings', url_name='company-settings-list', icon='settings',
    permission='core.settings.view', group='Administration', group_icon='settings', group_order=900, order=5,
))

register_nav(NavItem(
    key='core-tasks', label='Tasks', url_name='tasks-list', icon='list', permission='core.task.view',
    group='Overview', group_order=0, order=4,
))
register_nav(NavItem(
    key='core-approvals', label='Approvals', url_name='approvals-list', icon='check-circle',
    group='Overview', group_order=0, order=5,
))
register_nav(NavItem(
    key='core-documents', label='Documents', url_name='documents-list', icon='file-text', permission='core.document.view',
    group='Overview', group_order=0, order=6,
))
register_nav(NavItem(
    key='core-reports', label='Reports', url_name='reports-hub-list', icon='list',
    group='Overview', group_order=0, order=7,
))
register_nav(NavItem(
    key='core-workflows', label='Approval workflows', url_name='workflows-list', icon='layers',
    permission='core.workflow.view', group='Administration', group_icon='settings', group_order=900, order=45,
))
register_nav(NavItem(
    key='core-numbering', label='Document numbering', url_name='numbering-list', icon='tag',
    permission='core.settings.view', group='Administration', group_icon='settings', group_order=900, order=46,
))
register_nav(NavItem(
    key='core-import', label='Bulk import', url_name='import-list', icon='upload',
    permission='core.import.use', group='Administration', group_icon='settings', group_order=900, order=47,
))
register_nav(NavItem(
    key='core-audit', label='Audit log', url_name='audit-list', icon='history',
    permission='core.audit.view', group='Administration', group_icon='settings', group_order=900, order=50,
))

register_nav(NavItem(
    key='core-guide', label='Guide', url_name='guide-list', icon='info',
    group='Overview', group_order=0, order=8,
))
