from .navigation import NavItem, register_api_urls, register_nav

register_api_urls({
    'sales_customers': 'sales-customers-api-list',
    'sales_quotations': 'sales-quotations-api-list',
    'sales_orders': 'sales-orders-api-list',
    'sales_deliveries': 'sales-deliveries-api-list',
    'sales_invoices': 'sales-invoices-api-list',
    'sales_returns': 'sales-returns-api-list',
    'sales_credit_notes': 'sales-creditnotes-api-list',
    'sales_report_customers': 'sales-report-customers-api-list',
    'sales_report_receivables': 'sales-report-receivables-api-list',
    'sales_report_pending': 'sales-report-pending-api-list',
})

_GROUP = {'module_key': 'sales', 'group': 'Sales', 'group_icon': 'receipt', 'group_order': 110}

register_nav(NavItem(key='sales-quotations', extra_paths=('/sales/quotation-form/',), label='Quotations', url_name='sales-quotations-list', icon='tag',
                     permission='sales.quotation.view', section='Selling', order=10, **_GROUP))
register_nav(NavItem(key='sales-orders', extra_paths=('/sales/order-form/',), label='Sales orders', url_name='sales-orders-list', icon='file-text',
                     permission='sales.order.view', section='Selling', order=20, **_GROUP))
register_nav(NavItem(key='sales-deliveries', extra_paths=('/sales/delivery-form/',), label='Deliveries', url_name='sales-deliveries-list', icon='truck',
                     permission='sales.delivery.view', section='Fulfilment', order=30, **_GROUP))
register_nav(NavItem(key='sales-returns', extra_paths=('/sales/return-form/',), label='Sales returns', url_name='sales-returns-list', icon='rotate-ccw',
                     permission='sales.return.view', section='Fulfilment', order=35, **_GROUP))
register_nav(NavItem(key='sales-creditnotes', extra_paths=('/sales/credit-note-form/',), label='Credit notes', url_name='sales-creditnotes-list', icon='file-text',
                     permission='sales.creditnote.view', section='Billing', order=45, **_GROUP))
register_nav(NavItem(key='sales-invoices', extra_paths=('/sales/invoice-form/',), label='Invoices', url_name='sales-invoices-list', icon='receipt',
                     permission='sales.invoice.view', section='Billing', order=40, **_GROUP))
register_nav(NavItem(key='sales-customers', label='Customers', url_name='sales-customers-list', icon='users',
                     permission='sales.customer.view', section='Customers', order=50, **_GROUP))
register_nav(NavItem(key='sales-report-customers', label='Sales by customer', url_name='sales-report-customers-list', icon='list',
                     permission='sales.report.view', section='Reports', order=60, **_GROUP))
register_nav(NavItem(key='sales-report-receivables', label='Receivables', url_name='sales-report-receivables-list', icon='wallet',
                     permission='sales.report.view', section='Reports', order=70, **_GROUP))
register_nav(NavItem(key='sales-report-pending', label='Pending deliveries', url_name='sales-report-pending-list', icon='layers',
                     permission='sales.report.view', section='Reports', order=80, **_GROUP))
