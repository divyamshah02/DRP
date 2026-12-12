from .navigation import NavItem, register_api_urls, register_nav

register_api_urls({
    'inv_categories': 'inv-categories-api-list',
    'inv_items': 'inv-items-api-list',
    'inv_warehouses': 'inv-warehouses-api-list',
    'inv_entries': 'inv-entries-api-list',
    'inv_stock': 'inv-stock-api-list',
    'inv_ledger': 'inv-ledger-api-list',
    'inv_batches': 'inv-batches-api-list',
})

_GROUP = {'module_key': 'inventory', 'group': 'Inventory', 'group_icon': 'box', 'group_order': 110}

register_nav(NavItem(key='inv-stock', label='Stock', url_name='inv-stock-list', icon='box',
                     permission='inventory.stock.view', section='Stock', order=10, **_GROUP))
register_nav(NavItem(key='inv-entries', extra_paths=('/inventory/entry-form/',), label='Stock entries', url_name='inv-entries-list', icon='receipt',
                     permission='inventory.entry.view', section='Stock', order=20, **_GROUP))
register_nav(NavItem(key='inv-ledger', label='Stock ledger', url_name='inv-ledger-list', icon='list',
                     permission='inventory.stock.view', section='Stock', order=30, **_GROUP))
register_nav(NavItem(key='inv-items', label='Items', url_name='inv-items-list', icon='grid',
                     permission='inventory.item.view', section='Catalog', order=40, **_GROUP))
register_nav(NavItem(key='inv-categories', label='Categories', url_name='inv-categories-list', icon='tag',
                     permission='inventory.category.view', section='Catalog', order=50, **_GROUP))
register_nav(NavItem(key='inv-warehouses', label='Warehouses', url_name='inv-warehouses-list', icon='layout',
                     permission='inventory.warehouse.view', section='Locations', order=60, **_GROUP))
