from AccessControl.registry import PermissionDef, register_permissions

register_permissions('procurement', [
    PermissionDef('procurement.vendor.view', 'View vendors', 'Vendors', scopable=False),
    PermissionDef('procurement.vendor.manage', 'Create and edit vendors and contacts', 'Vendors', scopable=False),

    PermissionDef('procurement.request.view', 'View purchase requests', 'Purchase requests'),
    PermissionDef('procurement.request.manage', 'Create, edit and submit purchase requests', 'Purchase requests'),
    PermissionDef('procurement.request.approve', 'Approve or reject purchase requests', 'Purchase requests', scopable=False),

    PermissionDef('procurement.quotation.view', 'View vendor quotations', 'Quotations'),
    PermissionDef('procurement.quotation.manage', 'Record and edit vendor quotations', 'Quotations'),

    PermissionDef('procurement.order.view', 'View purchase orders', 'Purchase orders'),
    PermissionDef('procurement.order.manage', 'Create and edit draft purchase orders', 'Purchase orders'),
    PermissionDef('procurement.order.approve', 'Approve purchase orders', 'Purchase orders', scopable=False),
    PermissionDef('procurement.order.close', 'Close or cancel purchase orders', 'Purchase orders', scopable=False),

    PermissionDef('procurement.receipt.view', 'View goods receipts', 'Goods receipts'),
    PermissionDef('procurement.receipt.manage', 'Create and edit draft goods receipts', 'Goods receipts'),
    PermissionDef('procurement.receipt.post', 'Post (confirm) goods receipts', 'Goods receipts', scopable=False),

    PermissionDef('procurement.return.view', 'View purchase returns', 'Purchase returns'),
    PermissionDef('procurement.return.manage', 'Create and edit draft purchase returns', 'Purchase returns'),
    PermissionDef('procurement.return.post', 'Post (confirm) purchase returns', 'Purchase returns', scopable=False),

    PermissionDef('procurement.report.view', 'View purchase reports', 'Reports', scopable=False),
])
