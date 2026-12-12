"""The DRP module catalog: descriptions and dependencies only.
The modules' own apps are built in later steps and will register their permissions themselves."""
from .registry import ModuleDef, register_module

register_module(ModuleDef(
    key='core', name='Core Platform', icon='layout', sort_order=0, is_core=True,
    description='Users, roles, organization settings, tasks and platform-wide tools. Always on.',
))
register_module(ModuleDef(
    key='procurement', name='Procurement', icon='cart', sort_order=10,
    description='Vendors, purchase requests and orders, material receipt and purchase returns.',
    enhanced_by=('inventory', 'finance'),
))
register_module(ModuleDef(
    key='inventory', name='Inventory', icon='box', sort_order=20,
    description='Items, warehouses, stock movements, transfers and adjustments.',
))
register_module(ModuleDef(
    key='sales', name='Sales', icon='receipt', sort_order=30,
    description='Customers, quotations, sales orders, delivery challans and invoices.',
    enhanced_by=('inventory', 'finance'),
))
register_module(ModuleDef(
    key='production', name='Production', icon='factory', sort_order=40,
    description='Products and BOMs, work orders, material issue and finished goods.',
    requires=('inventory',), enhanced_by=('finance',),
))
register_module(ModuleDef(
    key='hr', name='HR & Workforce', icon='users', sort_order=50,
    description='Employees, attendance, leave, holidays and payroll.',
    enhanced_by=('finance',),
))
register_module(ModuleDef(
    key='finance', name='Finance & Accounts', icon='wallet', sort_order=60,
    description='Expenses, ledgers, payments, receivables and payables.',
    enhanced_by=('procurement', 'sales', 'hr'),
))
