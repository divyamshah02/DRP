"""What a DRP platform administrator does to customer organizations.

Every function here works on organizations the caller picked explicitly, so these must only
be reached through the platform-admin decorators (utils.decorators.check_platform_admin)."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Count, Prefetch, Q
from django.utils import timezone

from AccessControl.models import Membership
from AccessControl.services import ensure_admin_role
from Organization.models import Module, Organization, OrganizationModule, Subscription
from Organization.services import create_organization, set_module_enabled
from utils.exceptions import ServiceError

User = get_user_model()


# ---------------------------------------------------------------------------
# Subscription status
# ---------------------------------------------------------------------------
def effective_status_q(status, prefix=''):
    """A Q matching subscriptions whose *effective* status (stored status plus dates) is `status`.
    `prefix` is the path to the subscription, for example 'subscription__'."""
    today = timezone.localdate()
    f = lambda name: f'{prefix}{name}'
    if status == Subscription.SUSPENDED:
        return Q(**{f('status'): Subscription.SUSPENDED})
    if status == Subscription.EXPIRED:
        return (Q(**{f('status'): Subscription.EXPIRED})
                | Q(**{f('status'): Subscription.ACTIVE, f('end_date__lt'): today})
                | Q(**{f('status'): Subscription.TRIAL, f('trial_ends_on__lt'): today}))
    if status == Subscription.TRIAL:
        return Q(**{f('status'): Subscription.TRIAL}) & (
            Q(**{f('trial_ends_on__isnull'): True}) | Q(**{f('trial_ends_on__gte'): today}))
    if status == Subscription.ACTIVE:
        return Q(**{f('status'): Subscription.ACTIVE}) & (
            Q(**{f('end_date__isnull'): True}) | Q(**{f('end_date__gte'): today}))
    raise ServiceError(f'Unknown subscription status "{status}".')


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------
def organizations_queryset():
    return (
        Organization.objects.select_related('subscription')
        .prefetch_related(Prefetch(
            'module_links',
            queryset=OrganizationModule.objects.filter(enabled=True, module__is_core=False, module__active=True)
            .select_related('module').order_by('module__sort_order'),
            to_attr='enabled_links'))
    )


def _user_counts(organization_ids):
    rows = (Membership.objects.filter(organization_id__in=organization_ids, active=True)
            .values('organization_id').annotate(total=Count('id')))
    return {row['organization_id']: row['total'] for row in rows}


def serialize_organizations(organizations):
    organizations = list(organizations)
    counts = _user_counts([o.pk for o in organizations])
    return [serialize_organization(o, counts.get(o.pk, 0)) for o in organizations]


def serialize_organization(organization, user_count=None):
    subscription = getattr(organization, 'subscription', None)
    if user_count is None:
        user_count = Membership.objects.filter(organization=organization, active=True).count()
    links = getattr(organization, 'enabled_links', None)
    if links is None:
        links = organization.module_links.filter(enabled=True, module__is_core=False, module__active=True) \
            .select_related('module').order_by('module__sort_order')
    return {
        'id': organization.pk, 'name': organization.name, 'slug': organization.slug,
        'legal_name': organization.legal_name, 'email': organization.email,
        'contact_number': organization.contact_number, 'active': organization.active,
        'user_limit': organization.user_limit, 'user_count': user_count,
        'created_at': organization.created_at,
        'modules': [{'key': link.module.key, 'name': link.module.name} for link in links],
        'subscription': serialize_subscription(subscription),
    }


def serialize_subscription(subscription):
    if subscription is None:
        return None
    return {
        'plan_name': subscription.plan_name, 'status': subscription.status,
        'effective_status': subscription.effective_status, 'access_level': subscription.access_level,
        'start_date': subscription.start_date, 'end_date': subscription.end_date,
        'trial_ends_on': subscription.trial_ends_on, 'renewed_at': subscription.renewed_at,
    }


def module_states(organization=None):
    """The module catalog with, for an organization, what is switched on and why something cannot be."""
    modules = list(Module.objects.filter(active=True).prefetch_related('requires', 'enhanced_by'))
    enabled = set()
    if organization is not None:
        enabled = set(OrganizationModule.objects.filter(organization=organization, enabled=True)
                      .values_list('module__key', flat=True))
    names = {m.key: m.name for m in modules}
    from AccessControl.models import Permission
    built = set(Permission.objects.values_list('module_key', flat=True))  # a module with permissions has pages
    states = []
    for module in modules:
        requires = [m.key for m in module.requires.all() if not m.is_core]
        states.append({
            'key': module.key, 'name': module.name, 'description': module.description, 'icon': module.icon,
            'is_core': module.is_core, 'built': module.is_core or module.key in built,
            'enabled': module.is_core or module.key in enabled,
            'requires': requires, 'requires_names': [names.get(k, k) for k in requires],
            'enhanced_by': [m.key for m in module.enhanced_by.all()],
        })
    return states


def organization_detail(organization):
    data = serialize_organization(organization)
    data['modules'] = module_states(organization)
    return data


def list_members(organization):
    memberships = (Membership.objects.filter(organization=organization)
                   .select_related('user').prefetch_related('roles').order_by('-active', 'user__email'))
    return [{
        'id': m.user_id, 'name': m.user.get_full_name() or m.user.email, 'email': m.user.email,
        'designation': m.designation, 'active': m.active and m.user.is_active,
        'roles': [r.name for r in m.roles.all()], 'last_login': m.user.last_login,
        'is_administrator': any(r.is_system for r in m.roles.all()),
    } for m in memberships]


def summary():
    """The numbers on the platform dashboard."""
    today = timezone.localdate()
    organizations = Organization.objects.all()
    subscriptions = Subscription.objects.filter(organization__active=True)
    soon = today + timedelta(days=30)
    expiring = subscriptions.filter(
        Q(status=Subscription.ACTIVE, end_date__gte=today, end_date__lte=soon)
        | Q(status=Subscription.TRIAL, trial_ends_on__gte=today, trial_ends_on__lte=soon)).count()

    by_status = {s: subscriptions.filter(effective_status_q(s)).count()
                 for s in (Subscription.TRIAL, Subscription.ACTIVE, Subscription.EXPIRED, Subscription.SUSPENDED)}
    adoption = (OrganizationModule.objects.filter(enabled=True, module__is_core=False, module__active=True,
                                                  organization__active=True)
                .values('module__key', 'module__name', 'module__sort_order').annotate(total=Count('id'))
                .order_by('module__sort_order'))
    recent = organizations_queryset().order_by('-created_at', '-pk')[:5]
    return {
        'organizations': organizations.count(), 'active_organizations': organizations.filter(active=True).count(),
        'users': Membership.objects.filter(active=True, organization__active=True).count(),
        'by_status': by_status, 'expiring_soon': expiring,
        'modules': [{'key': r['module__key'], 'name': r['module__name'], 'organizations': r['total']} for r in adoption],
        'recent': serialize_organizations(recent),
    }


# ---------------------------------------------------------------------------
# Changing
# ---------------------------------------------------------------------------
@transaction.atomic
def create_customer(data):
    """A new customer: organization, first administrator, subscription and modules in one go."""
    status = data.get('status', Subscription.ACTIVE)
    trial_ends_on = data.get('trial_ends_on')
    if status == Subscription.TRIAL and not trial_ends_on:
        trial_ends_on = timezone.localdate() + timedelta(days=14)
    organization, admin = create_organization(
        name=data['name'].strip(), slug=data['slug'].strip().lower(), admin_email=data['admin_email'].strip().lower(),
        admin_password=data['admin_password'], admin_first_name=data.get('admin_first_name', ''),
        email=data.get('email', ''), contact_number=data.get('contact_number', ''),
        module_keys=data.get('module_keys', []), plan_name=data.get('plan_name', ''),
        user_limit=data.get('user_limit', 1000),
    )
    update_subscription(organization, {
        'status': status, 'end_date': data.get('end_date'), 'trial_ends_on': trial_ends_on,
    })
    return organization


@transaction.atomic
def update_organization(organization, data):
    if 'name' in data:
        name = data['name'].strip()
        if not name:
            raise ServiceError('The organization name is required.')
        organization.name = name
    for field in ('legal_name', 'contact_number'):
        if field in data:
            setattr(organization, field, data[field])
    if 'email' in data:
        if data['email']:
            try:
                validate_email(data['email'])
            except ValidationError:
                raise ServiceError('Enter a valid email address.')
        organization.email = data['email']
    if 'user_limit' in data:
        in_use = Membership.objects.filter(organization=organization, active=True).count()
        if data['user_limit'] < max(in_use, 1):
            raise ServiceError(f'The user limit cannot be lower than the {in_use} active user(s) already in the organization.')
        organization.user_limit = data['user_limit']
    if 'active' in data:
        organization.active = data['active']
    organization.save()
    return organization


@transaction.atomic
def update_subscription(organization, data):
    subscription = Subscription.objects.select_for_update().filter(organization=organization).first()
    if subscription is None:
        subscription = Subscription(organization=organization)

    status = data.get('status', subscription.status)
    if status not in dict(Subscription.STATUS_CHOICES):
        raise ServiceError(f'Unknown subscription status "{status}".')
    start = data.get('start_date', subscription.start_date)
    end = data.get('end_date', subscription.end_date)
    trial_end = data.get('trial_ends_on', subscription.trial_ends_on)
    if start and end and end < start:
        raise ServiceError('The end date cannot be before the start date.')
    if trial_end and start and trial_end < start:
        raise ServiceError('The trial end date cannot be before the start date.')

    if end and subscription.end_date and end > subscription.end_date:
        subscription.renewed_at = timezone.now()
    subscription.plan_name = data.get('plan_name', subscription.plan_name)
    subscription.status = status
    subscription.start_date = start
    subscription.end_date = end
    subscription.trial_ends_on = trial_end
    subscription.save()
    return subscription


def set_module(organization, key, enabled):
    return set_module_enabled(organization, key, enabled)


@transaction.atomic
def add_administrator(organization, data):
    email = (data.get('email') or '').strip().lower()
    password = data.get('password') or ''
    if not email or not password:
        raise ServiceError('Email and password are required.')
    try:
        validate_email(email)
    except ValidationError:
        raise ServiceError('Enter a valid email address.')
    if User.objects.filter(email__iexact=email).exists():
        raise ServiceError('A user with this email already exists.')
    if Membership.objects.filter(organization=organization, active=True).count() >= organization.user_limit:
        raise ServiceError('The user limit for this organization has been reached.')
    _check_password(password)

    user = User.objects.create_user(email=email, password=password, first_name=data.get('first_name', ''))
    membership = Membership.objects.create(organization=organization, user=user, designation='Administrator',
                                           all_branches=True)
    membership.roles.add(ensure_admin_role(organization))
    return membership


def _member(organization, user_id):
    membership = Membership.objects.filter(organization=organization, user_id=user_id).select_related('user').first()
    if membership is None:
        raise ServiceError('User not found.', 404)
    return membership


def _check_password(password):
    try:
        validate_password(password)
    except ValidationError as ex:
        raise ServiceError(' '.join(ex.messages))


@transaction.atomic
def set_member_password(organization, user_id, password):
    membership = _member(organization, user_id)
    _check_password(password)
    membership.user.set_password(password)
    membership.user.save(update_fields=['password'])
    return membership


@transaction.atomic
def set_member_active(organization, user_id, active):
    membership = _member(organization, user_id)
    if active:
        if Membership.objects.filter(organization=organization, active=True).count() >= organization.user_limit \
                and not membership.active:
            raise ServiceError('The user limit for this organization has been reached.')
    else:
        remaining_admins = Membership.objects.filter(
            organization=organization, active=True, roles__is_system=True).exclude(pk=membership.pk).distinct().count()
        if membership.roles.filter(is_system=True).exists() and remaining_admins == 0:
            raise ServiceError('This is the last active administrator. Add another one first.')
    membership.active = active
    membership.save(update_fields=['active', 'updated_at'])
    membership.user.is_active = active
    membership.user.save(update_fields=['is_active'])
    return membership
