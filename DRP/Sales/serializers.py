from django.utils import timezone
from rest_framework import serializers

from .models import (
    CreditNote, CreditNoteLine, Customer, CustomerContact, Delivery, DeliveryLine, InvoicePayment, SalesInvoice,
    SalesInvoiceLine, SalesOrder, SalesOrderLine, SalesQuotation, SalesQuotationLine, SalesReturn, SalesReturnLine,
)
from .services import next_customer_code


# ---------------------------------------------------------------------------
# Customers
# ---------------------------------------------------------------------------
class CustomerContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomerContact
        fields = ('id', 'name', 'designation', 'email', 'phone', 'is_primary')
        read_only_fields = ('id',)


class CustomerSerializer(serializers.ModelSerializer):
    code = serializers.CharField(required=False, allow_blank=True, max_length=30)
    primary_contact = serializers.SerializerMethodField()

    class Meta:
        model = Customer
        fields = ('id', 'code', 'name', 'email', 'phone', 'address', 'shipping_address', 'tax_number',
                  'payment_terms_days', 'notes', 'active', 'primary_contact')
        read_only_fields = ('id',)

    def get_primary_contact(self, obj):
        contacts = list(obj.contacts.all())
        return contacts[0].name if contacts else None

    def validate_code(self, value):
        value = value.strip().upper()
        if not value:
            return value
        clash = Customer.objects.filter(organization=self.context['organization'], code__iexact=value)
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError('A customer with this code already exists.')
        return value

    def create(self, validated_data):
        if not validated_data.get('code'):
            validated_data['code'] = next_customer_code(validated_data['organization'])
        return super().create(validated_data)

    def update(self, instance, validated_data):
        if 'code' in validated_data and not validated_data['code']:
            validated_data.pop('code')
        return super().update(instance, validated_data)


# ---------------------------------------------------------------------------
# Lines
# ---------------------------------------------------------------------------
class _ItemNames(serializers.ModelSerializer):
    item_sku = serializers.CharField(source='item.sku', read_only=True, default='')


class PricedLineSerializer(_ItemNames):
    tax_rate_name = serializers.CharField(source='tax_rate.name', read_only=True, default='')

    FIELDS = ('id', 'item', 'item_sku', 'description', 'unit', 'quantity', 'unit_price', 'discount_percent',
              'tax_rate', 'tax_rate_name', 'tax_percent', 'line_net', 'line_tax', 'line_total', 'remarks')


class QuotationLineSerializer(PricedLineSerializer):
    class Meta:
        model = SalesQuotationLine
        fields = PricedLineSerializer.FIELDS


class OrderLineSerializer(PricedLineSerializer):
    outstanding = serializers.DecimalField(max_digits=14, decimal_places=3, read_only=True)
    to_invoice = serializers.DecimalField(max_digits=14, decimal_places=3, read_only=True)
    track_batches = serializers.BooleanField(source='item.track_batches', read_only=True, default=False)

    class Meta:
        model = SalesOrderLine
        fields = PricedLineSerializer.FIELDS + ('delivered_quantity', 'invoiced_quantity', 'outstanding', 'to_invoice',
                                                'track_batches')


class DeliveryLineSerializer(_ItemNames):
    track_batches = serializers.BooleanField(source='item.track_batches', read_only=True, default=False)
    order_quantity = serializers.DecimalField(source='order_line.quantity', max_digits=14, decimal_places=3, read_only=True)

    class Meta:
        model = DeliveryLine
        fields = ('id', 'order_line', 'item', 'item_sku', 'track_batches', 'description', 'unit', 'quantity',
                  'order_quantity', 'batch_number', 'returned_quantity', 'remarks')


class InvoiceLineSerializer(PricedLineSerializer):
    class Meta:
        model = SalesInvoiceLine
        fields = PricedLineSerializer.FIELDS + ('order_line', 'credited_quantity')


class CreditNoteLineSerializer(PricedLineSerializer):
    class Meta:
        model = CreditNoteLine
        fields = PricedLineSerializer.FIELDS + ('invoice_line',)


class ReturnLineSerializer(serializers.ModelSerializer):
    description = serializers.CharField(source='delivery_line.description', read_only=True)
    unit = serializers.CharField(source='delivery_line.unit', read_only=True)
    item = serializers.IntegerField(source='delivery_line.item_id', read_only=True)
    item_sku = serializers.CharField(source='delivery_line.item.sku', read_only=True, default='')
    batch_number = serializers.CharField(source='delivery_line.batch_number', read_only=True)
    order_line = serializers.IntegerField(source='delivery_line.order_line_id', read_only=True)
    delivered_quantity = serializers.DecimalField(source='delivery_line.quantity', max_digits=14, decimal_places=3, read_only=True)

    class Meta:
        model = SalesReturnLine
        fields = ('id', 'delivery_line', 'item', 'item_sku', 'description', 'unit', 'quantity', 'delivered_quantity',
                  'batch_number', 'order_line', 'remarks')


class PaymentSerializer(serializers.ModelSerializer):
    method_label = serializers.CharField(source='get_method_display', read_only=True)
    created_by_name = serializers.SerializerMethodField()

    is_refund = serializers.SerializerMethodField()

    class Meta:
        model = InvoicePayment
        fields = ('id', 'payment_date', 'amount', 'is_refund', 'method', 'method_label', 'reference', 'created_by_name')

    def get_is_refund(self, obj):
        return obj.amount < 0

    def get_created_by_name(self, obj):
        return obj.created_by.get_full_name() or obj.created_by.email


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------
def _person(user):
    return (user.get_full_name() or user.email) if user else None


class _DocumentSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    created_by_name = serializers.SerializerMethodField()
    customer_name = serializers.CharField(source='customer.name', read_only=True, default='')

    def get_created_by_name(self, obj):
        return _person(obj.created_by)


class QuotationListSerializer(_DocumentSerializer):
    class Meta:
        model = SalesQuotation
        fields = ('id', 'number', 'status', 'status_label', 'customer', 'customer_name', 'quotation_date', 'valid_until',
                  'reference', 'subtotal', 'tax_total', 'total', 'created_by_name')


class QuotationSerializer(QuotationListSerializer):
    lines = QuotationLineSerializer(many=True, read_only=True)

    class Meta(QuotationListSerializer.Meta):
        fields = QuotationListSerializer.Meta.fields + ('notes', 'lines')


class OrderListSerializer(_DocumentSerializer):
    warehouse_name = serializers.CharField(source='warehouse.name', read_only=True, default='')

    class Meta:
        model = SalesOrder
        fields = ('id', 'number', 'status', 'status_label', 'customer', 'customer_name', 'order_date', 'delivery_date',
                  'reference', 'warehouse_name', 'subtotal', 'tax_total', 'total', 'created_by_name')


class OrderSerializer(OrderListSerializer):
    lines = OrderLineSerializer(many=True, read_only=True)
    confirmed_by_name = serializers.SerializerMethodField()
    quotation_number = serializers.CharField(source='quotation.number', read_only=True, default='')

    class Meta(OrderListSerializer.Meta):
        fields = OrderListSerializer.Meta.fields + (
            'warehouse', 'payment_terms_days', 'notes', 'quotation', 'quotation_number', 'confirmed_by_name',
            'confirmed_at', 'lines')

    def get_confirmed_by_name(self, obj):
        return _person(obj.confirmed_by)


class DeliveryListSerializer(_DocumentSerializer):
    order_number = serializers.CharField(source='sales_order.number', read_only=True)
    warehouse_name = serializers.CharField(source='warehouse.name', read_only=True, default='')

    class Meta:
        model = Delivery
        fields = ('id', 'number', 'status', 'status_label', 'sales_order', 'order_number', 'customer', 'customer_name',
                  'delivery_date', 'warehouse_name', 'transport', 'created_by_name')


class DeliverySerializer(DeliveryListSerializer):
    lines = DeliveryLineSerializer(many=True, read_only=True)
    posted_by_name = serializers.SerializerMethodField()
    stock_entry_number = serializers.CharField(source='stock_entry.number', read_only=True, default='')

    class Meta(DeliveryListSerializer.Meta):
        fields = DeliveryListSerializer.Meta.fields + (
            'warehouse', 'notes', 'stock_entry', 'stock_entry_number', 'posted_by_name', 'posted_at', 'lines')

    def get_posted_by_name(self, obj):
        return _person(obj.posted_by)


class InvoiceListSerializer(_DocumentSerializer):
    order_number = serializers.CharField(source='sales_order.number', read_only=True, default='')
    balance = serializers.DecimalField(max_digits=16, decimal_places=2, read_only=True)
    refund_due = serializers.SerializerMethodField()
    is_overdue = serializers.SerializerMethodField()

    class Meta:
        model = SalesInvoice
        fields = ('id', 'number', 'status', 'status_label', 'customer', 'customer_name', 'sales_order', 'order_number',
                  'invoice_date', 'due_date', 'reference', 'subtotal', 'tax_total', 'total', 'credited_amount', 'paid_amount',
                  'balance', 'refund_due', 'is_overdue', 'created_by_name')

    def get_refund_due(self, obj):
        return str(-obj.balance) if obj.status != SalesInvoice.CANCELLED and obj.balance < 0 else None

    def get_is_overdue(self, obj):
        return bool(obj.status in SalesInvoice.OPEN and obj.due_date and obj.due_date < timezone.localdate())


class InvoiceSerializer(InvoiceListSerializer):
    lines = InvoiceLineSerializer(many=True, read_only=True)
    payments = PaymentSerializer(many=True, read_only=True)
    issued_by_name = serializers.SerializerMethodField()
    customer_address = serializers.CharField(source='customer.address', read_only=True, default='')
    customer_tax_number = serializers.CharField(source='customer.tax_number', read_only=True, default='')

    class Meta(InvoiceListSerializer.Meta):
        fields = InvoiceListSerializer.Meta.fields + (
            'payment_terms_days', 'notes', 'issued_by_name', 'issued_at', 'customer_address', 'customer_tax_number',
            'lines', 'payments')

    def get_issued_by_name(self, obj):
        return _person(obj.issued_by)


class ReturnListSerializer(_DocumentSerializer):
    delivery_number = serializers.CharField(source='delivery.number', read_only=True)

    class Meta:
        model = SalesReturn
        fields = ('id', 'number', 'status', 'status_label', 'delivery', 'delivery_number', 'customer', 'customer_name',
                  'return_date', 'reason', 'created_by_name')


class ReturnSerializer(ReturnListSerializer):
    lines = ReturnLineSerializer(many=True, read_only=True)
    posted_by_name = serializers.SerializerMethodField()
    stock_entry_number = serializers.CharField(source='stock_entry.number', read_only=True, default='')
    warehouse_name = serializers.CharField(source='delivery.warehouse.name', read_only=True, default='')
    sales_order = serializers.IntegerField(source='delivery.sales_order_id', read_only=True)
    order_number = serializers.CharField(source='delivery.sales_order.number', read_only=True)

    class Meta(ReturnListSerializer.Meta):
        fields = ReturnListSerializer.Meta.fields + (
            'notes', 'sales_order', 'order_number', 'warehouse_name', 'stock_entry', 'stock_entry_number',
            'posted_by_name', 'posted_at', 'lines')

    def get_posted_by_name(self, obj):
        return _person(obj.posted_by)


class CreditNoteListSerializer(_DocumentSerializer):
    invoice_number = serializers.CharField(source='invoice.number', read_only=True)

    class Meta:
        model = CreditNote
        fields = ('id', 'number', 'status', 'status_label', 'invoice', 'invoice_number', 'customer', 'customer_name',
                  'credit_date', 'reason', 'sales_return', 'subtotal', 'tax_total', 'total', 'created_by_name')


class CreditNoteSerializer(CreditNoteListSerializer):
    lines = CreditNoteLineSerializer(many=True, read_only=True)
    issued_by_name = serializers.SerializerMethodField()
    return_number = serializers.CharField(source='sales_return.number', read_only=True, default='')

    class Meta(CreditNoteListSerializer.Meta):
        fields = CreditNoteListSerializer.Meta.fields + (
            'notes', 'return_number', 'issued_by_name', 'issued_at', 'lines')

    def get_issued_by_name(self, obj):
        return _person(obj.issued_by)


# ---------------------------------------------------------------------------
# Input: only the shape of a request. References and rules are checked in services.
# ---------------------------------------------------------------------------
class _LineInput(serializers.Serializer):
    item_id = serializers.IntegerField(required=False, allow_null=True)
    description = serializers.CharField(required=False, allow_blank=True, max_length=255)
    unit = serializers.CharField(required=False, allow_blank=True, max_length=20)
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3)
    remarks = serializers.CharField(required=False, allow_blank=True, max_length=255)


class PricedLineInput(_LineInput):
    unit_price = serializers.DecimalField(max_digits=14, decimal_places=4, required=False, min_value=0)
    discount_percent = serializers.DecimalField(max_digits=5, decimal_places=2, required=False, min_value=0, max_value=100)
    tax_rate_id = serializers.IntegerField(required=False, allow_null=True)


class QuotationInput(serializers.Serializer):
    customer_id = serializers.IntegerField(required=False)
    quotation_date = serializers.DateField(required=False)
    valid_until = serializers.DateField(required=False, allow_null=True)
    reference = serializers.CharField(required=False, allow_blank=True, max_length=100)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    lines = PricedLineInput(many=True, required=False, max_length=200)


class OrderInput(serializers.Serializer):
    customer_id = serializers.IntegerField(required=False)
    order_date = serializers.DateField(required=False)
    delivery_date = serializers.DateField(required=False, allow_null=True)
    reference = serializers.CharField(required=False, allow_blank=True, max_length=100)
    warehouse_id = serializers.IntegerField(required=False, allow_null=True)
    payment_terms_days = serializers.IntegerField(required=False, min_value=0, max_value=3650)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    lines = PricedLineInput(many=True, required=False, max_length=200)


class DeliveryLineInput(serializers.Serializer):
    order_line_id = serializers.IntegerField()
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3)
    batch_number = serializers.CharField(required=False, allow_blank=True, max_length=50)
    remarks = serializers.CharField(required=False, allow_blank=True, max_length=255)


class DeliveryInput(serializers.Serializer):
    sales_order_id = serializers.IntegerField(required=False)
    delivery_date = serializers.DateField(required=False)
    warehouse_id = serializers.IntegerField(required=False, allow_null=True)
    transport = serializers.CharField(required=False, allow_blank=True, max_length=150)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    lines = DeliveryLineInput(many=True, required=False, max_length=200)


class InvoiceLineInput(PricedLineInput):
    """An invoice line either bills an order line (then only the quantity counts) or is free-form."""
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3)
    order_line_id = serializers.IntegerField(required=False)


class InvoiceInput(serializers.Serializer):
    customer_id = serializers.IntegerField(required=False)
    sales_order_id = serializers.IntegerField(required=False, allow_null=True)
    invoice_date = serializers.DateField(required=False)
    reference = serializers.CharField(required=False, allow_blank=True, max_length=100)
    payment_terms_days = serializers.IntegerField(required=False, min_value=0, max_value=3650)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    lines = InvoiceLineInput(many=True, required=False, max_length=200)


class PaymentInput(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=16, decimal_places=2, min_value=0)
    payment_date = serializers.DateField(required=False)
    method = serializers.ChoiceField(choices=[m[0] for m in InvoicePayment.METHODS], required=False)
    reference = serializers.CharField(required=False, allow_blank=True, max_length=100)


class ReturnLineInput(serializers.Serializer):
    delivery_line_id = serializers.IntegerField()
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3)
    remarks = serializers.CharField(required=False, allow_blank=True, max_length=255)


class ReturnInput(serializers.Serializer):
    delivery_id = serializers.IntegerField(required=False)
    return_date = serializers.DateField(required=False)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=255)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    lines = ReturnLineInput(many=True, required=False, max_length=200)


class CreditLineInput(PricedLineInput):
    """Either credits part of an invoice line (invoice_line_id and quantity) or is a free-form adjustment."""
    invoice_line_id = serializers.IntegerField(required=False)


class CreditNoteInput(serializers.Serializer):
    invoice_id = serializers.IntegerField(required=False)
    sales_return_id = serializers.IntegerField(required=False, allow_null=True)
    credit_date = serializers.DateField(required=False)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=255)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    lines = CreditLineInput(many=True, required=False, max_length=200)
