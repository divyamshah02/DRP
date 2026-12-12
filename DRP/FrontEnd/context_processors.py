import re

from django.conf import settings
from django.middleware.csrf import get_token
from django.urls import reverse

from AccessControl.services import (
    get_effective_permissions, get_membership, get_user_module_keys, get_user_organization, is_platform_admin,
)
from Organization.models import Module
from Organization.services import build_branding

from .navigation import build_navigation, resolve_api_urls

HEX_COLOR = re.compile(r'^#[0-9a-fA-F]{6}$')

DEFAULT_LOCALE = {'currency': 'USD', 'timezone': 'UTC', 'date_format': 'YYYY-MM-DD',
                  'number_format': 'international'}


def _safe_color(value, fallback):
    """Colours end up inside a <style> tag, so only plain #RRGGBB values are allowed."""
    return value if isinstance(value, str) and HEX_COLOR.match(value) else fallback


def _initials(user):
    name = user.get_full_name() or user.email
    parts = [p for p in name.replace('@', ' ').split() if p]
    return ''.join(p[0] for p in parts[:2]).upper() or '?'


def _app_context(request, user, organization):
    """Everything the page scripts need, embedded once in the page (no extra request).
    It is for showing and hiding things only: the backend checks every request itself."""
    membership = get_membership(user)
    locale = dict(DEFAULT_LOCALE)
    if organization is not None and getattr(organization, 'settings', None):
        s = organization.settings
        locale = {'currency': s.currency, 'timezone': s.timezone,
                  'date_format': s.date_format, 'number_format': s.number_format}

    module_keys = get_user_module_keys(user)
    modules = [
        {'key': m.key, 'name': m.name, 'icon': m.icon, 'description': m.description, 'is_core': m.is_core}
        for m in Module.objects.filter(key__in=module_keys, active=True)
    ]
    subscription = getattr(organization, 'subscription', None)

    return {
        'csrf': get_token(request),
        'is_platform_admin': is_platform_admin(user),
        'user': {'id': user.pk, 'name': user.get_full_name() or user.email, 'first_name': user.first_name,
                 'email': user.email, 'initials': _initials(user)},
        'organization': {'name': organization.name} if organization else None,
        'membership': {
            'designation': membership.designation,
            'department': membership.department.name if membership.department_id else '',
            'all_branches': membership.all_branches,
            'branches': [b.name for b in membership.branches.all()],
            'roles': list(membership.roles.filter(active=True).values_list('name', flat=True)),
        } if membership else None,
        'permissions': get_effective_permissions(user),
        'modules': modules,
        'subscription': {'status': subscription.effective_status, 'access_level': subscription.access_level}
        if subscription else None,
        'locale': locale,
        'urls': {
            'login': reverse('login-list'),
            'dashboard': reverse('dashboard-list'),
            'logout': reverse('logout-api-list'),
            'me': reverse('me-api-list'),
            'users': reverse('users-api-list'),
            'roles': reverse('roles-api-list'),
            'branches': reverse('branches-api-list'),
            'departments': reverse('departments-api-list'),
            'print_document': reverse('print-document', args=['TYPE', 0]),
            **resolve_api_urls(),
        },
    }


def branding(request):
    """Makes the active branding (and, for signed-in users, the app shell data) available
    to every template.

    Signed-in users get their organization's branding and their own theme and template.
    Visitors get the branding of the organization at the address they used (SaaS subdomain
    or the dedicated install), otherwise the DRP defaults."""
    user = getattr(request, 'user', None)
    signed_in = bool(user and user.is_authenticated)

    organization = get_user_organization(user) if signed_in else None
    host_organization = organization or getattr(request, 'host_organization', None)

    brand = build_branding(host_organization, user if signed_in else None)
    brand['primary'] = _safe_color(brand['primary'], '#0E6B6B')
    brand['accent'] = _safe_color(brand['accent'], '#F2A93B')
    if brand['template'] not in [item['key'] for item in settings.DRP_TEMPLATES]:
        brand['template'] = 'modern'
    if brand['theme'] not in ('light', 'dark'):
        brand['theme'] = 'light'
    # Signed-in users' preferences come from the server, not from this browser's storage.
    brand['lock_prefs'] = signed_in

    context = {
        'brand': brand,
        'drp_templates': settings.DRP_TEMPLATES,
        'deployment_mode': settings.DRP_DEPLOYMENT_MODE,
    }
    if signed_in:
        context['navigation'] = build_navigation(request)
        context['app_context'] = _app_context(request, user, organization)
    return context
