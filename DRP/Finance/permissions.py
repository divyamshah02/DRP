from AccessControl.registry import PermissionDef, register_permissions

register_permissions('finance', [
    PermissionDef('finance.account.view', 'View the chart of accounts', 'Accounts', scopable=False),
    PermissionDef('finance.account.manage', 'Create and edit accounts', 'Accounts', scopable=False),

    PermissionDef('finance.journal.view', 'View journal entries', 'Journal entries'),
    PermissionDef('finance.journal.manage', 'Create and edit draft journal entries', 'Journal entries'),
    PermissionDef('finance.journal.post', 'Post and reverse journal entries', 'Journal entries', scopable=False),

    PermissionDef('finance.bill.view', 'View bills and expenses', 'Bills and expenses'),
    PermissionDef('finance.bill.manage', 'Create and edit draft bills', 'Bills and expenses'),
    PermissionDef('finance.bill.post', 'Post and cancel bills', 'Bills and expenses', scopable=False),
    PermissionDef('finance.payment.manage', 'Record and remove bill payments', 'Bills and expenses', scopable=False),

    PermissionDef('finance.report.view', 'View financial statements and the general ledger', 'Reports', scopable=False),
])
