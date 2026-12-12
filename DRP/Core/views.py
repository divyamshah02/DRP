from datetime import date

from django.db.models import Q
from django.http import FileResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser

from AccessControl.services import apply_scope, get_user_organization, has_permission, require_organization
from utils.decorators import authorize, handle_exceptions
from utils.pagination import paginate
from utils.responses import api_error, api_response

from . import approvals, files, notifications, reports
from .models import ApprovalFlow, ApprovalRequest, AuditEntry, Notification, StoredFile
from .targets import get_target


def _when(value):
    return value.isoformat() if value else None


# ---------------------------------------------------------------------------
# Audit log
# ---------------------------------------------------------------------------
def _audit_row(entry):
    return {
        'id': entry.pk, 'created_at': _when(entry.created_at), 'user': entry.user_id, 'user_label': entry.user_label,
        'action': entry.action, 'action_label': entry.get_action_display(), 'model_label': entry.model_label,
        'model_name': entry.model_name, 'object_id': entry.object_id, 'object_repr': entry.object_repr,
        'summary': entry.summary, 'changes': entry.changes, 'ip_address': entry.ip_address,
    }


class AuditViewSet(viewsets.ViewSet):
    @handle_exceptions
    def list(self, request):
        denied = authorize(request, 'core.audit.view')
        if denied:
            return denied
        queryset = AuditEntry.objects.filter(organization=require_organization(request.user))
        params = request.query_params
        for param, lookup in (('user', 'user_id'), ('action', 'action'), ('model', 'model_label'), ('object_id', 'object_id')):
            if params.get(param):
                queryset = queryset.filter(**{lookup: params[param]})
        if params.get('date_from'):
            queryset = queryset.filter(created_at__date__gte=params['date_from'])
        if params.get('date_to'):
            queryset = queryset.filter(created_at__date__lte=params['date_to'])
        search = (params.get('search') or '').strip()
        if search:
            queryset = queryset.filter(Q(summary__icontains=search) | Q(user_label__icontains=search) | Q(object_repr__icontains=search))
        return api_response(data=paginate(request, queryset, lambda rows: [_audit_row(r) for r in rows]))

    @action(detail=False, methods=['get'])
    @handle_exceptions
    def facets(self, request):
        """The users and kinds of record that appear in the log, for its filters."""
        denied = authorize(request, 'core.audit.view')
        if denied:
            return denied
        queryset = AuditEntry.objects.filter(organization=require_organization(request.user))
        models = sorted({(m, n) for m, n in queryset.exclude(model_label='').values_list('model_label', 'model_name').distinct()}, key=lambda x: x[1])
        users = queryset.exclude(user__isnull=True).values_list('user_id', 'user_label').distinct()
        return api_response(data={'models': [{'value': m, 'label': n} for m, n in models],
                                  'users': [{'value': i, 'label': l} for i, l in sorted(users, key=lambda x: x[1])]})


# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------
def _notification_row(n):
    return {'id': n.pk, 'title': n.title, 'body': n.body, 'link': n.link, 'level': n.level, 'kind': n.kind,
            'read': n.read_at is not None, 'created_at': _when(n.created_at)}


class NotificationViewSet(viewsets.ViewSet):
    @handle_exceptions
    def list(self, request):
        denied = authorize(request)
        if denied:
            return denied
        queryset = Notification.objects.filter(user=request.user)
        if request.query_params.get('unread') == 'true':
            queryset = queryset.filter(read_at__isnull=True)
        return api_response(data=paginate(request, queryset, lambda rows: [_notification_row(r) for r in rows]))

    @action(detail=False, methods=['get'])
    @handle_exceptions
    def summary(self, request):
        denied = authorize(request)
        if denied:
            return denied
        latest = Notification.objects.filter(user=request.user)[:8]
        return api_response(data={'unread': notifications.unread_count(request.user), 'latest': [_notification_row(n) for n in latest]})

    @action(detail=True, methods=['post'])
    @handle_exceptions
    def read(self, request, pk):
        denied = authorize(request)
        if denied:
            return denied
        notifications.mark_read(request.user, int(pk))
        return api_response(data={'unread': notifications.unread_count(request.user)})

    @action(detail=False, methods=['post'], url_path='read-all')
    @handle_exceptions
    def read_all(self, request):
        denied = authorize(request)
        if denied:
            return denied
        notifications.mark_read(request.user)
        return api_response(data={'unread': 0})


# ---------------------------------------------------------------------------
# Approval workflows (the rules) and approval requests
# ---------------------------------------------------------------------------
def _flow_row(flow):
    target = get_target(flow.doc_type)
    return {
        'id': flow.pk, 'name': flow.name, 'doc_type': flow.doc_type, 'doc_type_label': target.label if target else flow.doc_type,
        'min_amount': flow.min_amount, 'allow_self_approval': flow.allow_self_approval, 'active': flow.active,
        'steps': [{'position': s.position, 'role': s.role_id, 'user': s.user_id,
                   'label': approvals._step_label(s.role, s.user), 'kind': 'role' if s.role_id else 'person'} for s in flow.steps.select_related('role', 'user')],
    }


class WorkflowViewSet(viewsets.ViewSet):
    parser_classes = [JSONParser]

    def _find(self, request, pk):
        return ApprovalFlow.objects.filter(organization=require_organization(request.user), pk=pk).first()

    @handle_exceptions
    def list(self, request):
        denied = authorize(request, 'core.workflow.view')
        if denied:
            return denied
        queryset = ApprovalFlow.objects.filter(organization=require_organization(request.user)).prefetch_related('steps')
        if request.query_params.get('active') in ('true', 'false'):
            queryset = queryset.filter(active=request.query_params['active'] == 'true')
        if request.query_params.get('doc_type'):
            queryset = queryset.filter(doc_type=request.query_params['doc_type'])
        return api_response(data=paginate(request, queryset, lambda rows: [_flow_row(r) for r in rows]))

    @handle_exceptions
    def retrieve(self, request, pk):
        denied = authorize(request, 'core.workflow.view')
        if denied:
            return denied
        flow = self._find(request, pk)
        return api_response(data=_flow_row(flow)) if flow else api_error('Workflow not found.', status.HTTP_404_NOT_FOUND)

    @handle_exceptions
    def create(self, request):
        denied = authorize(request, 'core.workflow.manage')
        if denied:
            return denied
        flow = approvals.save_flow(require_organization(request.user), request.data)
        return api_response(data=_flow_row(flow), status_code=status.HTTP_201_CREATED)

    @handle_exceptions
    def update(self, request, pk):
        denied = authorize(request, 'core.workflow.manage')
        if denied:
            return denied
        flow = self._find(request, pk)
        if flow is None:
            return api_error('Workflow not found.', status.HTTP_404_NOT_FOUND)
        data = dict(request.data)
        if 'steps' not in data:                                   # for example just switching it off
            data['steps'] = [{'role_id': s.role_id, 'user_id': s.user_id} for s in flow.steps.all()]
        for key, value in (('name', flow.name), ('min_amount', flow.min_amount), ('allow_self_approval', flow.allow_self_approval)):
            data.setdefault(key, value)
        return api_response(data=_flow_row(approvals.save_flow(require_organization(request.user), data, flow)))

    @handle_exceptions
    def destroy(self, request, pk):
        denied = authorize(request, 'core.workflow.manage')
        if denied:
            return denied
        flow = self._find(request, pk)
        if flow is None:
            return api_error('Workflow not found.', status.HTTP_404_NOT_FOUND)
        flow.active = False
        flow.save(update_fields=['active', 'updated_at'])
        return api_response(data={'id': flow.pk, 'deactivated': True})

    @action(detail=False, methods=['get'])
    @handle_exceptions
    def options(self, request):
        """What a workflow form needs: the kinds of document, the roles and the people who can approve."""
        denied = authorize(request, 'core.workflow.view')
        if denied:
            return denied
        from AccessControl.models import Membership, Role
        organization = require_organization(request.user)
        roles = Role.objects.filter(organization=organization, active=True).order_by('name')
        people = Membership.objects.filter(organization=organization, active=True, user__is_active=True).select_related('user')
        return api_response(data={
            'types': approvals.describe_types(organization),
            'roles': [{'value': r.pk, 'label': r.name} for r in roles],
            'people': [{'value': m.user_id, 'label': m.user.get_full_name() or m.user.email} for m in people],
        })


def _approval_row(approval, user):
    target = get_target(approval.doc_type)
    steps = list(approval.steps.select_related('decided_by'))
    current = next((s for s in steps if s.decision == 'waiting'), None) if approval.status == ApprovalRequest.PENDING else None
    return {
        'id': approval.pk, 'doc_type': approval.doc_type, 'doc_type_label': target.label if target else approval.doc_type,
        'object_id': approval.object_id, 'number': approval.doc_number, 'title': approval.doc_title, 'url': approval.doc_url,
        'amount': approval.amount, 'flow_name': approval.flow_name, 'note': approval.note,
        'requested_by': approval.requested_by_id, 'requested_by_name': approval.requested_by.get_full_name() or approval.requested_by.email,
        'status': approval.status, 'status_label': approval.get_status_display(), 'created_at': _when(approval.created_at),
        'decided_at': _when(approval.decided_at),
        'steps': [{'position': s.position, 'label': s.label, 'decision': s.decision,
                   'decided_by_name': (s.decided_by.get_full_name() or s.decided_by.email) if s.decided_by else '',
                   'decided_at': _when(s.decided_at), 'comment': s.comment, 'current': current is not None and s.pk == current.pk} for s in steps],
        'can_decide': approvals.can_decide(user, approval),
        'can_cancel': approval.status == ApprovalRequest.PENDING and (approval.requested_by_id == user.pk or has_permission(user, 'core.workflow.manage')),
    }


class ApprovalViewSet(viewsets.ViewSet):
    parser_classes = [JSONParser]

    def _find(self, request, pk):
        return (ApprovalRequest.objects.filter(organization=require_organization(request.user), pk=pk)
                .select_related('requested_by').prefetch_related('steps').first())

    @handle_exceptions
    def list(self, request):
        denied = authorize(request)
        if denied:
            return denied
        user, organization = request.user, require_organization(request.user)
        scope = request.query_params.get('scope', 'mine')
        if scope == 'mine':
            queryset = approvals.waiting_for(user)
        elif scope == 'sent':
            queryset = ApprovalRequest.objects.filter(organization=organization, requested_by=user)
        elif scope == 'all':
            denied = authorize(request, 'core.workflow.view')
            if denied:
                return denied
            queryset = ApprovalRequest.objects.filter(organization=organization)
        else:
            return api_error('Unknown list.')
        if request.query_params.get('status'):
            queryset = queryset.filter(status=request.query_params['status'])
        queryset = queryset.select_related('requested_by').prefetch_related('steps').order_by('-id')
        return api_response(data=paginate(request, queryset, lambda rows: [_approval_row(r, user) for r in rows]))

    @handle_exceptions
    def retrieve(self, request, pk):
        denied = authorize(request)
        if denied:
            return denied
        approval = self._find(request, pk)
        user = request.user
        if approval is None or not (approval.requested_by_id == user.pk or approvals.can_decide(user, approval)
                                    or any(s.user_id == user.pk or s.decided_by_id == user.pk for s in approval.steps.all())
                                    or has_permission(user, 'core.workflow.view')):
            return api_error('Approval request not found.', status.HTTP_404_NOT_FOUND)
        return api_response(data=_approval_row(approval, user))

    @action(detail=False, methods=['get'])
    @handle_exceptions
    def types(self, request):
        denied = authorize(request)
        if denied:
            return denied
        return api_response(data=approvals.describe_types(require_organization(request.user)))

    @action(detail=False, methods=['get'], url_path='for-document')
    @handle_exceptions
    def for_document(self, request):
        """Where a document stands with the approval workflow, for the panel on its page."""
        denied = authorize(request)
        if denied:
            return denied
        user, organization = request.user, require_organization(request.user)
        doc_type = request.query_params.get('type', '')
        target = get_target(doc_type)
        object_id = request.query_params.get('id', '')
        if target is None or not object_id.isdigit():
            return api_response(data={'applies': False})
        document = approvals._visible_document(user, target, organization, int(object_id))
        if document is None:
            return api_response(data={'applies': False})
        flow = approvals._flow_for(doc_type, document)
        latest = (ApprovalRequest.objects.filter(organization=organization, doc_type=doc_type, object_id=document.pk)
                  .select_related('requested_by').prefetch_related('steps').first())
        open_request = latest is not None and latest.status in (ApprovalRequest.PENDING, ApprovalRequest.APPROVED)
        # A document already past the stage the workflow guards (approved, received, paid) has nothing left to approve.
        applies = flow is not None and (latest is not None or document.status in target.statuses)
        return api_response(data={
            'applies': applies, 'flow': flow.name if flow else None,
            'request': _approval_row(latest, user) if latest else None,
            'can_submit': bool(flow and not open_request and document.status in target.statuses and has_permission(user, target.manage_permission)),
        })

    @action(detail=False, methods=['post'])
    @handle_exceptions
    def submit(self, request):
        denied = authorize(request)
        if denied:
            return denied
        approval = approvals.submit(require_organization(request.user), request.user, request.data.get('doc_type'),
                                    request.data.get('object_id'), request.data.get('note', ''))
        return api_response(data=_approval_row(approval, request.user), status_code=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'])
    @handle_exceptions
    def decide(self, request, pk):
        denied = authorize(request)
        if denied:
            return denied
        approval = self._find(request, pk)
        if approval is None:
            return api_error('Approval request not found.', status.HTTP_404_NOT_FOUND)
        approval = approvals.decide(approval, request.user, bool(request.data.get('approve')), request.data.get('comment', ''))
        return api_response(data=_approval_row(self._find(request, approval.pk), request.user))

    @action(detail=True, methods=['post'])
    @handle_exceptions
    def cancel(self, request, pk):
        denied = authorize(request)
        if denied:
            return denied
        approval = self._find(request, pk)
        if approval is None:
            return api_error('Approval request not found.', status.HTTP_404_NOT_FOUND)
        approvals.cancel(approval, request.user)
        return api_response(data=_approval_row(self._find(request, pk), request.user))


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------
def _file_row(stored, versions=False):
    latest = stored.versions.first()
    row = {
        'id': stored.pk, 'title': stored.title, 'description': stored.description, 'category': stored.category,
        'link_type': stored.link_type, 'link_id': stored.link_id, 'link_label': stored.link_label, 'link_url': stored.link_url,
        'version': stored.current_version, 'original_name': latest.original_name if latest else '', 'size': latest.size if latest else 0,
        'uploaded_by': stored.uploaded_by_id, 'uploaded_by_name': stored.uploaded_by.get_full_name() or stored.uploaded_by.email,
        'created_at': _when(stored.created_at), 'updated_at': _when(stored.updated_at),
        'download_url': reverse('core-files-api-download', args=[stored.pk]),
    }
    if versions:
        row['versions'] = [{'number': v.number, 'original_name': v.original_name, 'size': v.size, 'note': v.note,
                            'uploaded_by_name': v.uploaded_by.get_full_name() or v.uploaded_by.email, 'created_at': _when(v.created_at),
                            'download_url': reverse('core-files-api-download', args=[stored.pk]) + f'?version={v.number}'} for v in stored.versions.select_related('uploaded_by')]
    return row


class FileViewSet(viewsets.ViewSet):
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def _gate(self, request, stored=None, link_type=None, upload=False):
        """The permission check for a file. Being on a task is enough to use that task's files; everything else needs the document permissions."""
        link = stored.link_type if stored is not None else link_type
        if link == files.TASK_LINK:
            return authorize(request, 'core.task.view')
        return authorize(request, 'core.document.upload' if upload else 'core.document.view')

    def _load(self, request, pk, upload=False):
        """(stored, error response). The file is loaded first so its kind decides which permission applies."""
        denied = authorize(request)
        if denied:
            return None, denied
        stored = self._stored(request, pk)
        if stored is None:
            return None, api_error('Document not found.', status.HTTP_404_NOT_FOUND)
        return stored, self._gate(request, stored, upload=upload)

    def _stored(self, request, pk):
        """A file the user may see, or None."""
        organization = require_organization(request.user)
        stored = StoredFile.objects.filter(organization=organization, pk=pk).select_related('uploaded_by').first()
        if stored is None:
            return None
        if stored.link_type:
            try:
                files.linked_record(request.user, organization, stored.link_type, stored.link_id)
            except Exception:
                return None
        return stored

    @handle_exceptions
    def list(self, request):
        denied = self._gate(request, link_type=request.query_params.get('link_type'))
        if denied:
            return denied
        organization, params = require_organization(request.user), request.query_params
        if params.get('link_type'):
            queryset = files.files_for_record(request.user, organization, params['link_type'], int(params.get('link_id') or 0))
        else:
            queryset = files.visible_files(request.user, organization)
            if params.get('kind') == 'library':
                queryset = queryset.filter(link_type='')
            elif params.get('kind') == 'attached':
                queryset = queryset.exclude(link_type='')
        if params.get('category'):
            queryset = queryset.filter(category=params['category'])
        search = (params.get('search') or '').strip()
        if search:
            queryset = queryset.filter(Q(title__icontains=search) | Q(description__icontains=search) | Q(link_label__icontains=search)
                                       | Q(versions__original_name__icontains=search)).distinct()
        queryset = queryset.select_related('uploaded_by').order_by('-id')
        return api_response(data=paginate(request, queryset, lambda rows: [_file_row(r) for r in rows]))

    @action(detail=False, methods=['get'])
    @handle_exceptions
    def categories(self, request):
        denied = authorize(request, 'core.document.view')
        if denied:
            return denied
        rows = files.visible_files(request.user, require_organization(request.user)).exclude(category='').values_list('category', flat=True).distinct()
        return api_response(data=sorted(rows))

    @handle_exceptions
    def retrieve(self, request, pk):
        stored, denied = self._load(request, pk)
        if denied:
            return denied
        return api_response(data=_file_row(stored, versions=True))

    @handle_exceptions
    def create(self, request):
        denied = self._gate(request, link_type=request.data.get('link_type'), upload=True)
        if denied:
            return denied
        stored = files.upload_file(require_organization(request.user), request.user, request.data, request.FILES.get('file'))
        return api_response(data=_file_row(stored, versions=True), status_code=status.HTTP_201_CREATED)

    @handle_exceptions
    def update(self, request, pk):
        stored, denied = self._load(request, pk)
        if denied:
            return denied
        return api_response(data=_file_row(files.update_file(stored, request.user, request.data), versions=True))

    @handle_exceptions
    def destroy(self, request, pk):
        stored, denied = self._load(request, pk)
        if denied:
            return denied
        files.delete_file(stored, request.user)
        return api_response(data={'id': int(pk), 'deleted': True})

    @action(detail=True, methods=['post'])
    @handle_exceptions
    def versions(self, request, pk):
        stored, denied = self._load(request, pk, upload=True)
        if denied:
            return denied
        stored = files.upload_version(stored, request.user, request.FILES.get('file'), request.data.get('note', ''))
        return api_response(data=_file_row(stored, versions=True), status_code=status.HTTP_201_CREATED)

    @action(detail=True, methods=['get'])
    @handle_exceptions
    def download(self, request, pk):
        stored, denied = self._load(request, pk)
        if denied:
            return denied
        number = request.query_params.get('version')
        version = stored.versions.filter(number=number).first() if number and number.isdigit() else stored.versions.first()
        if version is None or not version.file:
            return api_error('That file is not available.', status.HTTP_404_NOT_FOUND)
        response = FileResponse(version.file.open('rb'), as_attachment=True, filename=version.original_name)
        response['X-Content-Type-Options'] = 'nosniff'
        response['Cache-Control'] = 'private, no-store'
        return response


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------
class ReportViewSet(viewsets.ViewSet):
    @action(detail=False, methods=['get'])
    @handle_exceptions
    def summary(self, request):
        denied = authorize(request, 'core.report.view')
        if denied:
            return denied
        today = timezone.localdate()
        start = parse_date(request.query_params.get('date_from') or '') or date(today.year, today.month, 1)
        end = parse_date(request.query_params.get('date_to') or '') or today
        if end < start:
            return api_error('The end date is before the start date.')
        return api_response(data=reports.management_summary(require_organization(request.user), request.user, start, end))
