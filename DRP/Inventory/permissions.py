from AccessControl.registry import PermissionDef, register_permissions

register_permissions('inventory', [
    PermissionDef('inventory.category.view', 'View categories', 'Categories', scopable=False),
    PermissionDef('inventory.category.manage', 'Create and edit categories', 'Categories', scopable=False),

    PermissionDef('inventory.item.view', 'View items', 'Items', scopable=False),
    PermissionDef('inventory.item.manage', 'Create and edit items', 'Items', scopable=False),

    PermissionDef('inventory.warehouse.view', 'View warehouses', 'Warehouses', scopable=False),
    PermissionDef('inventory.warehouse.manage', 'Create and edit warehouses', 'Warehouses', scopable=False),

    PermissionDef('inventory.entry.view', 'View stock entries', 'Stock entries'),
    PermissionDef('inventory.entry.manage', 'Create and edit draft stock entries', 'Stock entries'),
    PermissionDef('inventory.entry.post', 'Post (approve) stock entries', 'Stock entries', scopable=False),
    PermissionDef('inventory.entry.cancel', 'Cancel stock entries', 'Stock entries', scopable=False),

    PermissionDef('inventory.stock.view', 'View stock and stock reports', 'Stock', scopable=False),
])
