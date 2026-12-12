from django.db.models import Q
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action

from AccessControl.services import require_organization
from utils.crud import TenantCrudViewSet
from utils.decorators import authorize, check_authentication, handle_exceptions
from utils.doc_views import DocumentViewSet, first_error
from utils.responses import api_error, api_response

from . import services
from .models import BillOfMaterials, WorkOrder
from .serializers import (
    BomInput, BomSerializer, IssueInput, OutputInput, WorkOrderInput, WorkOrderListSerializer, WorkOrderSerializer,
)


class BomViewSet(TenantCrudViewSet):
    model = BillOfMaterials
    serializer_class = BomSerializer
    view_permission = 'production.bom.view'
    manage_permission = 'production.bom.manage'
    search_fields = ('code', 'name', 'item__name', 'item__sku')
    ordering_fields = ('name', 'code')
    filter_fields = {'item': 'item_id'}
    select_related = ('item',)
    not_found_message = 'Bill of materials not found.'

    def get_queryset(self, request, organization):
        return super().get_queryset(request, organization).prefetch_related('lines__item')

    @handle_exceptions
    def create(self, request):
        denied = authorize(request, self.manage_permission)
        if denied:
            return denied
        organization = require_organization(request.user)
        serializer = BomInput(data=request.data)
        if not serializer.is_valid():
            return api_error(first_error(serializer))
        bom = services.create_bom(organization, request.user, dict(serializer.validated_data))
        return api_response(data=BomSerializer(bom).data, status_code=status.HTTP_201_CREATED)

    @handle_exceptions
    def update(self, request, pk):
        denied = authorize(request, self.manage_permission)
        if denied:
            return denied
        bom, _ = self._find(request, pk)
        if bom is None:
            return api_error(self.not_found_message, status.HTTP_404_NOT_FOUND)
        serializer = BomInput(data=request.data, partial=True)
        if not serializer.is_valid():
            return api_error(first_error(serializer))
        data = dict(serializer.validated_data)
        active = data.pop('active', None)
        bom = services.update_bom(bom, request.user, data)
        if active is not None and active != bom.active:
            bom.active = active
            bom.save(update_fields=['active', 'updated_at'])
        return api_response(data=BomSerializer(bom).data)


class WorkOrderViewSet(DocumentViewSet):
    model = WorkOrder
    list_serializer = WorkOrderListSerializer
    detail_serializer = WorkOrderSerializer
    input_serializer = WorkOrderInput
    permission = 'production.workorder'
    date_field = 'planned_start'
    filter_fields = {'status': 'status', 'item': 'item_id', 'bom': 'bom_id'}
    search_fields = ('number', 'reference', 'item__name', 'item__sku')
    select_related = ('item', 'bom', 'source_warehouse', 'target_warehouse')
    create_service = staticmethod(services.create_work_order)
    update_service = staticmethod(services.update_work_order)
    not_found_message = 'Work order not found.'

    def extra_filters(self, queryset, params):
        if params.get('late') == 'true':
            queryset = queryset.filter(status__in=WorkOrder.OPEN, due_date__lt=timezone.localdate())
        return queryset

    @action(detail=True, methods=['post'], url_path='release')
    @handle_exceptions
    def release(self, request, pk):
        return self._transition(request, pk, 'production.workorder.release', services.release_work_order)

    @action(detail=True, methods=['post'], url_path='cancel')
    @handle_exceptions
    def cancel(self, request, pk):
        return self._transition(request, pk, 'production.workorder.release', services.cancel_work_order)

    @action(detail=True, methods=['post'], url_path='issue')
    @handle_exceptions
    def issue(self, request, pk):
        serializer = IssueInput(data=request.data)
        if not serializer.is_valid():
            return api_error(first_error(serializer))
        return self._transition(request, pk, 'production.workorder.issue', services.issue_materials, dict(serializer.validated_data))

    @action(detail=True, methods=['post'], url_path='output')
    @handle_exceptions
    def output(self, request, pk):
        serializer = OutputInput(data=request.data)
        if not serializer.is_valid():
            return api_error(first_error(serializer))
        return self._transition(request, pk, 'production.workorder.output', services.record_output, dict(serializer.validated_data))

    @action(detail=True, methods=['post'], url_path='complete')
    @handle_exceptions
    def complete(self, request, pk):
        return self._transition(request, pk, 'production.workorder.output', services.complete_work_order)


class MaterialRequirementsViewSet(viewsets.ViewSet):
    @handle_exceptions
    @check_authentication('production.report.view')
    def list(self, request):
        organization = require_organization(request.user)
        rows = services.material_requirements(organization)
        search = (request.query_params.get('search') or '').strip().lower()
        if search:
            rows = [r for r in rows if search in r['name'].lower() or search in r['sku'].lower()]
        if request.query_params.get('short') == 'true':
            rows = [r for r in rows if r['short'] > 0]
        return api_response(data={'results': rows})
