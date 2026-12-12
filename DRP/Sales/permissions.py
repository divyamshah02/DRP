from AccessControl.registry import PermissionDef, register_permissions

register_permissions('sales', [
    PermissionDef('sales.customer.view', 'View customers', 'Customers', scopable=False),
    PermissionDef('sales.customer.manage', 'Create and edit customers and contacts', 'Customers', scopable=False),

    PermissionDef('sales.quotation.view', 'View sales quotations', 'Quotations'),
    PermissionDef('sales.quotation.manage', 'Create, edit and send sales quotations', 'Quotations'),

    PermissionDef('sales.order.view', 'View sales orders', 'Sales orders'),
    PermissionDef('sales.order.manage', 'Create and edit draft sales orders', 'Sales orders'),
    PermissionDef('sales.order.confirm', 'Confirm sales orders', 'Sales orders', scopable=False),
    PermissionDef('sales.order.close', 'Close or cancel sales orders', 'Sales orders', scopable=False),

    PermissionDef('sales.delivery.view', 'View deliveries', 'Deliveries'),
    PermissionDef('sales.delivery.manage', 'Create and edit draft deliveries', 'Deliveries'),
    PermissionDef('sales.delivery.post', 'Post (confirm) deliveries', 'Deliveries', scopable=False),

    PermissionDef('sales.return.view', 'View sales returns', 'Sales returns'),
    PermissionDef('sales.return.manage', 'Create and edit draft sales returns', 'Sales returns'),
    PermissionDef('sales.return.post', 'Post (confirm) sales returns', 'Sales returns', scopable=False),

    PermissionDef('sales.invoice.view', 'View invoices', 'Invoices'),
    PermissionDef('sales.invoice.manage', 'Create and edit draft invoices', 'Invoices'),
    PermissionDef('sales.invoice.issue', 'Issue and cancel invoices', 'Invoices', scopable=False),
    PermissionDef('sales.payment.manage', 'Record and remove invoice payments and refunds', 'Invoices', scopable=False),

    PermissionDef('sales.creditnote.view', 'View credit notes', 'Credit notes'),
    PermissionDef('sales.creditnote.manage', 'Create and edit draft credit notes', 'Credit notes'),
    PermissionDef('sales.creditnote.issue', 'Issue and cancel credit notes', 'Credit notes', scopable=False),

    PermissionDef('sales.report.view', 'View sales reports', 'Reports', scopable=False),
])
