from django.conf import settings
from django.db import transaction
from django.utils import timezone

from utils.exceptions import ServiceError

from .models import Branch, Module, Organization, OrganizationModule, OrganizationSettings, Subscription
from .registry import get_registered_modules


def sync_modules():
    """Makes the Module table match the registry. Safe to run on every migrate."""
    definitions = get_registered_modules()
    for definition in definitions:
        Module.objects.update_or_create(key=definition.key, defaults={
            'name': definition.name,
            'description': definition.description,
            'icon': definition.icon,
            'sort_order': definition.sort_order,
            'is_core': definition.is_core,
        })
    by_key = {m.key: m for m in Module.objects.all()}
    for definition in definitions:
        module = by_key[definition.key]
        module.requires.set([by_key[k] for k in definition.requires if k in by_key])
        module.enhanced_by.set([by_key[k] for k in definition.enhanced_by if k in by_key])


@transaction.atomic
def set_module_enabled(organization, key, enabled):
    """The only supported way to switch a module on or off for an organization.
    Data is never deleted: switching a module off just hides it."""
    module = Module.objects.filter(key=key, active=True).first()
    if module is None:
        raise ServiceError(f'Module "{key}" does not exist.', 404)
    if module.is_core:
        raise ServiceError('The core platform is always enabled.')

    enabled_keys = set(
        OrganizationModule.objects.filter(organization=organization, enabled=True)
        .values_list('module__key', flat=True)
    )

    if enabled:
        missing = [m.name for m in module.requires.exclude(is_core=True).exclude(key__in=enabled_keys)]
        if missing:
            raise ServiceError(f'{module.name} requires: {", ".join(missing)}.')
    else:
        blockers = [
            m.name for m in module.required_by.filter(key__in=enabled_keys)
        ]
        if blockers:
            raise ServiceError(f'Cannot disable {module.name} while these modules need it: {", ".join(blockers)}.')

    link, _ = OrganizationModule.objects.get_or_create(organization=organization, module=module)
    organization.__dict__.pop('_drp_enabled_modules', None)  # the per-request cache of enabled modules
    link.enabled = enabled
    if enabled:
        link.enabled_at = timezone.now()
    link.save()
    if enabled and key == 'finance':
        from Finance.postings import backfill
        from Finance.services import ensure_accounts
        ensure_accounts(organization)
        backfill(organization)
    if enabled:                                # the usual roles for this module's work
        from AccessControl.services import add_standard_roles, standard_roles
        add_standard_roles(organization, None, [r['key'] for r in standard_roles(organization) if r['module'] == key])
    return link


@transaction.atomic
def create_organization(*, name, slug, admin_email, admin_password, admin_first_name='', email='',
                        contact_number='', module_keys=(), plan_name='', user_limit=1000):
    """Creates a complete, usable organization: settings, subscription, head office,
    the Administrator role, the first admin user and the chosen modules."""
    from AccessControl.models import Membership
    from AccessControl.services import ensure_admin_role
    from django.contrib.auth import get_user_model
    from django.contrib.auth.password_validation import validate_password
    from django.core.exceptions import ValidationError

    if settings.DRP_DEPLOYMENT_MODE == 'dedicated' and Organization.objects.exists():
        raise ServiceError('A dedicated installation supports a single organization.')

    User = get_user_model()
    if User.objects.filter(email__iexact=admin_email).exists():
        raise ServiceError('A user with this email already exists.')
    try:
        validate_password(admin_password)
    except ValidationError as ex:
        raise ServiceError(' '.join(ex.messages))

    organization = Organization(name=name, slug=slug, email=email, contact_number=contact_number,
                                user_limit=user_limit)
    try:
        organization.full_clean()
    except ValidationError as ex:
        raise ServiceError(' '.join(m for msgs in ex.message_dict.values() for m in msgs))
    organization.save()

    defaults = settings.DRP_DEFAULT_BRANDING
    OrganizationSettings.objects.create(
        organization=organization,
        brand_primary=defaults['primary'], brand_accent=defaults['accent'],
        template=defaults['template'], default_theme=defaults['theme'],
    )
    Subscription.objects.create(organization=organization, plan_name=plan_name, status=Subscription.ACTIVE)
    branch = Branch.objects.create(organization=organization, name='Head Office', code='HO', is_head_office=True)

    # Dependencies first: enable in catalog order, stopping on a missing requirement.
    for module in Module.objects.filter(key__in=module_keys, active=True).order_by('sort_order'):
        set_module_enabled(organization, module.key, True)

    admin_role = ensure_admin_role(organization)
    from AccessControl.services import add_standard_roles, standard_roles
    add_standard_roles(organization, None, [r['key'] for r in standard_roles(organization)])
    user = User.objects.create_user(email=admin_email, password=admin_password, first_name=admin_first_name)
    membership = Membership.objects.create(
        organization=organization, user=user, designation='Administrator', all_branches=True,
    )
    membership.branches.add(branch)
    membership.roles.add(admin_role)
    return organization, user


def get_module_setting(organization, module_key, key, default=None):
    """An organization's value for a module setting (see ModuleSetting), or `default`."""
    from .models import ModuleSetting
    setting = ModuleSetting.objects.filter(organization=organization, module_key=module_key, key=key).first()
    return setting.value if setting is not None else default


def build_branding(organization, user=None):
    """Branding the interface should use: platform defaults, then the organization's
    settings, then the signed-in user's own theme and template choice."""
    brand = dict(settings.DRP_DEFAULT_BRANDING)
    if organization is not None:
        brand['name'] = organization.name
        brand['tagline'] = ''
        org_settings = getattr(organization, 'settings', None)
        if org_settings is not None:
            brand['logo_url'] = org_settings.logo.url if org_settings.logo else ''
            brand['primary'] = org_settings.brand_primary
            brand['accent'] = org_settings.brand_accent
            brand['template'] = org_settings.template
            brand['theme'] = org_settings.default_theme
    if user is not None and getattr(user, 'is_authenticated', False):
        if user.theme:
            brand['theme'] = user.theme
        if user.template:
            brand['template'] = user.template
    return brand
