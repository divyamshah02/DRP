from .navigation import NavItem, register_api_urls, register_nav

register_api_urls({
    'prod_boms': 'prod-boms-api-list',
    'prod_orders': 'prod-orders-api-list',
    'prod_report_materials': 'prod-report-materials-api-list',
})

_GROUP = {'module_key': 'production', 'group': 'Production', 'group_icon': 'factory', 'group_order': 105}

register_nav(NavItem(key='prod-orders', label='Work orders', url_name='prod-orders-list', icon='layers',
                     permission='production.workorder.view', section='Shop floor', order=10, **_GROUP))
register_nav(NavItem(key='prod-boms', extra_paths=('/production/bom-form/',), label='Bills of materials', url_name='prod-boms-list', icon='list',
                     permission='production.bom.view', section='Planning', order=20, **_GROUP))
register_nav(NavItem(key='prod-report-materials', label='Material requirements', url_name='prod-report-materials-list', icon='box',
                     permission='production.report.view', section='Reports', order=30, **_GROUP))
