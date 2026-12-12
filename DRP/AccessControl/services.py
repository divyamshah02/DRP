"""The central permission system. Everything that decides "may this user do this?"
lives here, so every module gets the same answer.

Layers, in order:
  1. The user has an active membership in an active organization.
  2. The permission's module is enabled for that organization (core is always on).
  3. One of the user's active roles grants the permission (or full access, "*").
  4. The permission's scope (own / team / department / branch / all) limits which records.
  5. Branch access (assigned branches or all-branches) limits branch-aware records.
"""
from django.conf import settings
from django.db import transaction
from django.db.models import Q

from utils.exceptions import ServiceError

from .constants import (
    RANK_SCOPE, SCOPE_BRANCH, SCOPE_DEPARTMENT, SCOPE_ORGANIZATION, SCOPE_OWN, SCOPE_RANK,
    SCOPE_TEAM, WILDCARD,
)
from .models import Membership, Permission, Role, RolePermission
from .registry import get_registered_permissions


# ---------------------------------------------------------------------------
# Who is this user, and may they use the platform at all?
# ---------------------------------------------------------------------------
def get_membership(user):
    """The user's active membership in an active organization, or None. Cached per user object."""
    if user is None or not user.is_authenticated:
        return None
    if not hasattr(user, '_drp_membership'):
        user._drp_membership = (
            Membership.objects.select_related('organization', 'organization__subscription', 'department')
            .filter(user=user, active=True, organization__active=True).first()
        )
    return user._drp_membership


def is_platform_admin(user):
    """A DRP platform administrator: a superuser who is not a member of any organization."""
    return bool(user is not None and user.is_authenticated and user.is_active and user.is_superuser
                and get_membership(user) is None)


def get_user_organization(user):
    """The organization a user belongs to. This is the only trusted source of "current
    organization"; never take an organization id from a request."""
    if user is None or not user.is_authenticated or not user.is_active:
        return None
    membership = get_membership(user)
    return membership.organization if membership else None


def require_organization(user):
    organization = get_user_organization(user)
    if organization is None:
        raise ServiceError('No organization is linked to this account.', 403)
    return organization


def get_access_level(organization):
    """full / read_only / blocked, from the organization's subscription."""
    subscription = getattr(organization, 'subscription', None)
    return subscription.access_level if subscription else 'blocked'


def get_access_denial(request, user, *, for_login=False):
    """A user-facing reason why this user may not use the platform from this request, or None."""
    if user.is_superuser:  # DRP platform administrators are not tied to an organization
        return None
    organization = get_user_organization(user)
    if organization is None:
        return 'This account is not linked to an active organization.'

    host_organization = getattr(request, 'host_organization', None)
    if host_organization is not None and host_organization.pk != organization.pk:
        return 'This account does not belong to this organization.'
    if (for_login and host_organization is None and not settings.DEBUG
            and settings.DRP_DEPLOYMENT_MODE == 'saas'):
        return 'Please sign in from your organization address.'

    if get_access_level(organization) == 'blocked':
        return 'This organization is suspended. Please contact your administrator.'
    return None


# ---------------------------------------------------------------------------
# Modules and permissions
# ---------------------------------------------------------------------------
def get_enabled_module_keys(organization):
    from Organization.models import Module, OrganizationModule

    if not hasattr(organization, '_drp_enabled_modules'):
        core = set(Module.objects.filter(is_core=True).values_list('key', flat=True)) | {'core'}
        enabled = set(
            OrganizationModule.objects.filter(organization=organization, enabled=True, module__active=True)
            .values_list('module__key', flat=True)
        )
        organization._drp_enabled_modules = core | enabled
    return organization._drp_enabled_modules


def _permission_ranks(user):
    """{code: widest scope rank} from the user's active roles, ignoring disabled modules."""
    if not hasattr(user, '_drp_permission_ranks'):
        membership = get_membership(user)
        ranks = {}
        if membership:
            enabled = get_enabled_module_keys(membership.organization)
            rows = (
                RolePermission.objects
                .filter(role__in=membership.roles.filter(active=True, organization=membership.organization))
                .select_related('permission')
            )
            for row in rows:
                code = row.permission.code
                if code != WILDCARD and row.permission.module_key not in enabled:
                    continue
                ranks[code] = max(ranks.get(code, -1), SCOPE_RANK[row.scope])
        user._drp_permission_ranks = ranks
    return user._drp_permission_ranks


def get_scope(user, code):
    """The widest scope at which the user holds `code`, or None when they do not hold it."""
    if user is None or not user.is_authenticated:
        return None
    if user.is_superuser:
        return SCOPE_ORGANIZATION

    membership = get_membership(user)
    if membership is None:
        return None
    if code.split('.')[0] not in get_enabled_module_keys(membership.organization):
        return None

    ranks = _permission_ranks(user)
    found = [ranks[c] for c in (code, WILDCARD) if c in ranks]
    return RANK_SCOPE[max(found)] if found else None


def has_permission(user, code, **context):
    """True when the user holds `code`. `context` is reserved for record-level checks."""
    return get_scope(user, code) is not None


def get_effective_permissions(user):
    """{code: scope} with full access expanded, for the frontend to show or hide things.
    The backend still checks every request independently."""
    membership = get_membership(user)
    if user.is_superuser and membership is None:
        return {p.code: SCOPE_ORGANIZATION for p in Permission.objects.exclude(code=WILDCARD)}
    if membership is None:
        return {}

    ranks = _permission_ranks(user)
    enabled = get_enabled_module_keys(membership.organization)
    result = {code: RANK_SCOPE[rank] for code, rank in ranks.items() if code != WILDCARD}
    if WILDCARD in ranks:
        for code in Permission.objects.filter(module_key__in=enabled).exclude(code=WILDCARD).values_list('code', flat=True):
            result[code] = SCOPE_ORGANIZATION
    return result


def get_user_module_keys(user):
    """Enabled modules this user can use: they hold at least one permission inside it."""
    membership = get_membership(user)
    if membership is None:
        return set()
    enabled = get_enabled_module_keys(membership.organization)
    ranks = _permission_ranks(user)
    if WILDCARD in ranks:
        return set(enabled)
    return {code.split('.')[0] for code in ranks} & enabled


# ---------------------------------------------------------------------------
# Record-level scope
# ---------------------------------------------------------------------------
def get_subordinate_user_ids(membership):
    """Ids of every user below this membership in the reporting chain."""
    seen = {membership.pk}
    frontier = [membership.pk]
    user_ids = set()
    while frontier:
        rows = (
            Membership.objects
            .filter(organization_id=membership.organization_id, reports_to_id__in=frontier, active=True)
            .exclude(pk__in=seen).values_list('pk', 'user_id')
        )
        frontier = []
        for pk, user_id in rows:
            seen.add(pk)
            user_ids.add(user_id)
            frontier.append(pk)
    return user_ids


def user_can_access_branch(user, branch):
    """Whether the user may work with records of this branch. A record with no branch
    is organization-wide and only for users with all-branch access."""
    if user.is_superuser:
        return True
    membership = get_membership(user)
    if membership is None:
        return False
    if membership.all_branches:
        return True
    return branch is not None and membership.branches.filter(pk=branch.pk).exists()


def apply_scope(user, queryset, code, *, owner_field='created_by', branch_field='branch',
                department_field='department'):
    """Limits a queryset to the records the user may see for permission `code`.

    The caller must already have filtered by organization. `owner_field` names the
    user who owns a record (None when records have no owner: own/team/department
    scopes then behave like branch scope); `branch_field` is the field holding the
    record's branch, or a list of fields when any of them may match (for example a
    transfer's source and destination warehouse); `department_field` names its
    department. Pass None when the model has none. Branch access applies to every
    scope: without all-branches, only the user's assigned branches are visible."""
    scope = get_scope(user, code)
    if scope is None:
        return queryset.none()

    membership = get_membership(user)
    if membership is None:  # platform administrator: the caller has already chosen the organization
        return queryset

    if branch_field and not membership.all_branches:
        branch_ids = list(membership.branches.values_list('pk', flat=True))
        fields = [branch_field] if isinstance(branch_field, str) else list(branch_field)
        condition = Q()
        for field in fields:
            condition |= Q(**{f'{field}__in': branch_ids})
        queryset = queryset.filter(condition).distinct()

    if scope in (SCOPE_ORGANIZATION, SCOPE_BRANCH) or owner_field is None:
        return queryset

    if scope == SCOPE_DEPARTMENT and department_field and membership.department_id:
        return queryset.filter(**{department_field: membership.department_id})

    if scope == SCOPE_TEAM:
        user_ids = get_subordinate_user_ids(membership) | {user.pk}
        return queryset.filter(**{f'{owner_field}__in': user_ids})

    return queryset.filter(**{owner_field: user})


# ---------------------------------------------------------------------------
# Granting access safely
# ---------------------------------------------------------------------------
def actor_can_grant(actor, code, scope):
    """Nobody can hand out more access than they hold themselves."""
    if actor.is_superuser:
        return True
    if code == WILDCARD:
        return WILDCARD in _permission_ranks(actor)
    actor_scope = get_scope(actor, code)
    return actor_scope is not None and SCOPE_RANK[scope] <= SCOPE_RANK[actor_scope]


def actor_can_assign_role(actor, role):
    return all(
        actor_can_grant(actor, rp.permission.code, rp.scope)
        for rp in role.role_permissions.select_related('permission')
    )


# ---------------------------------------------------------------------------
# Catalog and roles
# ---------------------------------------------------------------------------
def sync_permissions():
    """Makes the Permission table match the registry. Safe to run on every migrate."""
    for module_key, definition in get_registered_permissions():
        Permission.objects.update_or_create(code=definition.code, defaults={
            'module_key': module_key,
            'label': definition.label,
            'group': definition.group,
            'scopable': definition.scopable,
        })


def ensure_admin_role(organization):
    """The built-in Administrator role: full access, cannot be edited or removed."""
    role, created = Role.objects.get_or_create(
        organization=organization, name='Administrator',
        defaults={'description': 'Full access to everything in this organization.', 'is_system': True},
    )
    permission = Permission.objects.filter(code=WILDCARD).first()
    if permission is None:
        sync_permissions()
        permission = Permission.objects.get(code=WILDCARD)
    RolePermission.objects.get_or_create(role=role, permission=permission,
                                         defaults={'scope': SCOPE_ORGANIZATION})
    return role


@transaction.atomic
def save_role(organization, actor, data, role=None):
    """Creates or updates a role. `data`: name, description, active, permissions=[{code, scope}]."""
    if role is not None and role.is_system:
        raise ServiceError('System roles cannot be changed.', 403)

    name = data.get('name', role.name if role else '').strip()
    if not name:
        raise ServiceError('Role name is required.')
    duplicate = Role.objects.filter(organization=organization, name__iexact=name)
    if role:
        duplicate = duplicate.exclude(pk=role.pk)
    if duplicate.exists():
        raise ServiceError('A role with this name already exists.')

    wanted = {}
    if 'permissions' in data:
        already = {}
        if role is not None:
            already = {rp.permission.code: rp.scope for rp in role.role_permissions.select_related('permission')}
        catalog = {p.code: p for p in Permission.objects.filter(code__in=[i['code'] for i in data['permissions']])}
        for item in data['permissions']:
            permission = catalog.get(item['code'])
            if permission is None:
                raise ServiceError(f'Unknown permission "{item["code"]}".')
            scope = item.get('scope') or SCOPE_ORGANIZATION
            if scope not in SCOPE_RANK:
                raise ServiceError(f'Unknown scope "{scope}".')
            if not permission.scopable:
                scope = SCOPE_ORGANIZATION
            # Keeping what the role already grants needs no rights; handing out something new does.
            unchanged = already.get(permission.code) == scope
            if not unchanged and not actor_can_grant(actor, permission.code, scope):
                raise ServiceError(f'You cannot grant "{permission.code}" because you do not hold it.', 403)
            wanted[permission.pk] = scope

    if role is None:
        role = Role.objects.create(organization=organization, name=name)
    role.name = name
    role.description = data.get('description', role.description)
    if 'active' in data:
        role.active = data['active']
    role.save()

    if 'permissions' in data:
        # Only the modules switched on are edited here; grants for a module that is
        # switched off stay in place for when it comes back.
        enabled = get_enabled_module_keys(organization)
        role.role_permissions.filter(permission__module_key__in=enabled).exclude(permission_id__in=wanted.keys()).delete()
        for permission_id, scope in wanted.items():
            RolePermission.objects.update_or_create(role=role, permission_id=permission_id,
                                                    defaults={'scope': scope})
    return role


# ---------------------------------------------------------------------------
# Standard roles
# ---------------------------------------------------------------------------
def standard_roles(organization):
    """The standard role templates that fit this company's modules, with whether each already exists."""
    from Organization.models import Module

    from .role_templates import TEMPLATES, expand

    enabled = get_enabled_module_keys(organization)
    names = dict(Module.objects.values_list('key', 'name'))
    names['core'] = 'Core platform'
    codes = set(Permission.objects.filter(module_key__in=enabled).values_list('code', flat=True)) - {WILDCARD}
    existing = {name.lower() for name in Role.objects.filter(organization=organization).values_list('name', flat=True)}
    rows = []
    for template in TEMPLATES:
        if template.module not in enabled or any(m not in enabled for m in template.also_needs):
            continue
        grants = expand(template, {c for c in codes if c.split('.')[0] in enabled})
        rows.append({'key': template.key, 'name': template.name, 'module': template.module, 'module_name': names.get(template.module, template.module),
                     'description': template.description, 'permission_count': len(grants), 'exists': template.name.lower() in existing,
                     'scope': template.scope, 'permissions': [{'code': c, 'scope': s} for c, s in grants]})
    return rows


def add_standard_roles(organization, actor, keys):
    """Creates the chosen standard roles (those that already exist are left alone). `actor` None means the system is setting up a company."""
    wanted = set(keys)
    created = []
    for row in standard_roles(organization):
        if row['key'] not in wanted or row['exists']:
            continue
        data = {'name': row['name'], 'description': row['description'], 'permissions': row['permissions']}
        if actor is None:
            role = Role.objects.create(organization=organization, name=row['name'], description=row['description'])
            by_code = {p.code: p for p in Permission.objects.filter(code__in=[p['code'] for p in row['permissions']])}
            RolePermission.objects.bulk_create([RolePermission(role=role, permission=by_code[p['code']], scope=p['scope']) for p in row['permissions'] if p['code'] in by_code])
        else:
            role = save_role(organization, actor, data)
        created.append(role)
    unknown = wanted - {r['key'] for r in standard_roles(organization)}
    if unknown:
        raise ServiceError('One of the standard roles is not available for your modules.')
    return created
