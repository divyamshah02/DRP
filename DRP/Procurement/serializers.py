from rest_framework import serializers

from .models import (
    GoodsReceipt, GoodsReceiptLine, PurchaseOrder, PurchaseOrderLine, PurchaseRequest, PurchaseRequestLine,
    PurchaseReturn, PurchaseReturnLine, Vendor, VendorContact, VendorQuotation, VendorQuotationLine,
)
from .services import next_vendor_code


# ---------------------------------------------------------------------------
# Vendors
# ---------------------------------------------------------------------------
class VendorContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = VendorContact
        fields = ('id', 'name', 'designation', 'email', 'phone', 'is_primary')
        read_only_fields = ('id',)


class VendorSerializer(serializers.ModelSerializer):
    code = serializers.CharField(required=False, allow_blank=True, max_length=30)
    primary_contact = serializers.SerializerMethodField()

    class Meta:
        model = Vendor
        fields = ('id', 'code', 'name', 'email', 'phone', 'address', 'tax_number', 'payment_terms_days', 'notes',
                  'active', 'primary_contact')
        read_only_fields = ('id',)

    def get_primary_contact(self, obj):
        contacts = list(obj.contacts.all())
        return contacts[0].name if contacts else None

    def validate_code(self, value):
        value = value.strip().upper()
        if not value:
            return value
        clash = Vendor.objects.filter(organization=self.context['organization'], code__iexact=value)
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError('A vendor with this code already exists.')
        return value

    def create(self, validated_data):
        if not validated_data.get('code'):
            validated_data['code'] = next_vendor_code(validated_data['organization'])
        return super().create(validated_data)

    def update(self, instance, validated_data):
        if 'code' in validated_data and not validated_data['code']:
            validated_data.pop('code')
        return super().update(instance, validated_data)


# ---------------------------------------------------------------------------
# Shared pieces
# ---------------------------------------------------------------------------
class _ItemNames(serializers.ModelSerializer):
    item_sku = serializers.CharField(source='item.sku', read_only=True, default='')


class RequestLineSerializer(_ItemNames):
    class Meta:
        model = PurchaseRequestLine
        fields = ('id', 'item', 'item_sku', 'description', 'unit', 'quantity', 'remarks')


class PricedLineSerializer(_ItemNames):
    """Common output of a priced line; subclasses name the model."""

    tax_rate_name = serializers.CharField(source='tax_rate.name', read_only=True, default='')

    FIELDS = ('id', 'item', 'item_sku', 'description', 'unit', 'quantity', 'unit_price', 'discount_percent',
              'tax_rate', 'tax_rate_name', 'tax_percent', 'line_net', 'line_tax', 'line_total', 'remarks')


class QuotationLineSerializer(PricedLineSerializer):
    class Meta:
        model = VendorQuotationLine
        fields = PricedLineSerializer.FIELDS


class OrderLineSerializer(PricedLineSerializer):
    outstanding = serializers.DecimalField(max_digits=14, decimal_places=3, read_only=True)
    track_batches = serializers.BooleanField(source='item.track_batches', read_only=True, default=False)

    class Meta:
        model = PurchaseOrderLine
        fields = PricedLineSerializer.FIELDS + ('received_quantity', 'outstanding', 'track_batches')


class ReceiptLineSerializer(_ItemNames):
    track_batches = serializers.BooleanField(source='item.track_batches', read_only=True, default=False)
    order_quantity = serializers.DecimalField(source='order_line.quantity', max_digits=14, decimal_places=3, read_only=True)

    class Meta:
        model = GoodsReceiptLine
        fields = ('id', 'order_line', 'item', 'item_sku', 'track_batches', 'description', 'unit', 'quantity', 'order_quantity',
                  'unit_cost', 'batch_number', 'expiry_date', 'returned_quantity', 'remarks')


class ReturnLineSerializer(serializers.ModelSerializer):
    description = serializers.CharField(source='receipt_line.description', read_only=True)
    unit = serializers.CharField(source='receipt_line.unit', read_only=True)
    batch_number = serializers.CharField(source='receipt_line.batch_number', read_only=True)
    received_quantity = serializers.DecimalField(source='receipt_line.quantity', max_digits=14, decimal_places=3, read_only=True)

    class Meta:
        model = PurchaseReturnLine
        fields = ('id', 'receipt_line', 'description', 'unit', 'batch_number', 'received_quantity', 'quantity', 'remarks')


class _DocumentSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    created_by_name = serializers.SerializerMethodField()
    vendor_name = serializers.CharField(source='vendor.name', read_only=True, default='')

    def get_created_by_name(self, obj):
        return obj.created_by.get_full_name() or obj.created_by.email


def _person(user):
    return (user.get_full_name() or user.email) if user else None


# ---------------------------------------------------------------------------
# Documents (list serializer has no lines; the detail one has)
# ---------------------------------------------------------------------------
class RequestListSerializer(_DocumentSerializer):
    department_name = serializers.CharField(source='department.name', read_only=True, default='')
    line_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = PurchaseRequest
        fields = ('id', 'number', 'status', 'status_label', 'request_date', 'required_by', 'department',
                  'department_name', 'purpose', 'created_by_name', 'line_count')


class RequestSerializer(RequestListSerializer):
    lines = RequestLineSerializer(many=True, read_only=True)
    decided_by_name = serializers.SerializerMethodField()

    class Meta(RequestListSerializer.Meta):
        fields = RequestListSerializer.Meta.fields + ('notes', 'decided_by_name', 'decided_at', 'decision_note', 'lines')

    def get_decided_by_name(self, obj):
        return _person(obj.decided_by)


class QuotationListSerializer(_DocumentSerializer):
    class Meta:
        model = VendorQuotation
        fields = ('id', 'number', 'status', 'status_label', 'vendor', 'vendor_name', 'quotation_date', 'valid_until',
                  'reference', 'subtotal', 'tax_total', 'total', 'created_by_name')


class QuotationSerializer(QuotationListSerializer):
    lines = QuotationLineSerializer(many=True, read_only=True)

    class Meta(QuotationListSerializer.Meta):
        fields = QuotationListSerializer.Meta.fields + ('notes', 'request', 'lines')


class OrderListSerializer(_DocumentSerializer):
    warehouse_name = serializers.CharField(source='delivery_warehouse.name', read_only=True, default='')

    class Meta:
        model = PurchaseOrder
        fields = ('id', 'number', 'status', 'status_label', 'vendor', 'vendor_name', 'order_date', 'expected_date',
                  'reference', 'warehouse_name', 'subtotal', 'tax_total', 'total', 'created_by_name')


class OrderSerializer(OrderListSerializer):
    lines = OrderLineSerializer(many=True, read_only=True)
    approved_by_name = serializers.SerializerMethodField()
    request_number = serializers.CharField(source='request.number', read_only=True, default='')
    quotation_number = serializers.CharField(source='quotation.number', read_only=True, default='')

    class Meta(OrderListSerializer.Meta):
        fields = OrderListSerializer.Meta.fields + (
            'delivery_warehouse', 'payment_terms_days', 'notes', 'request', 'request_number', 'quotation',
            'quotation_number', 'approved_by_name', 'approved_at', 'lines')

    def get_approved_by_name(self, obj):
        return _person(obj.approved_by)


class ReceiptListSerializer(_DocumentSerializer):
    order_number = serializers.CharField(source='purchase_order.number', read_only=True)
    warehouse_name = serializers.CharField(source='warehouse.name', read_only=True, default='')

    class Meta:
        model = GoodsReceipt
        fields = ('id', 'number', 'status', 'status_label', 'purchase_order', 'order_number', 'vendor', 'vendor_name',
                  'receipt_date', 'warehouse_name', 'delivery_note', 'created_by_name')


class ReceiptSerializer(ReceiptListSerializer):
    lines = ReceiptLineSerializer(many=True, read_only=True)
    posted_by_name = serializers.SerializerMethodField()
    stock_entry_number = serializers.CharField(source='stock_entry.number', read_only=True, default='')

    class Meta(ReceiptListSerializer.Meta):
        fields = ReceiptListSerializer.Meta.fields + (
            'warehouse', 'notes', 'stock_entry', 'stock_entry_number', 'posted_by_name', 'posted_at', 'lines')

    def get_posted_by_name(self, obj):
        return _person(obj.posted_by)


class ReturnListSerializer(_DocumentSerializer):
    receipt_number = serializers.CharField(source='receipt.number', read_only=True)

    class Meta:
        model = PurchaseReturn
        fields = ('id', 'number', 'status', 'status_label', 'receipt', 'receipt_number', 'vendor', 'vendor_name',
                  'return_date', 'reason', 'created_by_name')


class ReturnSerializer(ReturnListSerializer):
    lines = ReturnLineSerializer(many=True, read_only=True)
    posted_by_name = serializers.SerializerMethodField()
    stock_entry_number = serializers.CharField(source='stock_entry.number', read_only=True, default='')

    class Meta(ReturnListSerializer.Meta):
        fields = ReturnListSerializer.Meta.fields + (
            'notes', 'stock_entry', 'stock_entry_number', 'posted_by_name', 'posted_at', 'lines')

    def get_posted_by_name(self, obj):
        return _person(obj.posted_by)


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


class RequestInput(serializers.Serializer):
    request_date = serializers.DateField(required=False)
    required_by = serializers.DateField(required=False, allow_null=True)
    department_id = serializers.IntegerField(required=False, allow_null=True)
    purpose = serializers.CharField(required=False, allow_blank=True, max_length=255)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    lines = _LineInput(many=True, required=False, max_length=200)


class QuotationInput(serializers.Serializer):
    vendor_id = serializers.IntegerField(required=False)
    quotation_date = serializers.DateField(required=False)
    valid_until = serializers.DateField(required=False, allow_null=True)
    reference = serializers.CharField(required=False, allow_blank=True, max_length=100)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    lines = PricedLineInput(many=True, required=False, max_length=200)


class OrderInput(serializers.Serializer):
    vendor_id = serializers.IntegerField(required=False)
    order_date = serializers.DateField(required=False)
    expected_date = serializers.DateField(required=False, allow_null=True)
    reference = serializers.CharField(required=False, allow_blank=True, max_length=100)
    delivery_warehouse_id = serializers.IntegerField(required=False, allow_null=True)
    payment_terms_days = serializers.IntegerField(required=False, min_value=0, max_value=3650)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    lines = PricedLineInput(many=True, required=False, max_length=200)


class ReceiptLineInput(serializers.Serializer):
    order_line_id = serializers.IntegerField()
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3)
    batch_number = serializers.CharField(required=False, allow_blank=True, max_length=50)
    expiry_date = serializers.DateField(required=False, allow_null=True)
    remarks = serializers.CharField(required=False, allow_blank=True, max_length=255)


class ReceiptInput(serializers.Serializer):
    purchase_order_id = serializers.IntegerField(required=False)
    receipt_date = serializers.DateField(required=False)
    warehouse_id = serializers.IntegerField(required=False, allow_null=True)
    delivery_note = serializers.CharField(required=False, allow_blank=True, max_length=100)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    lines = ReceiptLineInput(many=True, required=False, max_length=200)


class ReturnLineInput(serializers.Serializer):
    receipt_line_id = serializers.IntegerField()
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3)
    remarks = serializers.CharField(required=False, allow_blank=True, max_length=255)


class ReturnInput(serializers.Serializer):
    receipt_id = serializers.IntegerField(required=False)
    return_date = serializers.DateField(required=False)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=255)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    lines = ReturnLineInput(many=True, required=False, max_length=200)
