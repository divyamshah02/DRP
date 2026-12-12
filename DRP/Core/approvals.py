"""Approval workflows: a document that needs sign-off goes through the steps of a flow, each step
approved by someone with a given role (or one named person), before the real action happens.

  Flow    : the rule. "Purchase orders of 5,000 or more need a Finance Manager, then the Director."
  Request : one document sent through a flow. It copies the flow's steps when it is sent.
  The action (approve the order, post the bill...) runs automatically when the last step approves.
"""
import contextvars
from contextlib import contextmanager

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from AccessControl.models import Membership
from AccessControl.services import apply_scope, get_enabled_module_keys, get_membership, has_permission
from utils import approvals as hooks
from utils.exceptions import ServiceError

from .models import ApprovalFlow, ApprovalFlowStep, ApprovalRequest, ApprovalStep, Notification
from .notifications import notify
from .targets import TARGETS, get_target

_bypass = contextvars.ContextVar('drp_approval_bypass', default=False)
MAX_STEPS = 5


@contextmanager
def _approved_by_workflow():
    token = _bypass.set(True)
    try:
        yield
    finally:
        _bypass.reset(token)


# ---------------------------------------------------------------------------
# Which flow applies
# ---------------------------------------------------------------------------
def find_flow(organization, doc_type, amount=None):
    """The most specific active flow for this kind of document and amount, or None."""
    flows = ApprovalFlow.objects.filter(organization=organization, doc_type=doc_type, active=True).prefetch_related('steps')
    for flow in flows:                                   # ordered by the highest threshold first
        if not flow.steps.all():
            continue
        if flow.min_amount is None or amount is None or amount >= flow.min_amount:
            return flow
    return None


def _flow_for(doc_type, document):
    target = get_target(doc_type)
    if target is None or target.module not in get_enabled_module_keys(document.organization):
        return None
    return find_flow(document.organization, doc_type, target.amount_of(document))


def _gate(doc_type, document, user):
    if _bypass.get():
        return
    flow = _flow_for(doc_type, document)
    if flow is None:
        return
    if ApprovalRequest.objects.filter(organization=document.organization, doc_type=doc_type, object_id=document.pk,
                                      status=ApprovalRequest.APPROVED).exists():
        return
    raise ServiceError(f'The "{flow.name}" workflow applies, so this needs sign-off first. Send it for approval.', 409)


hooks.register(_gate, lambda doc_type, document: _flow_for(doc_type, document) is not None)


# ---------------------------------------------------------------------------
# Who may decide
# ---------------------------------------------------------------------------
def _can_decide_step(user, step):
    if step.user_id:
        return step.user_id == user.pk
    membership = get_membership(user)
    return bool(step.role_id and membership and membership.roles.filter(pk=step.role_id, active=True).exists())


def step_approvers(organization, step):
    from django.contrib.auth import get_user_model
    if step.user_id:
        return [step.user]
    ids = Membership.objects.filter(organization=organization, active=True, user__is_active=True,
                                    roles=step.role_id, roles__active=True).values_list('user_id', flat=True)
    return list(get_user_model().objects.filter(pk__in=list(ids)))


def current_step(approval):
    return next((s for s in approval.steps.all() if s.decision == ApprovalStep.WAITING), None) if approval.status == ApprovalRequest.PENDING else None


def can_decide(user, approval):
    step = current_step(approval)
    if step is None or not _can_decide_step(user, step):
        return False
    return approval.allow_self_approval or approval.requested_by_id != user.pk


def waiting_for(user):
    """Pending requests whose current step this user can decide."""
    membership = get_membership(user)
    if membership is None:
        return ApprovalRequest.objects.none()
    role_ids = list(membership.roles.filter(active=True).values_list('pk', flat=True))
    steps = ApprovalStep.objects.filter(decision=ApprovalStep.WAITING).filter(Q(user=user) | Q(role_id__in=role_ids))
    ids = [s.request_id for s in steps.select_related('request') if s.request.status == ApprovalRequest.PENDING
           and not ApprovalStep.objects.filter(request_id=s.request_id, decision=ApprovalStep.WAITING, position__lt=s.position).exists()]
    return ApprovalRequest.objects.filter(organization=membership.organization, pk__in=ids)


# ---------------------------------------------------------------------------
# Flows
# ---------------------------------------------------------------------------
def _step_label(role=None, user=None):
    return role.name if role else (user.get_full_name() or user.email)


def save_flow(organization, data, flow=None):
    name = (data.get('name') or '').strip()
    if not name:
        raise ServiceError('Give the workflow a name.')
    doc_type = data.get('doc_type') if flow is None else flow.doc_type
    target = get_target(doc_type)
    if target is None:
        raise ServiceError('Choose what kind of document the workflow covers.')
    if target.module not in get_enabled_module_keys(organization):
        raise ServiceError(f'The {target.module} module is not switched on.')
    if ApprovalFlow.objects.filter(organization=organization, name__iexact=name).exclude(pk=flow.pk if flow else None).exists():
        raise ServiceError('A workflow with this name already exists.')
    min_amount = data.get('min_amount')
    if min_amount is not None and (min_amount < 0 or not target.amount_attr):
        raise ServiceError('A minimum amount needs a document that has an amount, and cannot be negative.')

    steps = data.get('steps') or []
    if not steps:
        raise ServiceError('Add at least one approval step.')
    if len(steps) > MAX_STEPS:
        raise ServiceError(f'A workflow can have up to {MAX_STEPS} steps.')

    from AccessControl.models import Role
    from django.contrib.auth import get_user_model
    resolved = []
    for number, step in enumerate(steps, 1):
        role = Role.objects.filter(organization=organization, pk=step.get('role_id'), active=True).first() if step.get('role_id') else None
        user = None
        if step.get('user_id'):
            user = get_user_model().objects.filter(pk=step['user_id'], is_active=True, membership__organization=organization).first()
        if (role is None) == (user is None):
            raise ServiceError(f'Step {number}: choose either a role or a person to approve.')
        resolved.append((role, user))

    with transaction.atomic():
        if flow is None:
            flow = ApprovalFlow(organization=organization, doc_type=doc_type)
        flow.name, flow.min_amount = name[:120], min_amount
        flow.allow_self_approval = bool(data.get('allow_self_approval'))
        if 'active' in data:
            flow.active = bool(data['active'])
        flow.save()
        flow.steps.all().delete()
        ApprovalFlowStep.objects.bulk_create([ApprovalFlowStep(flow=flow, position=i, role=role, user=user)
                                              for i, (role, user) in enumerate(resolved, 1)])
    return flow


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------
def _visible_document(user, target, organization, object_id):
    model = target.model_class()
    queryset = model.objects.filter(organization=organization, pk=object_id)
    return apply_scope(user, queryset, target.view_permission, owner_field='created_by', branch_field=None, department_field=None).first()


@transaction.atomic
def submit(organization, user, doc_type, object_id, note=''):
    target = get_target(doc_type)
    if target is None or target.module not in get_enabled_module_keys(organization):
        raise ServiceError('That kind of document cannot be sent for approval.', 404)
    if not has_permission(user, target.manage_permission):
        raise ServiceError('You do not have permission to send this for approval.', 403)
    document = _visible_document(user, target, organization, object_id)
    if document is None:
        raise ServiceError('Document not found.', 404)
    return _submit_document(target, document, user, note)


def _submit_document(target, document, user, note=''):
    document = type(document).objects.select_for_update().get(pk=document.pk)
    if document.status not in target.statuses:
        raise ServiceError(f'{document.number} is {document.get_status_display().lower()} and cannot be sent for approval.')
    flow = _flow_for(target.key, document)
    if flow is None:
        raise ServiceError('No approval workflow applies to this document. It can be approved directly.')
    organization = document.organization
    if ApprovalRequest.objects.filter(organization=organization, doc_type=target.key, object_id=document.pk,
                                      status__in=(ApprovalRequest.PENDING, ApprovalRequest.APPROVED)).exists():
        raise ServiceError('This document is already with the approval workflow.')

    approval = ApprovalRequest.objects.create(
        organization=organization, flow=flow, flow_name=flow.name, allow_self_approval=flow.allow_self_approval,
        doc_type=target.key, object_id=document.pk, doc_number=document.number, doc_title=_title(target, document),
        doc_url=target.url_of(document), amount=target.amount_of(document), requested_by=user, note=(note or '')[:300])
    ApprovalStep.objects.bulk_create([
        ApprovalStep(request=approval, position=s.position, role=s.role, user=s.user, label=_step_label(s.role, s.user))
        for s in flow.steps.select_related('role', 'user')])
    _notify_current(approval)
    return approval


def _title(target, document):
    name = getattr(document, 'supplier', None) or getattr(getattr(document, 'customer', None), 'name', None) \
        or getattr(getattr(document, 'employee', None), 'full_name', None) or getattr(getattr(document, 'vendor', None), 'name', None) or ''
    return f'{target.label}{" · " + name if name else ""}'[:200]


def _notify_current(approval):
    step = current_step(approval)
    if step is None:
        return
    amount = f' for {approval.amount}' if approval.amount is not None else ''
    notify(approval.organization, step_approvers(approval.organization, step), f'{approval.doc_number} needs your approval',
           body=f'{approval.doc_title}{amount}. Asked by {approval.requested_by.get_full_name() or approval.requested_by.email}.',
           link='/approvals/', level=Notification.WARNING, kind='approval.request',
           dedupe_key=f'approval-{approval.pk}-step-{step.position}', exclude=None if approval.allow_self_approval else approval.requested_by)


@transaction.atomic
def decide(approval, user, approve, comment=''):
    approval = ApprovalRequest.objects.select_for_update().get(pk=approval.pk)
    if approval.status != ApprovalRequest.PENDING:
        raise ServiceError(f'This request is already {approval.get_status_display().lower()}.')
    step = current_step(approval)
    if step is None or not _can_decide_step(user, step):
        raise ServiceError('This step is not waiting on you.', 403)
    if approval.requested_by_id == user.pk and not approval.allow_self_approval:
        raise ServiceError('You sent this for approval, so someone else has to decide it.', 403)
    if not approve and not (comment or '').strip():
        raise ServiceError('Say why you are rejecting it.')

    target = get_target(approval.doc_type)
    document = target.model_class().objects.select_for_update().filter(organization=approval.organization, pk=approval.object_id).first()
    if document is None or document.status not in target.statuses:
        raise ServiceError('The document has changed since it was sent. Cancel this request and send it again.')

    now = timezone.now()
    Notification.objects.filter(dedupe_key__startswith=f'approval-{approval.pk}-step-{step.position}', read_at__isnull=True).update(read_at=now)
    step.decision = ApprovalStep.APPROVED if approve else ApprovalStep.REJECTED
    step.decided_by, step.decided_at, step.comment = user, now, (comment or '')[:300]
    step.save()

    if not approve:
        approval.status, approval.decided_at = ApprovalRequest.REJECTED, now
        approval.save()
        if target.reject:
            with _approved_by_workflow():
                target.reject(document, user, comment)
        notify(approval.organization, [approval.requested_by], f'{approval.doc_number} was rejected', body=(comment or '')[:300],
               link=approval.doc_url, level=Notification.DANGER, kind='approval.decided', dedupe_key=f'approval-{approval.pk}-rejected')
        return approval

    remaining = [s for s in approval.steps.all() if s.decision == ApprovalStep.WAITING and s.pk != step.pk]
    if remaining:
        approval = ApprovalRequest.objects.get(pk=approval.pk)
        _notify_current(approval)
        return approval

    approval.status, approval.decided_at = ApprovalRequest.APPROVED, now
    approval.save()
    with _approved_by_workflow():
        target.execute(document, user, comment)
    notify(approval.organization, [approval.requested_by], f'{approval.doc_number} was approved', body=f'{approval.flow_name}: every step signed off.',
           link=approval.doc_url, level=Notification.SUCCESS, kind='approval.decided', dedupe_key=f'approval-{approval.pk}-approved')
    return approval


@transaction.atomic
def cancel(approval, user):
    approval = ApprovalRequest.objects.select_for_update().get(pk=approval.pk)
    if approval.status != ApprovalRequest.PENDING:
        raise ServiceError(f'This request is already {approval.get_status_display().lower()}.')
    if approval.requested_by_id != user.pk and not has_permission(user, 'core.workflow.manage'):
        raise ServiceError('Only the person who sent it, or a workflow manager, can cancel it.', 403)
    approval.status, approval.decided_at = ApprovalRequest.CANCELLED, timezone.now()
    approval.save()
    Notification.objects.filter(dedupe_key__startswith=f'approval-{approval.pk}-step-', read_at__isnull=True).update(read_at=approval.decided_at)
    return approval


def auto_submit(target, document, user):
    """Sends documents such as leave requests straight into the workflow that covers them."""
    try:
        with transaction.atomic():
            return _submit_document(target, document, user)
    except ServiceError:
        return None


def describe_types(organization):
    """The kinds of document workflows can cover in this company, for the form."""
    modules = get_enabled_module_keys(organization)
    return [{'key': t.key, 'label': t.label, 'action': t.action, 'has_amount': bool(t.amount_attr)}
            for t in TARGETS.values() if t.module in modules]
