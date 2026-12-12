"""Standard roles most companies need, offered for the modules they have switched on.

A template is only a starting point: it becomes an ordinary role the company can rename, edit or delete.
Permissions are written as patterns (`procurement.*`) with `-` to take something out, and only permissions
of modules the company has switched on are granted."""
from dataclasses import dataclass
from fnmatch import fnmatchcase

from .constants import SCOPE_ORGANIZATION, SCOPE_OWN, SCOPE_TEAM


@dataclass(frozen=True)
class RoleTemplate:
    key: str
    name: str
    module: str                    # the module this role belongs to; it needs it switched on
    description: str
    grants: tuple                  # patterns, `-pattern` removes
    scope: str = SCOPE_ORGANIZATION
    also_needs: tuple = ()         # other modules the role is only useful with


DAY_TO_DAY = ('core.module.view', 'core.task.view', 'core.task.create', 'core.document.view', 'core.document.upload')

TEMPLATES = [
    RoleTemplate('core.office', 'Office administrator', 'core',
                 'Looks after users, branches, departments and company documents. Cannot change roles or settings.',
                 DAY_TO_DAY + ('core.user.view', 'core.user.create', 'core.user.update', 'core.branch.view', 'core.branch.manage', 'core.department.view',
                               'core.department.manage', 'core.role.view', 'core.document.manage', 'core.import.use', 'core.report.view', 'core.settings.view')),
    RoleTemplate('core.team', 'Team member', 'core',
                 'Everyday access for staff: see their own tasks, open company documents and use the modules they are given.',
                 DAY_TO_DAY),
    RoleTemplate('core.viewer', 'Viewer (read only)', 'core',
                 'Can look at records and reports in every module that is switched on, but cannot add or change anything.',
                 ('*.view', '-core.audit.view', '-core.role.view', '-core.user.view', '-hr.salary.view', '-hr.payroll.view', '-core.workflow.view')),

    RoleTemplate('procurement.manager', 'Procurement manager', 'procurement',
                 'Runs purchasing end to end: vendors, requests, quotations, purchase orders, approvals, receipts, returns and reports.',
                 DAY_TO_DAY + ('procurement.*', 'inventory.item.view', 'inventory.warehouse.view', 'inventory.stock.view', 'core.report.view')),
    RoleTemplate('procurement.buyer', 'Buyer', 'procurement',
                 'Finds vendors, asks for quotations and raises purchase orders. Cannot approve orders or post receipts.',
                 DAY_TO_DAY + ('procurement.vendor.*', 'procurement.request.manage', 'procurement.request.view', 'procurement.quotation.*', 'procurement.order.manage',
                               'procurement.order.view', 'procurement.receipt.view', 'inventory.item.view', 'inventory.stock.view'), SCOPE_OWN),
    RoleTemplate('procurement.approver', 'Purchase approver', 'procurement',
                 'Reviews purchase requests and orders and approves or rejects them. Can see all purchasing, but not create.',
                 DAY_TO_DAY + ('procurement.*.view', 'procurement.request.approve', 'procurement.order.approve', 'procurement.report.view')),

    RoleTemplate('inventory.manager', 'Inventory manager', 'inventory',
                 'Owns items, warehouses and stock: all movements, adjustments, transfers and stock reports.',
                 DAY_TO_DAY + ('inventory.*', 'core.report.view')),
    RoleTemplate('inventory.storekeeper', 'Store keeper', 'inventory',
                 'Receives goods, issues material and records stock movements in the warehouse. Cannot manage items or warehouses.',
                 DAY_TO_DAY + ('inventory.item.view', 'inventory.category.view', 'inventory.warehouse.view', 'inventory.stock.view', 'inventory.entry.manage',
                               'inventory.entry.view', 'inventory.entry.post', 'procurement.receipt.manage', 'procurement.receipt.view', 'procurement.receipt.post',
                               'procurement.order.view', 'sales.delivery.view'), SCOPE_ORGANIZATION),

    RoleTemplate('sales.manager', 'Sales manager', 'sales',
                 'Runs selling end to end: customers, quotations, orders, delivery, invoices, returns, credit notes and reports.',
                 DAY_TO_DAY + ('sales.*', 'inventory.item.view', 'inventory.stock.view', 'core.report.view')),
    RoleTemplate('sales.executive', 'Sales executive', 'sales',
                 'Looks after their own customers: quotations and sales orders. Sees only the records they created.',
                 DAY_TO_DAY + ('sales.customer.view', 'sales.customer.manage', 'sales.quotation.manage', 'sales.quotation.view', 'sales.order.manage', 'sales.order.view',
                               'sales.order.confirm', 'inventory.item.view', 'inventory.stock.view'), SCOPE_OWN),
    RoleTemplate('sales.dispatch', 'Dispatch coordinator', 'sales',
                 'Prepares and posts delivery challans and handles sales returns. Can see orders and customers, but not prices of invoices.',
                 DAY_TO_DAY + ('sales.customer.view', 'sales.order.view', 'sales.delivery.*', 'sales.return.*', 'inventory.item.view', 'inventory.stock.view')),
    RoleTemplate('sales.billing', 'Billing executive', 'sales',
                 'Raises invoices and credit notes and records customer payments.',
                 DAY_TO_DAY + ('sales.customer.view', 'sales.order.view', 'sales.delivery.view', 'sales.invoice.*', 'sales.creditnote.*', 'sales.payment.manage', 'sales.report.view')),

    RoleTemplate('production.manager', 'Production manager', 'production',
                 'Plans production: bills of materials, work orders, material issue, output and production reports.',
                 DAY_TO_DAY + ('production.*', 'inventory.item.view', 'inventory.stock.view', 'inventory.warehouse.view', 'core.report.view'), SCOPE_ORGANIZATION, ('inventory',)),
    RoleTemplate('production.supervisor', 'Production supervisor', 'production',
                 'Runs the shop floor: releases work orders, issues material and records output.',
                 DAY_TO_DAY + ('production.bom.view', 'production.workorder.*', '-production.workorder.release', 'inventory.item.view', 'inventory.stock.view'), SCOPE_ORGANIZATION, ('inventory',)),
    RoleTemplate('production.operator', 'Shop-floor operator', 'production',
                 'Sees the work orders they are part of and records the output they make.',
                 DAY_TO_DAY + ('production.bom.view', 'production.workorder.view', 'production.workorder.output'), SCOPE_TEAM),

    RoleTemplate('hr.manager', 'HR manager', 'hr',
                 'Full HR: employees, attendance, leave, payroll with approval and payment, assets and HR settings.',
                 DAY_TO_DAY + ('hr.*', 'core.report.view')),
    RoleTemplate('hr.executive', 'HR executive', 'hr',
                 'Keeps employee records, attendance, leave and assets up to date. Cannot see salaries or run payroll.',
                 DAY_TO_DAY + ('hr.employee.*', 'hr.attendance.*', 'hr.leave.*', 'hr.asset.*', 'hr.setup.view')),
    RoleTemplate('hr.payroll', 'Payroll officer', 'hr',
                 'Prepares payroll and sees salaries. Approving and paying stays with the HR manager.',
                 DAY_TO_DAY + ('hr.employee.view', 'hr.attendance.view', 'hr.leave.view', 'hr.salary.view', 'hr.payroll.view', 'hr.payroll.manage', 'hr.setup.view')),
    RoleTemplate('hr.teamlead', 'Team lead', 'hr',
                 'Approves leave and checks attendance for their own team.',
                 DAY_TO_DAY + ('hr.employee.view', 'hr.attendance.view', 'hr.leave.view', 'hr.leave.approve', 'hr.leave.manage'), SCOPE_TEAM),

    RoleTemplate('finance.manager', 'Finance manager', 'finance',
                 'Owns the books: accounts, journals, bills, payments, tax rates, and every financial report.',
                 DAY_TO_DAY + ('finance.*', 'core.tax.*', 'core.report.view', 'core.audit.view')),
    RoleTemplate('finance.accountant', 'Accountant', 'finance',
                 'Records journals, bills and payments and reads the reports. Posting stays with the finance manager.',
                 DAY_TO_DAY + ('finance.account.view', 'finance.journal.manage', 'finance.journal.view', 'finance.bill.manage', 'finance.bill.view',
                               'finance.payment.manage', 'finance.report.view', 'core.tax.view', 'core.report.view')),
    RoleTemplate('finance.auditor', 'Auditor (read only)', 'finance',
                 'Can read the books and the activity log, but cannot change anything.',
                 ('core.module.view', 'core.document.view', 'finance.*.view', 'finance.report.view', 'core.report.view', 'core.audit.view', 'core.tax.view')),
]
BY_KEY = {t.key: t for t in TEMPLATES}


def expand(template, codes):
    """The (code, scope) pairs a template grants out of the codes that exist."""
    granted = set()
    for pattern in template.grants:
        if pattern.startswith('-'):
            granted -= {c for c in granted if fnmatchcase(c, pattern[1:])}
        else:
            granted |= {c for c in codes if fnmatchcase(c, pattern)}
    return [(code, template.scope) for code in sorted(granted)]
