from django.db.models import Case, F, IntegerField, Q, When
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import viewsets
from rest_framework.decorators import action

from AccessControl.services import has_permission, require_organization
from utils.decorators import authorize, handle_exceptions
from utils.pagination import paginate
from utils.responses import api_error, api_response

from . import tasks
from .models import Task

PEOPLE = lambda user: user.get_full_name() or user.email


def _when(value):
    return value.isoformat() if value else None


def _row(task, user):
    today = timezone.localdate()
    assignees = [{'id': a.user_id, 'name': PEOPLE(a.user)} for a in task.assignees.all()]
    return {
        'id': task.pk, 'number': task.number, 'title': task.title, 'priority': task.priority, 'priority_label': task.get_priority_display(),
        'status': task.status, 'status_label': task.get_status_display(), 'due_date': _when(task.due_date),
        'overdue': bool(task.due_date and task.due_date < today and task.status in (Task.OPEN, Task.IN_PROGRESS)),
        'assignees': assignees, 'created_by': task.created_by_id, 'created_by_name': PEOPLE(task.created_by), 'created_at': _when(task.created_at),
        'link_count': task.links.count(), 'mine': any(a['id'] == user.pk for a in assignees),
    }


def _detail(task, user):
    data = _row(task, user)
    data.update({
        'description': task.description, 'completed_at': _when(task.completed_at),
        'completed_by_name': PEOPLE(task.completed_by) if task.completed_by_id else '',
        'links': [{'id': l.pk, 'type': l.link_type, 'kind': l.kind_label, 'label': l.label, 'url': l.url} for l in task.links.all()],
        'comments': [{'id': c.pk, 'user': c.user_id, 'user_name': PEOPLE(c.user), 'body': c.body, 'created_at': _when(c.created_at)}
                     for c in task.comments.select_related('user')],
        'can_edit': tasks.can_edit(user, task), 'can_change_status': tasks.can_change_status(user, task),
        'next_statuses': [{'status': s, 'label': dict(Task.STATUS_CHOICES)[s]} for s in tasks.TRANSITIONS.get(task.status, ())]
        if tasks.can_change_status(user, task) else [],
    })
    return data


class TaskViewSet(viewsets.ViewSet):
    # Read by Core.files so that files can be attached to a task like to any other record.
    model = Task
    view_permission = 'core.task.view'

    def _load(self, request, pk):
        return tasks.get_task(request.user, require_organization(request.user), pk)

    @handle_exceptions
    def list(self, request):
        denied = authorize(request, 'core.task.view')
        if denied:
            return denied
        organization = require_organization(request.user)
        queryset = tasks.visible(request.user, organization).select_related('created_by').prefetch_related('assignees__user', 'links')
        params = request.query_params
        scope = params.get('scope') or 'mine'
        if scope == 'mine':
            queryset = queryset.filter(assignees__user=request.user)
        elif scope == 'created':
            queryset = queryset.filter(created_by=request.user)
        # Finished and cancelled tasks are tucked away unless the person asks for them.
        queryset = queryset.filter(status__in=params['status'].split(',') if params.get('status') else (Task.OPEN, Task.IN_PROGRESS))
        if params.get('priority'):
            queryset = queryset.filter(priority=params['priority'])
        if params.get('person'):
            queryset = queryset.filter(assignees__user_id=params['person'])
        if params.get('overdue') == 'true':
            queryset = queryset.filter(due_date__lt=timezone.localdate(), status__in=(Task.OPEN, Task.IN_PROGRESS))
        search = (params.get('search') or '').strip()
        if search:
            queryset = queryset.filter(Q(title__icontains=search) | Q(number__icontains=search) | Q(links__label__icontains=search)).distinct()
        finished = Case(When(status__in=(Task.DONE, Task.CANCELLED), then=1), default=0, output_field=IntegerField())
        queryset = queryset.order_by(finished, F('due_date').asc(nulls_last=True), '-id')
        return api_response(data=paginate(request, queryset.distinct(), lambda rows: [_row(t, request.user) for t in rows]))

    @handle_exceptions
    def retrieve(self, request, pk):
        denied = authorize(request, 'core.task.view')
        if denied:
            return denied
        return api_response(data=_detail(self._load(request, pk), request.user))

    @handle_exceptions
    def create(self, request):
        denied = authorize(request, 'core.task.create')
        if denied:
            return denied
        task = tasks.create_task(require_organization(request.user), request.user, _body(request))
        return api_response(data=_detail(task, request.user), status_code=201)

    @handle_exceptions
    def update(self, request, pk):
        denied = authorize(request, 'core.task.view')
        if denied:
            return denied
        task = tasks.update_task(self._load(request, pk), request.user, _body(request))
        return api_response(data=_detail(task, request.user))

    @action(detail=True, methods=['post'], url_path='status')
    @handle_exceptions
    def set_status(self, request, pk):
        denied = authorize(request, 'core.task.view')
        if denied:
            return denied
        task = tasks.change_status(self._load(request, pk), request.user, request.data.get('status'))
        return api_response(data=_detail(task, request.user))

    @action(detail=True, methods=['post'], url_path='links')
    @handle_exceptions
    def add_link(self, request, pk):
        denied = authorize(request, 'core.task.view')
        if denied:
            return denied
        task = tasks.add_link(self._load(request, pk), request.user, request.data.get('type'), request.data.get('id'))
        return api_response(data=_detail(task, request.user))

    @action(detail=True, methods=['delete'], url_path=r'links/(?P<link_id>\d+)')
    @handle_exceptions
    def remove_link(self, request, pk, link_id):
        denied = authorize(request, 'core.task.view')
        if denied:
            return denied
        task = tasks.remove_link(self._load(request, pk), request.user, link_id)
        return api_response(data=_detail(task, request.user))

    @action(detail=True, methods=['post'], url_path='comments')
    @handle_exceptions
    def comment(self, request, pk):
        denied = authorize(request, 'core.task.view')
        if denied:
            return denied
        task = self._load(request, pk)
        tasks.add_comment(task, request.user, request.data.get('body'))
        return api_response(data=_detail(task, request.user), status_code=201)

    @action(detail=False, methods=['get'], url_path='meta')
    @handle_exceptions
    def meta(self, request):
        denied = authorize(request, 'core.task.view')
        if denied:
            return denied
        organization = require_organization(request.user)
        return api_response(data={
            'people': tasks.people_choices(organization), 'link_types': tasks.link_types(request.user),
            'priorities': [{'value': v, 'label': l} for v, l in Task.PRIORITY_CHOICES],
            'statuses': [{'value': v, 'label': l} for v, l in Task.STATUS_CHOICES],
            'can_create': has_permission(request.user, 'core.task.create'), 'can_manage': has_permission(request.user, 'core.task.manage'),
        })

    @action(detail=False, methods=['get'], url_path='link-search')
    @handle_exceptions
    def link_search(self, request):
        denied = authorize(request, 'core.task.view')
        if denied:
            return denied
        rows = tasks.search_records(request.user, require_organization(request.user), request.query_params.get('type'), request.query_params.get('q'))
        return api_response(data={'results': rows})


def _body(request):
    data = dict(request.data)
    data = {k: (v[0] if isinstance(v, list) and k not in ('assignee_ids', 'links') else v) for k, v in data.items()}
    if 'due_date' in data:
        data['due_date'] = parse_date(data['due_date']) if data['due_date'] else None
    return data
