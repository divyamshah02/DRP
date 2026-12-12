from decimal import Decimal

from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum, Value
from django.db.models.functions import Coalesce
from rest_framework import status, viewsets
from rest_framework.decorators import action

from AccessControl.services import apply_scope, require_organization
from utils.crud import TenantCrudViewSet
from utils.decorators import check_authentication, handle_exceptions
from utils.pagination import paginate
from utils.permissions import user_has_permission
from utils.responses import api_error, api_response

from .models import BatchBalance, Category, Item, StockEntry, StockMovement, Warehouse
from .serializers import (
    BatchBalanceSerializer, CategorySerializer, ItemSerializer, StockEntryInputSerializer,
    StockEntryListSerializer, StockEntrySerializer, StockMovementSerializer, WarehouseSerializer,
)
from .services import cancel_entry, create_entry, post_entry, update_entry


# ---------------------------------------------------------------------------
# Masters
# ---------------------------------------------------------------------------
class CategoryViewSet(TenantCrudViewSet):
    model = Category
    serializer_class = CategorySerializer
    view_permission = 'inventory.category.view'
    manage_permission = 'inventory.category.manage'
    not_found_message = 'Category not found.'


class ItemViewSet(TenantCrudViewSet):
    model = Item
    serializer_class = ItemSerializer
    view_permission = 'inventory.item.view'
    manage_permission = 'inventory.item.manage'
    search_fields = ('sku', 'name')
    ordering_fields = ('sku', 'name')
    default_ordering = 'sku'
    filter_fields = {'category': 'category_id'}
    select_related = ('category',)
    not_found_message = 'Item not found.'


class WarehouseViewSet(TenantCrudViewSet):
    model = Warehouse
    serializer_class = WarehouseSerializer
    view_permission = 'inventory.warehouse.view'
    manage_permission = 'inventory.warehouse.manage'
    search_fields = ('name', 'code')
    ordering_fields = ('name', 'code')
    filter_fields = {'branch': 'branch_id'}
    select_related = ('branch',)
    not_found_message = 'Warehouse not found.'

    def get_queryset(self, request, organization):
        queryset = super().get_queryset(request, organization)
        # A user limited to some branches only works with those branches' warehouses.
        return apply_scope(request.user, queryset, self.view_permission,
                           owner_field=None, branch_field='branch', department_field=None)


# ---------------------------------------------------------------------------
# Stock entries
# ---------------------------------------------------------------------------
def _scoped_warehouses(user, organization, code):
    return apply_scope(user, Warehouse.objects.for_organization(organization), code,
                       owner_field=None, branch_field='branch', department_field=None)


def _first_error(serializer):
    errors = serializer.errors
    value = next(iter(errors.values()))
    while isinstance(value, (list, dict)):
        value = value[0] if isinstance(value, list) else next(iter(value.values()))
    return str(value)


class StockEntryViewSet(viewsets.ViewSet):
    """Stock inward, outward, transfer and adjustment documents.
    draft -> post (stock changes) -> cancel (stock changes are reversed)."""

    def _entries(self, request, code):
        organization = require_organization(request.user)
        queryset = (
            StockEntry.objects.for_organization(organization)
            .select_related('from_warehouse', 'to_warehouse', 'created_by', 'posted_by')
            .annotate(line_count=Count('lines'))
        )
        return apply_scope(request.user, queryset, code, owner_field='created_by',
                           branch_field=('from_warehouse__branch', 'to_warehouse__branch'), department_field=None)

    @handle_exceptions
    @check_authentication('inventory.entry.view')
    def list(self, request):
        queryset = self._entries(request, 'inventory.entry.view')
        params = request.query_params
        if params.get('entry_type'):
            queryset = queryset.filter(entry_type=params['entry_type'])
        if params.get('status'):
            queryset = queryset.filter(status=params['status'])
        if params.get('warehouse'):
            queryset = queryset.filter(Q(from_warehouse_id=params['warehouse']) | Q(to_warehouse_id=params['warehouse']))
        if params.get('date_from'):
            queryset = queryset.filter(entry_date__gte=params['date_from'])
        if params.get('date_to'):
            queryset = queryset.filter(entry_date__lte=params['date_to'])
        search = (params.get('search') or '').strip()
        if search:
            queryset = queryset.filter(Q(number__icontains=search) | Q(reference__icontains=search))

        ordering = {'date': 'entry_date', 'number': 'number'}.get((params.get('ordering') or '').lstrip('-'))
        if ordering:
            queryset = queryset.order_by(('-' if params['ordering'].startswith('-') else '') + ordering, '-id')

        data = paginate(request, queryset, lambda rows: StockEntryListSerializer(rows, many=True).data)
        return api_response(data=data)

    @handle_exceptions
    @check_authentication('inventory.entry.view')
    def retrieve(self, request, pk):
        entry = self._entries(request, 'inventory.entry.view').prefetch_related('lines__item').filter(pk=pk).first()
        if entry is None:
            return api_error('Stock entry not found.', status.HTTP_404_NOT_FOUND)
        return api_response(data=StockEntrySerializer(entry).data)

    @handle_exceptions
    @check_authentication('inventory.entry.manage')
    def create(self, request):
        organization = require_organization(request.user)
        serializer = StockEntryInputSerializer(data=request.data)
        if not serializer.is_valid():
            return api_error(_first_error(serializer))
        entry = create_entry(organization, request.user, dict(serializer.validated_data))
        return api_response(data=StockEntrySerializer(entry).data, status_code=status.HTTP_201_CREATED)

    @handle_exceptions
    @check_authentication('inventory.entry.manage')
    def update(self, request, pk):
        entry = self._entries(request, 'inventory.entry.manage').filter(pk=pk).first()
        if entry is None:
            return api_error('Stock entry not found.', status.HTTP_404_NOT_FOUND)
        serializer = StockEntryInputSerializer(data=request.data, partial=True)
        if not serializer.is_valid():
            return api_error(_first_error(serializer))
        entry = update_entry(entry, request.user, dict(serializer.validated_data))
        return api_response(data=StockEntrySerializer(entry).data)

    @action(detail=True, methods=['post'], url_path='post')
    @handle_exceptions
    @check_authentication('inventory.entry.post')
    def post_entry_action(self, request, pk):
        entry = self._entries(request, 'inventory.entry.post').filter(pk=pk).first()
        if entry is None:
            return api_error('Stock entry not found.', status.HTTP_404_NOT_FOUND)
        entry = post_entry(entry, request.user)
        return api_response(data=StockEntrySerializer(entry).data)

    @action(detail=True, methods=['post'], url_path='cancel')
    @handle_exceptions
    @check_authentication('inventory.entry.cancel')
    def cancel_entry_action(self, request, pk):
        entry = self._entries(request, 'inventory.entry.cancel').filter(pk=pk).first()
        if entry is None:
            return api_error('Stock entry not found.', status.HTTP_404_NOT_FOUND)
        entry = cancel_entry(entry, request.user)
        return api_response(data=StockEntrySerializer(entry).data)


# ---------------------------------------------------------------------------
# Stock and reports
# ---------------------------------------------------------------------------
MONEY = DecimalField(max_digits=24, decimal_places=4)
ZERO = Value(Decimal('0'), output_field=MONEY)


class StockViewSet(viewsets.ViewSet):
    """Stock summary: quantity and value per item across the warehouses the user may see."""

    @handle_exceptions
    @check_authentication('inventory.stock.view')
    def list(self, request):
        organization = require_organization(request.user)
        params = request.query_params

        warehouses = _scoped_warehouses(request.user, organization, 'inventory.stock.view')
        if params.get('warehouse'):
            warehouses = warehouses.filter(pk=params['warehouse'])
        in_scope = Q(balances__warehouse_id__in=list(warehouses.values_list('pk', flat=True)))

        items = (
            Item.objects.for_organization(organization).filter(active=True).select_related('category')
            .annotate(
                quantity=Coalesce(Sum('balances__quantity', filter=in_scope), ZERO, output_field=MONEY),
                value=Coalesce(
                    Sum(ExpressionWrapper(F('balances__quantity') * F('balances__avg_cost'), output_field=MONEY),
                        filter=in_scope), ZERO, output_field=MONEY),
            )
        )
        if params.get('category'):
            items = items.filter(category_id=params['category'])
        search = (params.get('search') or '').strip()
        if search:
            items = items.filter(Q(sku__icontains=search) | Q(name__icontains=search))
        if params.get('below_reorder') == 'true':
            items = items.filter(reorder_level__gt=0, quantity__lte=F('reorder_level'))

        ordering = (params.get('ordering') or 'sku')
        field = {'sku': 'sku', 'name': 'name', 'quantity': 'quantity', 'value': 'value'}.get(ordering.lstrip('-'), 'sku')
        items = items.order_by(('-' if ordering.startswith('-') else '') + field, 'pk')

        def serialize(rows):
            return [{
                'item': row.pk, 'sku': row.sku, 'name': row.name, 'unit': row.unit,
                'category_name': row.category.name if row.category_id else None,
                'reorder_level': row.reorder_level, 'quantity': row.quantity, 'value': row.value,
                'low_stock': row.reorder_level > 0 and row.quantity <= row.reorder_level,
            } for row in rows]

        return api_response(data=paginate(request, items, serialize))


class StockLedgerViewSet(viewsets.ViewSet):
    """Every stock movement, newest first. Read only."""

    @handle_exceptions
    @check_authentication('inventory.stock.view')
    def list(self, request):
        organization = require_organization(request.user)
        params = request.query_params
        queryset = (
            StockMovement.objects.for_organization(organization)
            .select_related('entry', 'item', 'warehouse', 'batch')
        )
        queryset = apply_scope(request.user, queryset, 'inventory.stock.view', owner_field=None,
                               branch_field='warehouse__branch', department_field=None)

        if params.get('item'):
            queryset = queryset.filter(item_id=params['item'])
        if params.get('warehouse'):
            queryset = queryset.filter(warehouse_id=params['warehouse'])
        if params.get('movement_type'):
            queryset = queryset.filter(movement_type=params['movement_type'])
        if params.get('date_from'):
            queryset = queryset.filter(movement_date__gte=params['date_from'])
        if params.get('date_to'):
            queryset = queryset.filter(movement_date__lte=params['date_to'])
        search = (params.get('search') or '').strip()
        if search:
            queryset = queryset.filter(Q(entry__number__icontains=search) | Q(item__sku__icontains=search)
                                       | Q(item__name__icontains=search))

        return api_response(data=paginate(request, queryset, lambda rows: StockMovementSerializer(rows, many=True).data))


class BatchViewSet(viewsets.ViewSet):
    """Batches with stock on hand, for choosing a batch on outward entries and transfers."""

    @handle_exceptions
    @check_authentication(['inventory.stock.view', 'inventory.entry.manage'])
    def list(self, request):
        organization = require_organization(request.user)
        params = request.query_params
        queryset = (
            BatchBalance.objects.for_organization(organization).filter(quantity__gt=0)
            .select_related('batch', 'warehouse')
        )
        code = 'inventory.stock.view' if user_has_permission(request.user, 'inventory.stock.view') else 'inventory.entry.manage'
        queryset = apply_scope(request.user, queryset, code, owner_field=None,
                               branch_field='warehouse__branch', department_field=None)
        if params.get('item'):
            queryset = queryset.filter(item_id=params['item'])
        if params.get('warehouse'):
            queryset = queryset.filter(warehouse_id=params['warehouse'])
        search = (params.get('search') or '').strip()
        if search:
            queryset = queryset.filter(batch__batch_number__icontains=search)
        queryset = queryset.order_by('batch__expiry_date', 'batch__batch_number', 'pk')
        return api_response(data=paginate(request, queryset, lambda rows: BatchBalanceSerializer(rows, many=True).data))
