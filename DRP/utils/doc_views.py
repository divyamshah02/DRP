"""Shared API plumbing for business documents."""
from django.db.models import Q
from rest_framework import status, viewsets

from AccessControl.services import apply_scope, require_organization
from utils.decorators import authorize, handle_exceptions
from utils.exceptions import ServiceError
from utils.pagination import paginate
from utils.responses import api_error, api_response


def first_error(serializer):
    """The first validation message of a (possibly nested) serializer, as plain text."""
    value = serializer.errors
    while isinstance(value, (list, dict)):
        if not value:
            break
        value = value[0] if isinstance(value, list) else next(iter(value.values()))
    return str(value)


class DocumentViewSet(viewsets.ViewSet):
    """List / retrieve / create / edit for a business document. Subclasses set the
    models, serializers and services; the status changes are explicit actions."""

    model = None
    list_serializer = None
    detail_serializer = None
    input_serializer = None
    permission = ''                 # for example 'procurement.order'
    date_field = ''                 # the field date_from / date_to filter on
    filter_fields = {'status': 'status'}
    search_fields = ('number',)
    select_related = ()
    department_field = None
    create_service = None
    update_service = None
    not_found_message = 'Document not found.'

    # -- helpers ----------------------------------------------------------
    def _queryset(self, request, code):
        organization = require_organization(request.user)
        queryset = self.model.objects.for_organization(organization).select_related('created_by', *self.select_related)
        return apply_scope(request.user, queryset, code, owner_field='created_by', branch_field=None,
                           department_field=self.department_field)

    def _document(self, request, pk, code):
        document = self._queryset(request, code).filter(pk=pk).first()
        if document is None:
            raise_not_found(self.not_found_message)
        return document

    def _transition(self, request, pk, permission, service, *args):
        denied = authorize(request, permission)
        if denied:
            return denied
        document = self._document(request, pk, permission)
        return api_response(data=self.detail_serializer(service(document, request.user, *args)).data)

    # -- standard actions -------------------------------------------------
    @handle_exceptions
    def list(self, request):
        view_code = f'{self.permission}.view'
        denied = authorize(request, view_code)
        if denied:
            return denied
        queryset = self._queryset(request, view_code)
        params = request.query_params

        for param, lookup in self.filter_fields.items():
            value = params.get(param)
            if value:
                queryset = queryset.filter(**{f'{lookup}__in': value.split(',')}) if ',' in value else queryset.filter(**{lookup: value})
        queryset = self.extra_filters(queryset, params)
        if self.date_field and params.get('date_from'):
            queryset = queryset.filter(**{f'{self.date_field}__gte': params['date_from']})
        if self.date_field and params.get('date_to'):
            queryset = queryset.filter(**{f'{self.date_field}__lte': params['date_to']})
        search = (params.get('search') or '').strip()
        if search:
            query = Q()
            for field in self.search_fields:
                query |= Q(**{f'{field}__icontains': search})
            queryset = queryset.filter(query)

        ordering = params.get('ordering') or ''
        if ordering.lstrip('-') in ('number', 'date'):
            field = 'number' if ordering.lstrip('-') == 'number' else self.date_field or 'id'
            queryset = queryset.order_by(('-' if ordering.startswith('-') else '') + field, '-id')
        else:
            queryset = queryset.order_by('-id')

        queryset = self.annotate(queryset)
        return api_response(data=paginate(request, queryset, lambda rows: self.list_serializer(rows, many=True).data))

    def annotate(self, queryset):
        return queryset

    def extra_filters(self, queryset, params):
        """Hook for filters beyond filter_fields and the date range."""
        return queryset

    @handle_exceptions
    def retrieve(self, request, pk):
        denied = authorize(request, f'{self.permission}.view')
        if denied:
            return denied
        queryset = self._queryset(request, f'{self.permission}.view')
        if hasattr(self.model, 'lines'):
            queryset = queryset.prefetch_related('lines')
        document = queryset.filter(pk=pk).first()
        if document is None:
            return api_error(self.not_found_message, status.HTTP_404_NOT_FOUND)
        return api_response(data=self.detail_serializer(document).data)

    @handle_exceptions
    def create(self, request):
        denied = authorize(request, f'{self.permission}.manage')
        if denied:
            return denied
        serializer = self.input_serializer(data=request.data)
        if not serializer.is_valid():
            return api_error(first_error(serializer))
        organization = require_organization(request.user)
        document = self.create_service(organization, request.user, dict(serializer.validated_data))
        return api_response(data=self.detail_serializer(document).data, status_code=status.HTTP_201_CREATED)

    @handle_exceptions
    def update(self, request, pk):
        denied = authorize(request, f'{self.permission}.manage')
        if denied:
            return denied
        document = self._document(request, pk, f'{self.permission}.manage')
        serializer = self.input_serializer(data=request.data, partial=True)
        if not serializer.is_valid():
            return api_error(first_error(serializer))
        document = self.update_service(document, request.user, dict(serializer.validated_data))
        return api_response(data=self.detail_serializer(document).data)


def raise_not_found(message):
    raise ServiceError(message, status.HTTP_404_NOT_FOUND)


