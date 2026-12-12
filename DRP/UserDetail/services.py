from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction

from AccessControl.models import Membership, Role
from AccessControl.services import (
    actor_can_assign_role, get_effective_permissions, get_membership, get_user_module_keys,
    get_user_organization,
)
from Organization.models import Branch, Department, Module
from Organization.services import build_branding
from utils.exceptions import ServiceError

from .models import User


def build_me_payload(request):
    """Everything the frontend needs to know about the signed-in user: identity,
    organization, branding, enabled modules and permissions. Navigation is built from this."""
    user = request.user
    organization = get_user_organization(user)
    membership = get_membership(user)

    modules = []
    if organization is not None:
        keys = get_user_module_keys(user)
        modules = [
            {'key': m.key, 'name': m.name, 'icon': m.icon, 'is_core': m.is_core}
            for m in Module.objects.filter(key__in=keys, active=True)
        ]

    subscription = getattr(organization, 'subscription', None)
    brand = build_branding(organization, user)

    return {
        'user': {
            'id': user.pk,
            'email': user.email,
            'first_name': user.first_name,
            'last_name': user.last_name,
            'full_name': user.get_full_name() or user.email,
            'contact_number': user.contact_number,
            'theme': user.theme,
            'template': user.template,
        },
        'is_platform_admin': user.is_superuser,
        'organization': {'id': organization.pk, 'name': organization.name, 'slug': organization.slug}
        if organization else None,
        'membership': {
            'designation': membership.designation,
            'department': membership.department.name if membership.department_id else None,
            'all_branches': membership.all_branches,
            'branches': [b.name for b in membership.branches.all()],
            'roles': list(membership.roles.filter(active=True).values_list('name', flat=True)),
        } if membership else None,
        'branding': {
            'name': brand['name'], 'logo_url': brand['logo_url'], 'primary': brand['primary'],
            'accent': brand['accent'], 'template': brand['template'], 'theme': brand['theme'],
        },
        'subscription': {
            'status': subscription.effective_status,
            'access_level': subscription.access_level,
            'end_date': subscription.end_date,
        } if subscription else None,
        'modules': modules,
        'permissions': get_effective_permissions(user),
        'deployment_mode': settings.DRP_DEPLOYMENT_MODE,
    }


# ---------------------------------------------------------------------------
# Organization members
# ---------------------------------------------------------------------------
def _check_password(password):
    try:
        validate_password(password)
    except ValidationError as ex:
        raise ServiceError(' '.join(ex.messages))


def _resolve_references(organization, actor, data, membership=None):
    """Turns ids from the request into objects, always inside the organization, and
    refuses to give anyone more access than the acting user holds."""
    refs = {}
    actor_membership = get_membership(actor)
    actor_all_branches = actor.is_superuser or (actor_membership and actor_membership.all_branches)

    if 'department_id' in data:
        department = None
        if data['department_id'] is not None:
            department = Department.objects.filter(
                organization=organization, pk=data['department_id'], active=True).first()
            if department is None:
                raise ServiceError('Department not found.', 404)
        refs['department'] = department

    if 'reports_to_id' in data:
        manager = None
        if data['reports_to_id'] is not None:
            manager = Membership.objects.select_related('reports_to').filter(
                organization=organization, pk=data['reports_to_id'], active=True).first()
            if manager is None:
                raise ServiceError('Manager not found.', 404)
            node = manager
            while membership is not None and node is not None:  # no reporting loops
                if node.pk == membership.pk:
                    raise ServiceError('This would create a reporting loop.')
                node = node.reports_to
        refs['reports_to'] = manager

    if 'branch_ids' in data:
        branches = list(Branch.objects.filter(organization=organization, pk__in=data['branch_ids'], active=True))
        if len(branches) != len(set(data['branch_ids'])):
            raise ServiceError('One or more branches were not found.', 404)
        if not actor_all_branches:
            allowed = set(actor_membership.branches.values_list('pk', flat=True)) if actor_membership else set()
            if any(b.pk not in allowed for b in branches):
                raise ServiceError('You can only assign branches you have access to.', 403)
        refs['branches'] = branches

    if data.get('all_branches') and not actor_all_branches:
        raise ServiceError('You cannot give all-branch access.', 403)

    if 'role_ids' in data:
        roles = list(Role.objects.filter(organization=organization, pk__in=data['role_ids'], active=True))
        if len(roles) != len(set(data['role_ids'])):
            raise ServiceError('One or more roles were not found.', 404)
        for role in roles:
            if not actor_can_assign_role(actor, role):
                raise ServiceError(f'You cannot assign the "{role.name}" role because it grants access you do not have.', 403)
        refs['roles'] = roles

    return refs


def _check_employee_code(organization, code, exclude_pk=None):
    if code:
        clash = Membership.objects.filter(organization=organization, employee_code=code)
        if exclude_pk:
            clash = clash.exclude(pk=exclude_pk)
        if clash.exists():
            raise ServiceError('This employee code is already in use.')


def _apply_membership_fields(membership, data, refs):
    for field in ('employee_code', 'designation', 'all_branches'):
        if field in data:
            setattr(membership, field, data[field])
    for field in ('department', 'reports_to'):
        if field in refs:
            setattr(membership, field, refs[field])
    membership.save()
    if 'branches' in refs:
        membership.branches.set(refs['branches'])
    if 'roles' in refs:
        membership.roles.set(refs['roles'])


@transaction.atomic
def create_member(organization, actor, data):
    if not data.get('email') or not data.get('password'):
        raise ServiceError('Email and password are required.')
    email = data['email'].strip().lower()

    if Membership.objects.filter(organization=organization, active=True).count() >= organization.user_limit:
        raise ServiceError('The user limit for this organization has been reached.')
    if User.objects.filter(email__iexact=email).exists():
        raise ServiceError('A user with this email already exists.')
    _check_password(data['password'])
    _check_employee_code(organization, data.get('employee_code', ''))
    refs = _resolve_references(organization, actor, data)

    user = User.objects.create_user(
        email=email, password=data['password'],
        first_name=data.get('first_name', ''), last_name=data.get('last_name', ''),
        contact_number=data.get('contact_number', ''),
    )
    membership = Membership(organization=organization, user=user)
    _apply_membership_fields(membership, data, refs)
    return membership


@transaction.atomic
def update_member(membership, actor, data):
    organization = membership.organization
    _check_employee_code(organization, data.get('employee_code', ''), exclude_pk=membership.pk)
    refs = _resolve_references(organization, actor, data, membership=membership)

    user = membership.user
    for field in ('first_name', 'last_name', 'contact_number'):
        if field in data:
            setattr(user, field, data[field])
    if data.get('password'):
        _check_password(data['password'])
        user.set_password(data['password'])
    user.save()

    _apply_membership_fields(membership, data, refs)
    return membership


@transaction.atomic
def reactivate_member(membership):
    if not membership.active:
        organization = membership.organization
        if Membership.objects.filter(organization=organization, active=True).count() >= organization.user_limit:
            raise ServiceError('The user limit for this organization has been reached.')
        membership.active = True
        membership.save(update_fields=['active', 'updated_at'])
        membership.user.is_active = True
        membership.user.save(update_fields=['is_active'])
    return membership


@transaction.atomic
def deactivate_member(membership, actor):
    """Deactivation, never deletion: history stays linked to the person."""
    if membership.user_id == actor.pk:
        raise ServiceError('You cannot deactivate your own account.')
    membership.active = False
    membership.save(update_fields=['active', 'updated_at'])
    membership.user.is_active = False
    membership.user.save(update_fields=['is_active'])
    return membership
