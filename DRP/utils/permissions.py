def user_has_permission(user, permission, **context):
    """Single entry point for every permission check in DRP.

    `permission` is a code such as "inventory.item.view". Views never check roles
    directly; they use this function (usually through
    utils.decorators.check_authentication). The logic lives in AccessControl.services
    so it is written once.
    """
    from AccessControl.services import has_permission
    return has_permission(user, permission, **context)
