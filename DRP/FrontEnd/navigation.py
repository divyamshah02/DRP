"""Navigation registry.

Every page that belongs in the sidebar is registered once, next to the module that owns
it. The sidebar is then built per request: an item appears only when its module is
enabled for the organization AND the user holds its permission. Modules add their own
pages without touching the layout:

    register_nav(NavItem(key='inventory-items', label='Items', url_name='inventory-items-list',
                         icon='box', permission='inventory.item.view', module_key='inventory',
                         group='Inventory', group_icon='box', group_order=110, section='Stock'))

A group with an icon is a collapsible module menu in the sidebar; `section` titles related
pages inside it (for example "Purchasing" and "Receiving" under Procurement).
"""
from dataclasses import dataclass

from django.urls import reverse
from django.utils.text import slugify

from AccessControl.services import get_enabled_module_keys, get_user_organization, is_platform_admin
from utils.permissions import user_has_permission

_ITEMS = {}
_API_URLS = {}


def register_api_urls(urls):
    """Makes API endpoints available to page scripts as DRP.ctx.urls.<key>.
    `urls` maps a key to a URL name: {'inv_items': 'inv-items-api-list'}."""
    _API_URLS.update(urls)


def resolve_api_urls():
    return {key: reverse(name) for key, name in _API_URLS.items()}


@dataclass(frozen=True)
class NavItem:
    key: str
    label: str
    url_name: str
    icon: str = 'grid'            # a symbol in templates/includes/icons.html
    permission: str = None        # None: any signed-in user of the organization
    module_key: str = 'core'
    group: str = 'General'
    group_icon: str = ''          # set on a module's items to make the group collapsible
    group_order: int = 0          # sidebar position of the group
    section: str = ''             # optional sub-title for related pages inside the group
    order: int = 100              # position inside the group (keep a section's items together)
    extra_paths: tuple = ()       # other page paths that belong to this item (for example its form page)
    open_by_default: bool = False # keep this item's group expanded even when none of its pages is open


def register_nav(item):
    _ITEMS[item.key] = item


def build_navigation(request):
    """Sidebar groups for this request: [{'label': str, 'items': [{label, url, icon, active}]}]."""
    user = request.user
    organization = get_user_organization(user)
    if organization is None:
        # A platform administrator has no organization: the dashboard and the platform console.
        # Anyone else without an organization only gets the dashboard.
        enabled = {'core', 'platform'} if is_platform_admin(user) else {'core'}
        items = [i for i in _ITEMS.values() if i.permission is None and i.module_key in enabled]
    else:
        items = list(_ITEMS.values())
        enabled = get_enabled_module_keys(organization)

    groups = {}
    for item in sorted(items, key=lambda i: (i.group_order, i.group, i.order, i.label)):
        if item.module_key not in enabled:
            continue
        if item.permission and not user_has_permission(user, item.permission):
            continue
        url = reverse(item.url_name)
        active = request.path == url or request.path.startswith(url) or any(request.path.startswith(p) for p in item.extra_paths)
        group = groups.setdefault(item.group, {
            'label': item.group, 'key': slugify(item.group), 'icon': '', 'active': False, 'sections': {},
        })
        group['icon'] = group['icon'] or item.group_icon
        group['active'] = group['active'] or active or item.open_by_default
        group['sections'].setdefault(item.section, []).append({
            'key': item.key, 'label': item.label, 'url': url, 'icon': item.icon, 'active': active,
        })

    return [{
        'label': group['label'], 'key': group['key'], 'icon': group['icon'], 'active': group['active'],
        'collapsible': bool(group['icon']),
        'sections': [{'label': label, 'items': items} for label, items in group['sections'].items()],
    } for group in groups.values()]
