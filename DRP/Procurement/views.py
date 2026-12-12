from django.db.models import Count, F, Q, Sum
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action

from AccessControl.services import apply_scope, require_organization
from utils.crud import TenantCrudViewSet
from utils.decorators import authorize, check_authentication, handle_exceptions
from utils.pagination import paginate
from utils.responses import api_error, api_response

from utils.doc_views import DocumentViewSet, first_error, raise_not_found  # noqa: F401

from . import services
from .models import (
    GoodsReceipt, PurchaseOrder, PurchaseOrderLine, PurchaseRequest, PurchaseReturn, Vendor, VendorContact,
    VendorQuotation,
)
from .serializers import (
    OrderInput, OrderListSerializer, OrderSerializer, QuotationInput, QuotationListSerializer, QuotationSerializer,
    ReceiptInput, ReceiptListSerializer, ReceiptSerializer, RequestInput, RequestListSerializer, RequestSerializer,
    ReturnInput, ReturnListSerializer, ReturnSerializer, VendorContactSerializer, VendorSerializer,
)


# ---------------------------------------------------------------------------
# Vendors
# ---------------------------------------------------------------------------
class VendorViewSet(TenantCrudViewSet):
    model = Vendor
    serializer_class = VendorSerializer
    view_permission = 'procurement.vendor.view'
    manage_permission = 'procurement.vendor.manage'
    search_fields = ('code', 'name', 'email', 'phone')
    ordering_fields = ('name', 'code')
    not_found_message = 'Vendor not found.'

    def get_queryset(self, request, organization):
        return super().get_queryset(request, organization).prefetch_related('contacts')

    @handle_exceptions
    def retrieve(self, request, pk):
        denied = authorize(request, self.view_permission)
        if denied:
            return denied
        vendor, _ = self._find(request, pk)
        if vendor is None:
            return api_error(self.not_found_message, status.HTTP_404_NOT_FOUND)
        data = VendorSerializer(vendor).data
        data['contacts'] = VendorContactSerializer(vendor.contacts.all(), many=True).data
        return api_response(data=data)

    @action(detail=True, methods=['get', 'post'], url_path='contacts')
    @handle_exceptions
    def contacts(self, request, pk):
        denied = authorize(request, self.view_permission if request.method == 'GET' else self.manage_permission)
        if denied:
            return denied
        vendor, _ = self._find(request, pk)
        if vendor is None:
            return api_error(self.not_found_message, status.HTTP_404_NOT_FOUND)
        if request.method == 'GET':
            return api_response(data=VendorContactSerializer(vendor.contacts.all(), many=True).data)
        serializer = VendorContactSerializer(data=request.data)
        if not serializer.is_valid():
            return api_error(first_error(serializer))
        contact = services.save_contact(vendor, serializer.validated_data)
        return api_response(data=VendorContactSerializer(contact).data, status_code=status.HTTP_201_CREATED)

    @action(detail=True, methods=['put', 'delete'], url_path=r'contacts/(?P<contact_id>\d+)')
    @handle_exceptions
    def contact(self, request, pk, contact_id):
        denied = authorize(request, self.manage_permission)
        if denied:
            return denied
        vendor, _ = self._find(request, pk)
        contact = VendorContact.objects.filter(vendor=vendor, pk=contact_id).first() if vendor else None
        if contact is None:
            return api_error('Contact not found.', status.HTTP_404_NOT_FOUND)
        if request.method == 'DELETE':
            contact.delete()
            return api_response(data={'id': int(contact_id), 'deleted': True})
        serializer = VendorContactSerializer(contact, data=request.data, partial=True)
        if not serializer.is_valid():
            return api_error(first_error(serializer))
        contact = services.save_contact(vendor, serializer.validated_data, contact)
        return api_response(data=VendorContactSerializer(contact).data)


class PurchaseRequestViewSet(DocumentViewSet):
    model = PurchaseRequest
    list_serializer = RequestListSerializer
    detail_serializer = RequestSerializer
    input_serializer = RequestInput
    permission = 'procurement.request'
    date_field = 'request_date'
    search_fields = ('number', 'purpose')
    select_related = ('department',)
    department_field = 'department'
    create_service = staticmethod(services.create_request)
    update_service = staticmethod(services.update_request)
    not_found_message = 'Purchase request not found.'

    def annotate(self, queryset):
        return queryset.annotate(line_count=Count('lines'))

    @action(detail=True, methods=['post'], url_path='submit')
    @handle_exceptions
    def submit(self, request, pk):
        return self._transition(request, pk, 'procurement.request.manage', services.submit_request)

    @action(detail=True, methods=['post'], url_path='approve')
    @handle_exceptions
    def approve(self, request, pk):
        return self._transition(request, pk, 'procurement.request.approve', services.decide_request, True,
                                request.data.get('note', ''))

    @action(detail=True, methods=['post'], url_path='reject')
    @handle_exceptions
    def reject(self, request, pk):
        return self._transition(request, pk, 'procurement.request.approve', services.decide_request, False,
                                request.data.get('note', ''))

    @action(detail=True, methods=['post'], url_path='cancel')
    @handle_exceptions
    def cancel(self, request, pk):
        return self._transition(request, pk, 'procurement.request.manage', services.cancel_request)

    @action(detail=True, methods=['post'], url_path='create-order')
    @handle_exceptions
    def create_order(self, request, pk):
        denied = authorize(request, 'procurement.order.manage')
        if denied:
            return denied
        purchase_request = self._document(request, pk, 'procurement.request.view')
        order = services.order_from_request(purchase_request, request.user, request.data.get('vendor_id'))
        return api_response(data=OrderSerializer(order).data, status_code=status.HTTP_201_CREATED)


class VendorQuotationViewSet(DocumentViewSet):
    model = VendorQuotation
    list_serializer = QuotationListSerializer
    detail_serializer = QuotationSerializer
    input_serializer = QuotationInput
    permission = 'procurement.quotation'
    date_field = 'quotation_date'
    filter_fields = {'status': 'status', 'vendor': 'vendor_id'}
    search_fields = ('number', 'reference', 'vendor__name')
    select_related = ('vendor',)
    create_service = staticmethod(services.create_quotation)
    update_service = staticmethod(services.update_quotation)
    not_found_message = 'Quotation not found.'

    @action(detail=True, methods=['post'], url_path='accept')
    @handle_exceptions
    def accept(self, request, pk):
        return self._transition(request, pk, 'procurement.quotation.manage', services.decide_quotation, True)

    @action(detail=True, methods=['post'], url_path='reject')
    @handle_exceptions
    def reject(self, request, pk):
        return self._transition(request, pk, 'procurement.quotation.manage', services.decide_quotation, False)

    @action(detail=True, methods=['post'], url_path='create-order')
    @handle_exceptions
    def create_order(self, request, pk):
        denied = authorize(request, 'procurement.order.manage')
        if denied:
            return denied
        quotation = self._document(request, pk, 'procurement.quotation.view')
        order = services.order_from_quotation(quotation, request.user)
        return api_response(data=OrderSerializer(order).data, status_code=status.HTTP_201_CREATED)


class PurchaseOrderViewSet(DocumentViewSet):
    model = PurchaseOrder
    list_serializer = OrderListSerializer
    detail_serializer = OrderSerializer
    input_serializer = OrderInput
    permission = 'procurement.order'
    date_field = 'order_date'
    filter_fields = {'status': 'status', 'vendor': 'vendor_id', 'request': 'request_id', 'quotation': 'quotation_id'}
    search_fields = ('number', 'reference', 'vendor__name')
    select_related = ('vendor', 'delivery_warehouse', 'request', 'quotation', 'approved_by')
    create_service = staticmethod(services.create_order)
    update_service = staticmethod(services.update_order)
    not_found_message = 'Purchase order not found.'

    @action(detail=True, methods=['post'], url_path='approve')
    @handle_exceptions
    def approve(self, request, pk):
        return self._transition(request, pk, 'procurement.order.approve', services.approve_order)

    @action(detail=True, methods=['post'], url_path='cancel')
    @handle_exceptions
    def cancel(self, request, pk):
        return self._transition(request, pk, 'procurement.order.close', services.cancel_order)

    @action(detail=True, methods=['post'], url_path='close')
    @handle_exceptions
    def close(self, request, pk):
        return self._transition(request, pk, 'procurement.order.close', services.close_order)


class GoodsReceiptViewSet(DocumentViewSet):
    model = GoodsReceipt
    list_serializer = ReceiptListSerializer
    detail_serializer = ReceiptSerializer
    input_serializer = ReceiptInput
    permission = 'procurement.receipt'
    date_field = 'receipt_date'
    filter_fields = {'status': 'status', 'vendor': 'vendor_id', 'purchase_order': 'purchase_order_id'}
    search_fields = ('number', 'delivery_note', 'purchase_order__number', 'vendor__name')
    select_related = ('vendor', 'purchase_order', 'warehouse', 'stock_entry', 'posted_by')
    create_service = staticmethod(services.create_receipt)
    update_service = staticmethod(services.update_receipt)
    not_found_message = 'Goods receipt not found.'

    @action(detail=True, methods=['post'], url_path='post')
    @handle_exceptions
    def post_receipt(self, request, pk):
        return self._transition(request, pk, 'procurement.receipt.post', services.post_receipt)

    @action(detail=True, methods=['post'], url_path='cancel')
    @handle_exceptions
    def cancel(self, request, pk):
        return self._transition(request, pk, 'procurement.receipt.post', services.cancel_receipt)


class PurchaseReturnViewSet(DocumentViewSet):
    model = PurchaseReturn
    list_serializer = ReturnListSerializer
    detail_serializer = ReturnSerializer
    input_serializer = ReturnInput
    permission = 'procurement.return'
    date_field = 'return_date'
    filter_fields = {'status': 'status', 'vendor': 'vendor_id', 'receipt': 'receipt_id'}
    search_fields = ('number', 'receipt__number', 'vendor__name')
    select_related = ('vendor', 'receipt', 'stock_entry', 'posted_by')
    create_service = staticmethod(services.create_return)
    update_service = staticmethod(services.update_return)
    not_found_message = 'Purchase return not found.'

    @action(detail=True, methods=['post'], url_path='post')
    @handle_exceptions
    def post_return(self, request, pk):
        return self._transition(request, pk, 'procurement.return.post', services.post_return)

    @action(detail=True, methods=['post'], url_path='cancel')
    @handle_exceptions
    def cancel(self, request, pk):
        return self._transition(request, pk, 'procurement.return.post', services.cancel_return)


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------
class PurchaseByVendorViewSet(viewsets.ViewSet):
    """Value of approved purchase orders per vendor for a period."""

    @handle_exceptions
    @check_authentication('procurement.report.view')
    def list(self, request):
        organization = require_organization(request.user)
        params = request.query_params
        orders = PurchaseOrder.objects.for_organization(organization).exclude(
            status__in=(PurchaseOrder.DRAFT, PurchaseOrder.CANCELLED))
        if params.get('date_from'):
            orders = orders.filter(order_date__gte=params['date_from'])
        if params.get('date_to'):
            orders = orders.filter(order_date__lte=params['date_to'])
        search = (params.get('search') or '').strip()
        if search:
            orders = orders.filter(Q(vendor__name__icontains=search) | Q(vendor__code__icontains=search))

        rows = (orders.values('vendor_id', 'vendor__code', 'vendor__name')
                .annotate(order_count=Count('id'), subtotal=Sum('subtotal'), tax_total=Sum('tax_total'), total=Sum('total'))
                .order_by('-total', 'vendor__name'))
        return api_response(data=paginate(request, rows, lambda page: [{
            'vendor': r['vendor_id'], 'vendor_code': r['vendor__code'], 'vendor_name': r['vendor__name'],
            'order_count': r['order_count'], 'subtotal': r['subtotal'], 'tax_total': r['tax_total'], 'total': r['total'],
        } for r in page]))


class PendingDeliveriesViewSet(viewsets.ViewSet):
    """Order lines that are approved but not fully received."""

    @handle_exceptions
    @check_authentication('procurement.report.view')
    def list(self, request):
        organization = require_organization(request.user)
        params = request.query_params
        today = timezone.localdate()
        lines = (
            PurchaseOrderLine.objects.filter(order__organization=organization, order__status__in=PurchaseOrder.RECEIVABLE)
            .annotate(pending=F('quantity') - F('received_quantity')).filter(pending__gt=0)
            .select_related('order', 'order__vendor')
        )
        if params.get('vendor'):
            lines = lines.filter(order__vendor_id=params['vendor'])
        if params.get('overdue') == 'true':
            lines = lines.filter(order__expected_date__lt=today)
        search = (params.get('search') or '').strip()
        if search:
            lines = lines.filter(Q(description__icontains=search) | Q(order__number__icontains=search)
                                 | Q(order__vendor__name__icontains=search))
        lines = lines.order_by(F('order__expected_date').asc(nulls_last=True), 'order__number', 'id')

        return api_response(data=paginate(request, lines, lambda page: [{
            'id': l.pk, 'order': l.order_id, 'order_number': l.order.number, 'vendor_name': l.order.vendor.name,
            'expected_date': l.order.expected_date, 'description': l.description, 'unit': l.unit,
            'quantity': l.quantity, 'received_quantity': l.received_quantity, 'pending': l.pending,
            'overdue': bool(l.order.expected_date and l.order.expected_date < today),
        } for l in page]))
