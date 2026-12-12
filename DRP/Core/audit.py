"""The audit log. Every create, change and delete of a company record is written down automatically,
with who did it and what the old and new values were. Nothing here can change the business action
that triggered it: a failure to log is reported, never raised."""
import logging
from decimal import Decimal

from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver

from utils import events, request_context

from .models import AuditEntry

log = logging.getLogger(__name__)

_request = request_context.current_request

# Records that change constantly or are themselves a log, so auditing them would only add noise.
SKIP_MODELS = {
    'Core.AuditEntry', 'Core.Notification', 'Inventory.StockMovement', 'Inventory.StockBalance', 'Inventory.BatchBalance',
    'Organization.DocumentSequence', 'Core.FileVersion',
}
SKIP_FIELDS = {'created_at', 'updated_at', 'last_login'}
SENSITIVE = ('password', 'secret', 'token')


class AuditMiddleware:
    """Remembers the current request so a signal deep in a service can tell who is acting."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = _request.set(request)
        try:
            return self.get_response(request)
        finally:
            _request.reset(token)


def _actor():
    request = _request.get()
    if request is None:
        return None, None
    user = getattr(request, 'user', None)
    ip = request.META.get('HTTP_X_FORWARDED_FOR', request.META.get('REMOTE_ADDR', '')).split(',')[0].strip() or None
    return (user if user is not None and user.is_authenticated else None), ip


def _label(model):
    return f'{model._meta.app_label}.{model._meta.object_name}'


def _audited(instance):
    return (not instance._meta.abstract and _label(type(instance)) not in SKIP_MODELS
            and any(f.name == 'organization' for f in instance._meta.concrete_fields))


def _plain(value):
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, Decimal):
        return format(value.normalize(), 'f')
    return str(value)[:200]


def _values(instance):
    return {f.attname: getattr(instance, f.attname) for f in instance._meta.concrete_fields
            if f.name not in SKIP_FIELDS and not any(word in f.name for word in SENSITIVE)}


def _write(organization_id, action, instance, summary, changes, user=None, ip=None):
    entry = AuditEntry(
        organization_id=organization_id, user=user, user_label=(user.email if user else ''), action=action,
        summary=summary[:300], changes=changes, ip_address=ip)
    if instance is not None:
        entry.model_label = _label(type(instance))
        entry.model_name = str(instance._meta.verbose_name).capitalize()
        entry.object_id = str(instance.pk)
        try:
            entry.object_repr = str(instance)[:200]
        except Exception:
            entry.object_repr = f'#{instance.pk}'
    entry.save()


@receiver(pre_save, dispatch_uid='drp_audit_pre_save')
def remember_old_values(sender, instance, raw=False, **kwargs):
    if raw or not instance.pk or not _audited(instance):
        return
    try:
        instance._audit_old = sender._base_manager.filter(pk=instance.pk).values().first()
    except Exception:
        instance._audit_old = None


@receiver(post_save, dispatch_uid='drp_audit_post_save')
def record_save(sender, instance, created, raw=False, **kwargs):
    if raw or not _audited(instance):
        return
    try:
        user, ip = _actor()
        name = str(instance._meta.verbose_name)
        if created:
            _write(instance.organization_id, AuditEntry.CREATED, instance, f'Created {name} {instance}', {}, user, ip)
            return
        old = getattr(instance, '_audit_old', None)
        if old is None:
            return
        changes = {}
        for attname, new in _values(instance).items():
            if attname in old and old[attname] != new:
                changes[attname] = [_plain(old[attname]), _plain(new)]
        if not changes:
            return
        if 'status' in changes:
            summary = f'{name.capitalize()} {instance}: status {changes["status"][0]} to {changes["status"][1]}'
        else:
            summary = f'Changed {name} {instance}: ' + ', '.join(k.replace('_id', '').replace('_', ' ') for k in list(changes)[:6])
        _write(instance.organization_id, AuditEntry.UPDATED, instance, summary, changes, user, ip)
    except Exception:
        log.exception('Could not write an audit entry')


@receiver(post_delete, dispatch_uid='drp_audit_post_delete')
def record_delete(sender, instance, **kwargs):
    if not _audited(instance):
        return
    try:
        user, ip = _actor()
        _write(instance.organization_id, AuditEntry.DELETED, instance, f'Deleted {instance._meta.verbose_name} {instance}', {}, user, ip)
    except Exception:
        log.exception('Could not write an audit entry')


def record(organization, action, summary, *, user=None, ip=None):
    """For things that are not a record changing, such as signing in."""
    try:
        actor, request_ip = _actor()
        user = user or actor
        _write(organization.pk, action, None, summary, {}, user, ip or request_ip)
    except Exception:
        log.exception('Could not write an audit entry')


def _membership_org(user):
    from AccessControl.services import get_user_organization
    return get_user_organization(user)


@events.on('auth.signed_in')
def signed_in(user, **kwargs):
    organization = _membership_org(user)
    if organization:
        record(organization, AuditEntry.SIGNED_IN, f'{user.email} signed in', user=user)


@events.on('auth.signed_out')
def signed_out(user, **kwargs):
    organization = _membership_org(user)
    if organization:
        record(organization, AuditEntry.SIGNED_OUT, f'{user.email} signed out', user=user)


@events.on('auth.sign_in_failed')
def sign_in_failed(user, **kwargs):
    organization = _membership_org(user)
    if organization:
        record(organization, AuditEntry.SIGN_IN_FAILED, f'Failed sign-in attempt for {user.email}', user=user)
