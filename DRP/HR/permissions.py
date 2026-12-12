from AccessControl.registry import PermissionDef, register_permissions

register_permissions('hr', [
    PermissionDef('hr.employee.view', 'View employee records', 'Employees', scopable=False),
    PermissionDef('hr.employee.manage', 'Create and edit employees', 'Employees', scopable=False),
    PermissionDef('hr.salary.view', 'See and change salaries', 'Employees', scopable=False),

    PermissionDef('hr.attendance.view', 'View attendance', 'Attendance', scopable=False),
    PermissionDef('hr.attendance.manage', 'Record attendance', 'Attendance', scopable=False),

    PermissionDef('hr.leave.view', 'View leave requests', 'Leave'),
    PermissionDef('hr.leave.manage', 'Request and cancel leave', 'Leave'),
    PermissionDef('hr.leave.approve', 'Approve or reject leave requests', 'Leave', scopable=False),

    PermissionDef('hr.setup.view', 'View leave types and holidays', 'Setup', scopable=False),
    PermissionDef('hr.setup.manage', 'Manage leave types and holidays', 'Setup', scopable=False),

    PermissionDef('hr.payroll.view', 'View payroll runs and payslips', 'Payroll', scopable=False),
    PermissionDef('hr.payroll.manage', 'Create payroll runs and adjust payslips', 'Payroll', scopable=False),
    PermissionDef('hr.payroll.approve', 'Approve payroll runs', 'Payroll', scopable=False),
    PermissionDef('hr.payroll.pay', 'Mark payroll runs as paid', 'Payroll', scopable=False),

    PermissionDef('hr.asset.view', 'View assets and their history', 'Assets', scopable=False),
    PermissionDef('hr.asset.manage', 'Add and edit assets', 'Assets', scopable=False),
    PermissionDef('hr.asset.assign', 'Assign, return and transfer assets', 'Assets', scopable=False),
])
