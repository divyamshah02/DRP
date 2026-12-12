from django.db.models import Count, F, Q, Sum
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import action
from rest_framework import viewsets

from AccessControl.services import require_organization
from utils.crud import TenantCrudViewSet
from utils.decorators import authorize, check_authentication, handle_exceptions
from utils.doc_views import DocumentViewSet, first_error
from utils.pagination import paginate
from utils.responses import api_error, api_response

from . import services
from .models import (
    CreditNote, Customer, CustomerContact, Delivery, SalesInvoice, SalesOrder, SalesOrderLine, SalesQuotation, SalesReturn,
)
from .serializers import (
    CreditNoteInput, CreditNoteListSerializer, CreditNoteSerializer, CustomerContactSerializer, CustomerSerializer,
    DeliveryInput, DeliveryListSerializer, DeliverySerializer, InvoiceInput, InvoiceListSerializer, InvoiceSerializer,
    OrderInput, OrderListSerializer, OrderSerializer, PaymentInput, PaymentSerializer, QuotationInput,
    QuotationListSerializer, QuotationSerializer, ReturnInput, ReturnListSerializer, ReturnSerializer,
)


# ---------------------------------------------------------------------------
# Customers
# ---------------------------------------------------------------------------
class CustomerViewSet(TenantCrudViewSet):
    model = Customer
    serializer_class = CustomerSerializer
    view_permission = 'sales.customer.view'
    manage_permission = 'sales.customer.manage'
    search_fields = ('code', 'name', 'email', 'phone')
    ordering_fields = ('name', 'code')
    not_found_message = 'Customer not found.'

    def get_queryset(self, request, organization):
        return super().get_queryset(request, organization).prefetch_related('contacts')

    @handle_exceptions
    def retrieve(self, request, pk):
        denied = authorize(request, self.view_permission)
        if denied:
            return denied
        customer, _ = self._find(request, pk)
        if customer is None:
            return api_error(self.not_found_message, status.HTTP_404_NOT_FOUND)
        data = CustomerSerializer(customer).data
        data['contacts'] = CustomerContactSerializer(customer.contacts.all(), many=True).data
        invoices = SalesInvoice.objects.filter(customer=customer, status__in=SalesInvoice.OPEN)
        totals = invoices.aggregate(total=Sum('total'), credited=Sum('credited_amount'), paid=Sum('paid_amount'))
        data['outstanding'] = (totals['total'] or 0) - (totals['credited'] or 0) - (totals['paid'] or 0)
        data['overdue'] = sum((i.balance for i in invoices.filter(due_date__lt=timezone.localdate())), 0)
        return api_response(data=data)

    @action(detail=True, methods=['get', 'post'], url_path='contacts')
    @handle_exceptions
    def contacts(self, request, pk):
        denied = authorize(request, self.view_permission if request.method == 'GET' else self.manage_permission)
        if denied:
            return denied
        customer, _ = self._find(request, pk)
        if customer is None:
            return api_error(self.not_found_message, status.HTTP_404_NOT_FOUND)
        if request.method == 'GET':
            return api_response(data=CustomerContactSerializer(customer.contacts.all(), many=True).data)
        serializer = CustomerContactSerializer(data=request.data)
        if not serializer.is_valid():
            return api_error(first_error(serializer))
        contact = services.save_contact(customer, serializer.validated_data)
        return api_response(data=CustomerContactSerializer(contact).data, status_code=status.HTTP_201_CREATED)

    @action(detail=True, methods=['put', 'delete'], url_path=r'contacts/(?P<contact_id>\d+)')
    @handle_exceptions
    def contact(self, request, pk, contact_id):
        denied = authorize(request, self.manage_permission)
        if denied:
            return denied
        customer, _ = self._find(request, pk)
        contact = CustomerContact.objects.filter(customer=customer, pk=contact_id).first() if customer else None
        if contact is None:
            return api_error('Contact not found.', status.HTTP_404_NOT_FOUND)
        if request.method == 'DELETE':
            contact.delete()
            return api_response(data={'id': int(contact_id), 'deleted': True})
        serializer = CustomerContactSerializer(contact, data=request.data, partial=True)
        if not serializer.is_valid():
            return api_error(first_error(serializer))
        contact = services.save_contact(customer, serializer.validated_data, contact)
        return api_response(data=CustomerContactSerializer(contact).data)


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------
class SalesQuotationViewSet(DocumentViewSet):
    model = SalesQuotation
    list_serializer = QuotationListSerializer
    detail_serializer = QuotationSerializer
    input_serializer = QuotationInput
    permission = 'sales.quotation'
    date_field = 'quotation_date'
    filter_fields = {'status': 'status', 'customer': 'customer_id'}
    search_fields = ('number', 'reference', 'customer__name')
    select_related = ('customer',)
    create_service = staticmethod(services.create_quotation)
    update_service = staticmethod(services.update_quotation)
    not_found_message = 'Quotation not found.'

    @action(detail=True, methods=['post'], url_path='send')
    @handle_exceptions
    def send(self, request, pk):
        return self._transition(request, pk, 'sales.quotation.manage', services.send_quotation)

    @action(detail=True, methods=['post'], url_path='accept')
    @handle_exceptions
    def accept(self, request, pk):
        return self._transition(request, pk, 'sales.quotation.manage', services.decide_quotation, True)

    @action(detail=True, methods=['post'], url_path='reject')
    @handle_exceptions
    def reject(self, request, pk):
        return self._transition(request, pk, 'sales.quotation.manage', services.decide_quotation, False)

    @action(detail=True, methods=['post'], url_path='cancel')
    @handle_exceptions
    def cancel(self, request, pk):
        return self._transition(request, pk, 'sales.quotation.manage', services.cancel_quotation)

    @action(detail=True, methods=['post'], url_path='create-order')
    @handle_exceptions
    def create_order(self, request, pk):
        denied = authorize(request, 'sales.order.manage')
        if denied:
            return denied
        quotation = self._document(request, pk, 'sales.quotation.view')
        order = services.order_from_quotation(quotation, request.user)
        return api_response(data=OrderSerializer(order).data, status_code=status.HTTP_201_CREATED)


class SalesOrderViewSet(DocumentViewSet):
    model = SalesOrder
    list_serializer = OrderListSerializer
    detail_serializer = OrderSerializer
    input_serializer = OrderInput
    permission = 'sales.order'
    date_field = 'order_date'
    filter_fields = {'status': 'status', 'customer': 'customer_id', 'quotation': 'quotation_id'}
    search_fields = ('number', 'reference', 'customer__name')
    select_related = ('customer', 'warehouse', 'quotation', 'confirmed_by')
    create_service = staticmethod(services.create_order)
    update_service = staticmethod(services.update_order)
    not_found_message = 'Sales order not found.'

    @action(detail=True, methods=['post'], url_path='confirm')
    @handle_exceptions
    def confirm(self, request, pk):
        return self._transition(request, pk, 'sales.order.confirm', services.confirm_order)

    @action(detail=True, methods=['post'], url_path='cancel')
    @handle_exceptions
    def cancel(self, request, pk):
        return self._transition(request, pk, 'sales.order.close', services.cancel_order)

    @action(detail=True, methods=['post'], url_path='close')
    @handle_exceptions
    def close(self, request, pk):
        return self._transition(request, pk, 'sales.order.close', services.close_order)


class DeliveryViewSet(DocumentViewSet):
    model = Delivery
    list_serializer = DeliveryListSerializer
    detail_serializer = DeliverySerializer
    input_serializer = DeliveryInput
    permission = 'sales.delivery'
    date_field = 'delivery_date'
    filter_fields = {'status': 'status', 'customer': 'customer_id', 'sales_order': 'sales_order_id'}
    search_fields = ('number', 'transport', 'sales_order__number', 'customer__name')
    select_related = ('customer', 'sales_order', 'warehouse', 'stock_entry', 'posted_by')
    create_service = staticmethod(services.create_delivery)
    update_service = staticmethod(services.update_delivery)
    not_found_message = 'Delivery not found.'

    @action(detail=True, methods=['post'], url_path='post')
    @handle_exceptions
    def post_delivery(self, request, pk):
        return self._transition(request, pk, 'sales.delivery.post', services.post_delivery)

    @action(detail=True, methods=['post'], url_path='cancel')
    @handle_exceptions
    def cancel(self, request, pk):
        return self._transition(request, pk, 'sales.delivery.post', services.cancel_delivery)


class SalesInvoiceViewSet(DocumentViewSet):
    model = SalesInvoice
    list_serializer = InvoiceListSerializer
    detail_serializer = InvoiceSerializer
    input_serializer = InvoiceInput
    permission = 'sales.invoice'
    date_field = 'invoice_date'
    filter_fields = {'status': 'status', 'customer': 'customer_id', 'sales_order': 'sales_order_id'}
    search_fields = ('number', 'reference', 'customer__name', 'sales_order__number')
    select_related = ('customer', 'sales_order', 'issued_by')
    create_service = staticmethod(services.create_invoice)
    update_service = staticmethod(services.update_invoice)
    not_found_message = 'Invoice not found.'

    def extra_filters(self, queryset, params):
        if params.get('overdue') == 'true':
            queryset = queryset.filter(status__in=SalesInvoice.OPEN, due_date__lt=timezone.localdate())
        return queryset

    @action(detail=True, methods=['post'], url_path='issue')
    @handle_exceptions
    def issue(self, request, pk):
        return self._transition(request, pk, 'sales.invoice.issue', services.issue_invoice)

    @action(detail=True, methods=['post'], url_path='cancel')
    @handle_exceptions
    def cancel(self, request, pk):
        return self._transition(request, pk, 'sales.invoice.issue', services.cancel_invoice)

    @action(detail=True, methods=['post'], url_path='payments')
    @handle_exceptions
    def payments(self, request, pk):
        denied = authorize(request, 'sales.payment.manage')
        if denied:
            return denied
        invoice = self._document(request, pk, 'sales.invoice.view')
        serializer = PaymentInput(data=request.data)
        if not serializer.is_valid():
            return api_error(first_error(serializer))
        payment = services.record_payment(invoice, request.user, dict(serializer.validated_data))
        return api_response(data=PaymentSerializer(payment).data, status_code=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='refunds')
    @handle_exceptions
    def refunds(self, request, pk):
        denied = authorize(request, 'sales.payment.manage')
        if denied:
            return denied
        invoice = self._document(request, pk, 'sales.invoice.view')
        serializer = PaymentInput(data=request.data)
        if not serializer.is_valid():
            return api_error(first_error(serializer))
        payment = services.record_refund(invoice, request.user, dict(serializer.validated_data))
        return api_response(data=PaymentSerializer(payment).data, status_code=status.HTTP_201_CREATED)

    @action(detail=True, methods=['delete'], url_path=r'payments/(?P<payment_id>\d+)')
    @handle_exceptions
    def payment(self, request, pk, payment_id):
        denied = authorize(request, 'sales.payment.manage')
        if denied:
            return denied
        invoice = self._document(request, pk, 'sales.invoice.view')
        services.remove_payment(invoice, request.user, int(payment_id))
        return api_response(data={'id': int(payment_id), 'deleted': True})


class SalesReturnViewSet(DocumentViewSet):
    model = SalesReturn
    list_serializer = ReturnListSerializer
    detail_serializer = ReturnSerializer
    input_serializer = ReturnInput
    permission = 'sales.return'
    date_field = 'return_date'
    filter_fields = {'status': 'status', 'customer': 'customer_id', 'delivery': 'delivery_id'}
    search_fields = ('number', 'reason', 'delivery__number', 'customer__name')
    select_related = ('customer', 'delivery', 'delivery__warehouse', 'delivery__sales_order', 'stock_entry', 'posted_by')
    create_service = staticmethod(services.create_return)
    update_service = staticmethod(services.update_return)
    not_found_message = 'Sales return not found.'

    @action(detail=True, methods=['post'], url_path='post')
    @handle_exceptions
    def post_return(self, request, pk):
        return self._transition(request, pk, 'sales.return.post', services.post_return)

    @action(detail=True, methods=['post'], url_path='cancel')
    @handle_exceptions
    def cancel(self, request, pk):
        return self._transition(request, pk, 'sales.return.post', services.cancel_return)


class CreditNoteViewSet(DocumentViewSet):
    model = CreditNote
    list_serializer = CreditNoteListSerializer
    detail_serializer = CreditNoteSerializer
    input_serializer = CreditNoteInput
    permission = 'sales.creditnote'
    date_field = 'credit_date'
    filter_fields = {'status': 'status', 'customer': 'customer_id', 'invoice': 'invoice_id'}
    search_fields = ('number', 'reason', 'invoice__number', 'customer__name')
    select_related = ('customer', 'invoice', 'sales_return', 'issued_by')
    create_service = staticmethod(services.create_credit_note)
    update_service = staticmethod(services.update_credit_note)
    not_found_message = 'Credit note not found.'

    @action(detail=True, methods=['post'], url_path='issue')
    @handle_exceptions
    def issue(self, request, pk):
        return self._transition(request, pk, 'sales.creditnote.issue', services.issue_credit_note)

    @action(detail=True, methods=['post'], url_path='cancel')
    @handle_exceptions
    def cancel(self, request, pk):
        return self._transition(request, pk, 'sales.creditnote.issue', services.cancel_credit_note)


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------
class SalesByCustomerViewSet(viewsets.ViewSet):
    """Value of issued invoices per customer for a period."""

    @handle_exceptions
    @check_authentication('sales.report.view')
    def list(self, request):
        organization = require_organization(request.user)
        params = request.query_params
        invoices = SalesInvoice.objects.for_organization(organization).exclude(
            status__in=(SalesInvoice.DRAFT, SalesInvoice.CANCELLED))
        if params.get('date_from'):
            invoices = invoices.filter(invoice_date__gte=params['date_from'])
        if params.get('date_to'):
            invoices = invoices.filter(invoice_date__lte=params['date_to'])
        search = (params.get('search') or '').strip()
        if search:
            invoices = invoices.filter(Q(customer__name__icontains=search) | Q(customer__code__icontains=search))

        rows = (invoices.values('customer_id', 'customer__code', 'customer__name')
                .annotate(invoice_count=Count('id'), subtotal=Sum('subtotal'), tax_total=Sum('tax_total'),
                          total=Sum('total'), credited=Sum('credited_amount'), paid=Sum('paid_amount'))
                .order_by('-total', 'customer__name'))
        return api_response(data=paginate(request, rows, lambda page: [{
            'customer': r['customer_id'], 'customer_code': r['customer__code'], 'customer_name': r['customer__name'],
            'invoice_count': r['invoice_count'], 'subtotal': r['subtotal'], 'tax_total': r['tax_total'],
            'total': r['total'], 'credited': r['credited'], 'paid': r['paid'],
            'balance': r['total'] - r['credited'] - r['paid'],
        } for r in page]))


class ReceivablesViewSet(viewsets.ViewSet):
    """Invoices that are issued but not fully paid, oldest due date first."""

    @handle_exceptions
    @check_authentication('sales.report.view')
    def list(self, request):
        organization = require_organization(request.user)
        params = request.query_params
        today = timezone.localdate()
        invoices = (SalesInvoice.objects.for_organization(organization).filter(status__in=SalesInvoice.OPEN)
                    .select_related('customer'))
        if params.get('customer'):
            invoices = invoices.filter(customer_id=params['customer'])
        if params.get('overdue') == 'true':
            invoices = invoices.filter(due_date__lt=today)
        search = (params.get('search') or '').strip()
        if search:
            invoices = invoices.filter(Q(number__icontains=search) | Q(customer__name__icontains=search))
        invoices = invoices.order_by(F('due_date').asc(nulls_last=True), 'number')

        return api_response(data=paginate(request, invoices, lambda page: [{
            'id': i.pk, 'number': i.number, 'customer': i.customer_id, 'customer_name': i.customer.name,
            'invoice_date': i.invoice_date, 'due_date': i.due_date, 'total': i.total, 'paid_amount': i.paid_amount,
            'balance': i.balance, 'days_overdue': (today - i.due_date).days if i.due_date and i.due_date < today else 0,
        } for i in page]))


class PendingDeliveriesViewSet(viewsets.ViewSet):
    """Order lines on confirmed orders that have not been fully delivered."""

    @handle_exceptions
    @check_authentication('sales.report.view')
    def list(self, request):
        organization = require_organization(request.user)
        params = request.query_params
        today = timezone.localdate()
        lines = (
            SalesOrderLine.objects.filter(order__organization=organization, order__status__in=SalesOrder.DELIVERABLE)
            .annotate(pending=F('quantity') - F('delivered_quantity')).filter(pending__gt=0)
            .select_related('order', 'order__customer')
        )
        if params.get('customer'):
            lines = lines.filter(order__customer_id=params['customer'])
        if params.get('overdue') == 'true':
            lines = lines.filter(order__delivery_date__lt=today)
        search = (params.get('search') or '').strip()
        if search:
            lines = lines.filter(Q(description__icontains=search) | Q(order__number__icontains=search)
                                 | Q(order__customer__name__icontains=search))
        lines = lines.order_by(F('order__delivery_date').asc(nulls_last=True), 'order__number', 'id')

        return api_response(data=paginate(request, lines, lambda page: [{
            'id': l.pk, 'order': l.order_id, 'order_number': l.order.number, 'customer_name': l.order.customer.name,
            'delivery_date': l.order.delivery_date, 'description': l.description, 'unit': l.unit,
            'quantity': l.quantity, 'delivered_quantity': l.delivered_quantity, 'pending': l.pending,
            'overdue': bool(l.order.delivery_date and l.order.delivery_date < today),
        } for l in page]))
