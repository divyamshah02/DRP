from .navigation import NavItem, register_api_urls, register_nav

register_api_urls({
    'proc_vendors': 'proc-vendors-api-list',
    'proc_requests': 'proc-requests-api-list',
    'proc_quotations': 'proc-quotations-api-list',
    'proc_orders': 'proc-orders-api-list',
    'proc_receipts': 'proc-receipts-api-list',
    'proc_returns': 'proc-returns-api-list',
    'proc_report_vendors': 'proc-report-vendors-api-list',
    'proc_report_pending': 'proc-report-pending-api-list',
    'tax_rates': 'tax-rates-api-list',
})

_GROUP = {'module_key': 'procurement', 'group': 'Procurement', 'group_icon': 'cart', 'group_order': 100}

register_nav(NavItem(key='proc-requests', extra_paths=('/procurement/request-form/',), label='Purchase requests', url_name='proc-requests-list', icon='inbox',
                     permission='procurement.request.view', section='Purchasing', order=10, **_GROUP))
register_nav(NavItem(key='proc-quotations', extra_paths=('/procurement/quotation-form/',), label='Vendor quotations', url_name='proc-quotations-list', icon='tag',
                     permission='procurement.quotation.view', section='Purchasing', order=20, **_GROUP))
register_nav(NavItem(key='proc-orders', extra_paths=('/procurement/order-form/',), label='Purchase orders', url_name='proc-orders-list', icon='cart',
                     permission='procurement.order.view', section='Purchasing', order=30, **_GROUP))
register_nav(NavItem(key='proc-receipts', extra_paths=('/procurement/receipt-form/',), label='Goods receipts', url_name='proc-receipts-list', icon='check-circle',
                     permission='procurement.receipt.view', section='Receiving', order=40, **_GROUP))
register_nav(NavItem(key='proc-returns', extra_paths=('/procurement/return-form/',), label='Purchase returns', url_name='proc-returns-list', icon='rotate-ccw',
                     permission='procurement.return.view', section='Receiving', order=50, **_GROUP))
register_nav(NavItem(key='proc-vendors', label='Vendors', url_name='proc-vendors-list', icon='users',
                     permission='procurement.vendor.view', section='Vendors', order=60, **_GROUP))
register_nav(NavItem(key='proc-report-vendors', label='Purchases by vendor', url_name='proc-report-vendors-list', icon='list',
                     permission='procurement.report.view', section='Reports', order=70, **_GROUP))
register_nav(NavItem(key='proc-report-pending', label='Pending deliveries', url_name='proc-report-pending-list', icon='layers',
                     permission='procurement.report.view', section='Reports', order=80, **_GROUP))
