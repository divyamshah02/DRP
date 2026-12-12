from .navigation import NavItem, register_api_urls, register_nav

register_api_urls({
    'hr_employees': 'hr-employees-api-list',
    'hr_documents': 'hr-documents-api-list',
    'hr_leave_types': 'hr-leave-types-api-list',
    'hr_holidays': 'hr-holidays-api-list',
    'hr_leave': 'hr-leave-api-list',
    'hr_attendance': 'hr-attendance-api-list',
    'hr_attendance_summary': 'hr-attendance-api-summary',
    'hr_payroll': 'hr-payroll-api-list',
    'hr_components': 'hr-components-api-list',
    'hr_identity_types': 'hr-identity-types-api-list',
    'hr_asset_categories': 'hr-asset-categories-api-list',
    'hr_assets': 'hr-assets-api-list',
    'hr_asset_movements': 'hr-asset-movements-api-list',
    'hr_settings': 'hr-settings-api-list',
})

_GROUP = {'module_key': 'hr', 'group': 'HR & Workforce', 'group_icon': 'users', 'group_order': 130}

register_nav(NavItem(key='hr-employees', label='Employees', url_name='hr-employees-list', icon='users',
                     permission='hr.employee.view', section='People', order=10, **_GROUP))
register_nav(NavItem(key='hr-attendance', label='Daily attendance', url_name='hr-attendance-list', icon='check-circle',
                     permission='hr.attendance.view', section='Time', order=20, **_GROUP))
register_nav(NavItem(key='hr-attendance-summary', label='Attendance summary', url_name='hr-attendance-summary-list', icon='list',
                     permission='hr.attendance.view', section='Time', order=30, **_GROUP))
register_nav(NavItem(key='hr-leave', label='Leave requests', url_name='hr-leave-list', icon='inbox',
                     permission='hr.leave.view', section='Time', order=40, **_GROUP))
register_nav(NavItem(key='hr-payroll', label='Payroll', url_name='hr-payroll-list', icon='wallet',
                     permission='hr.payroll.view', section='Pay', order=50, **_GROUP))
register_nav(NavItem(key='hr-assets', label='Assets', url_name='hr-assets-list', icon='box',
                     permission='hr.asset.view', section='Assets', order=55, **_GROUP))
register_nav(NavItem(key='hr-asset-log', label='Asset log', url_name='hr-asset-log-list', icon='history',
                     permission='hr.asset.view', section='Assets', order=56, **_GROUP))
register_nav(NavItem(key='hr-pay-components', label='Pay components', url_name='hr-pay-components-list', icon='wallet',
                     permission='hr.setup.view', section='Setup', order=58, **_GROUP))
register_nav(NavItem(key='hr-id-types', label='Identity documents', url_name='hr-id-types-list', icon='file-text',
                     permission='hr.setup.view', section='Setup', order=59, **_GROUP))
register_nav(NavItem(key='hr-asset-categories', label='Asset categories', url_name='hr-asset-categories-list', icon='tag',
                     permission='hr.setup.view', section='Setup', order=75, **_GROUP))
register_nav(NavItem(key='hr-leave-types', label='Leave types', url_name='hr-leave-types-list', icon='tag',
                     permission='hr.setup.view', section='Setup', order=60, **_GROUP))
register_nav(NavItem(key='hr-holidays', label='Holidays', url_name='hr-holidays-list', icon='layers',
                     permission='hr.setup.view', section='Setup', order=70, **_GROUP))
