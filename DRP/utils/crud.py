from django.db.models import Q
from rest_framework import status, viewsets

from AccessControl.services import require_organization

from .decorators import authorize, handle_exceptions
from .pagination import paginate
from .responses import api_error, api_response


class TenantCrudViewSet(viewsets.ViewSet):
    """Standard list / retrieve / create / update / deactivate for a master record that
    belongs to one organization (items, warehouses, vendors, customers, tax rates...).

    A subclass only declares what is specific to the record:

        class VendorViewSet(TenantCrudViewSet):
            model = Vendor
            serializer_class = VendorSerializer
            view_permission = 'procurement.vendor.view'
            manage_permission = 'procurement.vendor.manage'
            search_fields = ('name', 'code')
            ordering_fields = ('name', 'code')
            filter_fields = {'category': 'category_id'}     # query parameter -> ORM lookup

    The organization always comes from the signed-in user. Records are deactivated
    (`active=False`), never deleted, so history stays linked to them."""

    model = None
    serializer_class = None
    view_permission = None
    manage_permission = None
    search_fields = ('name',)
    ordering_fields = ('name',)
    default_ordering = 'name'
    filter_fields = {}
    select_related = ()
    not_found_message = 'Record not found.'

    # -- hooks ------------------------------------------------------------
    def get_queryset(self, request, organization):
        queryset = self.model.objects.for_organization(organization)
        return queryset.select_related(*self.select_related) if self.select_related else queryset

    def before_deactivate(self, obj):
        """Raise ServiceError to refuse deactivation."""

    def context_for(self, request, organization=None):
        """Context every serializer of this viewset receives (reads and writes)."""
        context = {'request': request}
        if organization is not None:
            context['organization'] = organization
        return context

    # -- helpers ----------------------------------------------------------
    def _ordering(self, requested):
        requested = requested or self.default_ordering
        field = requested.lstrip('-')
        if field not in self.ordering_fields:
            requested = field = self.default_ordering
        return ('-' if requested.startswith('-') else '') + field

    def _find(self, request, pk):
        organization = require_organization(request.user)
        return self.get_queryset(request, organization).filter(pk=pk).first(), organization

    @staticmethod
    def _first_error(serializer):
        value = next(iter(serializer.errors.values()))
        return str(value[0] if isinstance(value, list) else value)

    # -- actions ----------------------------------------------------------
    @handle_exceptions
    def list(self, request):
        denied = authorize(request, self.view_permission)
        if denied:
            return denied
        organization = require_organization(request.user)
        queryset = self.get_queryset(request, organization)
        params = request.query_params

        if params.get('active') in ('true', 'false'):
            queryset = queryset.filter(active=params['active'] == 'true')
        for param, lookup in self.filter_fields.items():
            if params.get(param):
                queryset = queryset.filter(**{lookup: params[param]})

        search = (params.get('search') or '').strip()
        if search:
            query = Q()
            for field in self.search_fields:
                query |= Q(**{f'{field}__icontains': search})
            queryset = queryset.filter(query)

        queryset = queryset.order_by(self._ordering(params.get('ordering')), 'pk')
        context = self.context_for(request, organization)
        data = paginate(request, queryset, lambda rows: self.serializer_class(rows, many=True, context=context).data)
        return api_response(data=data)

    @handle_exceptions
    def retrieve(self, request, pk):
        denied = authorize(request, self.view_permission)
        if denied:
            return denied
        obj, organization = self._find(request, pk)
        if obj is None:
            return api_error(self.not_found_message, status.HTTP_404_NOT_FOUND)
        return api_response(data=self.serializer_class(obj, context=self.context_for(request, organization)).data)

    @handle_exceptions
    def create(self, request):
        denied = authorize(request, self.manage_permission)
        if denied:
            return denied
        organization = require_organization(request.user)
        context = self.context_for(request, organization)
        serializer = self.serializer_class(data=request.data, context=context)
        if not serializer.is_valid():
            return api_error(self._first_error(serializer))
        obj = serializer.save(organization=organization)
        return api_response(data=self.serializer_class(obj, context=context).data, status_code=status.HTTP_201_CREATED)

    @handle_exceptions
    def update(self, request, pk):
        denied = authorize(request, self.manage_permission)
        if denied:
            return denied
        obj, organization = self._find(request, pk)
        if obj is None:
            return api_error(self.not_found_message, status.HTTP_404_NOT_FOUND)
        context = self.context_for(request, organization)
        serializer = self.serializer_class(obj, data=request.data, partial=True, context=context)
        if not serializer.is_valid():
            return api_error(self._first_error(serializer))
        return api_response(data=self.serializer_class(serializer.save(), context=context).data)

    @handle_exceptions
    def destroy(self, request, pk):
        denied = authorize(request, self.manage_permission)
        if denied:
            return denied
        obj, _ = self._find(request, pk)
        if obj is None:
            return api_error(self.not_found_message, status.HTTP_404_NOT_FOUND)
        self.before_deactivate(obj)
        obj.active = False
        obj.save(update_fields=['active', 'updated_at'])
        return api_response(data={'id': obj.pk, 'deactivated': True})
