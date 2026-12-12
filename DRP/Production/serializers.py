from decimal import Decimal

from rest_framework import serializers

from Inventory.models import StockBalance

from .models import BillOfMaterials, BomLine, WorkOrder, WorkOrderEvent, WorkOrderLine


def _person(user):
    return (user.get_full_name() or user.email) if user else None


class BomLineSerializer(serializers.ModelSerializer):
    item_sku = serializers.CharField(source='item.sku', read_only=True)
    item_name = serializers.CharField(source='item.name', read_only=True)
    unit = serializers.CharField(source='item.unit', read_only=True)

    class Meta:
        model = BomLine
        fields = ('id', 'item', 'item_sku', 'item_name', 'unit', 'quantity', 'scrap_percent', 'remarks')


class BomSerializer(serializers.ModelSerializer):
    item_sku = serializers.CharField(source='item.sku', read_only=True)
    item_name = serializers.CharField(source='item.name', read_only=True)
    unit = serializers.CharField(source='item.unit', read_only=True)
    lines = BomLineSerializer(many=True, read_only=True)
    line_count = serializers.SerializerMethodField()

    class Meta:
        model = BillOfMaterials
        fields = ('id', 'code', 'name', 'item', 'item_sku', 'item_name', 'unit', 'output_quantity', 'notes', 'active',
                  'line_count', 'lines')

    def get_line_count(self, obj):
        return len(obj.lines.all())


class BomLineInput(serializers.Serializer):
    item_id = serializers.IntegerField()
    quantity = serializers.DecimalField(max_digits=14, decimal_places=4)
    scrap_percent = serializers.DecimalField(max_digits=5, decimal_places=2, required=False, min_value=0, max_value=100)
    remarks = serializers.CharField(required=False, allow_blank=True, max_length=255)


class BomInput(serializers.Serializer):
    name = serializers.CharField(required=False, allow_blank=True, max_length=200)
    item_id = serializers.IntegerField(required=False)
    output_quantity = serializers.DecimalField(max_digits=14, decimal_places=3, required=False, min_value=0)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    active = serializers.BooleanField(required=False)
    lines = BomLineInput(many=True, required=False, max_length=200)


class WorkOrderLineSerializer(serializers.ModelSerializer):
    item_sku = serializers.CharField(source='item.sku', read_only=True)
    item_name = serializers.CharField(source='item.name', read_only=True)
    unit = serializers.CharField(source='item.unit', read_only=True)
    track_batches = serializers.BooleanField(source='item.track_batches', read_only=True)
    outstanding = serializers.DecimalField(max_digits=14, decimal_places=3, read_only=True)
    on_hand = serializers.SerializerMethodField()

    class Meta:
        model = WorkOrderLine
        fields = ('id', 'item', 'item_sku', 'item_name', 'unit', 'track_batches', 'required_quantity', 'issued_quantity',
                  'outstanding', 'issued_cost', 'on_hand')

    def get_on_hand(self, obj):
        warehouse = self.context.get('source_warehouse_id')
        if warehouse is None:
            return None
        balance = StockBalance.objects.filter(item_id=obj.item_id, warehouse_id=warehouse).first()
        return balance.quantity if balance else 0


class EventSerializer(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()
    stock_entry_number = serializers.CharField(source='stock_entry.number', read_only=True, default='')

    class Meta:
        model = WorkOrderEvent
        fields = ('id', 'kind', 'event_date', 'summary', 'quantity', 'cost', 'stock_entry', 'stock_entry_number', 'created_by_name', 'created_at')

    def get_created_by_name(self, obj):
        return _person(obj.created_by)


class WorkOrderListSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    item_sku = serializers.CharField(source='item.sku', read_only=True)
    item_name = serializers.CharField(source='item.name', read_only=True)
    unit = serializers.CharField(source='item.unit', read_only=True)
    item_track_batches = serializers.BooleanField(source='item.track_batches', read_only=True)
    bom_code = serializers.CharField(source='bom.code', read_only=True)
    created_by_name = serializers.SerializerMethodField()
    is_late = serializers.SerializerMethodField()

    class Meta:
        model = WorkOrder
        fields = ('id', 'number', 'status', 'status_label', 'item', 'item_sku', 'item_name', 'unit', 'item_track_batches', 'bom', 'bom_code', 'quantity',
                  'produced_quantity', 'scrapped_quantity', 'planned_start', 'due_date', 'reference', 'is_late', 'created_by_name')

    def get_created_by_name(self, obj):
        return _person(obj.created_by)

    def get_is_late(self, obj):
        from django.utils import timezone
        return bool(obj.status in WorkOrder.OPEN and obj.due_date and obj.due_date < timezone.localdate())


class WorkOrderSerializer(WorkOrderListSerializer):
    lines = serializers.SerializerMethodField()
    events = EventSerializer(many=True, read_only=True)
    source_warehouse_name = serializers.CharField(source='source_warehouse.name', read_only=True)
    target_warehouse_name = serializers.CharField(source='target_warehouse.name', read_only=True)
    unit_cost = serializers.SerializerMethodField()

    class Meta(WorkOrderListSerializer.Meta):
        fields = WorkOrderListSerializer.Meta.fields + (
            'notes', 'source_warehouse', 'source_warehouse_name', 'target_warehouse', 'target_warehouse_name', 'material_cost',
            'absorbed_cost', 'unit_cost', 'completed_at', 'lines', 'events')

    def get_lines(self, obj):
        context = dict(self.context, source_warehouse_id=obj.source_warehouse_id)
        return WorkOrderLineSerializer(obj.lines.all(), many=True, context=context).data

    def get_unit_cost(self, obj):
        return str((obj.absorbed_cost / obj.produced_quantity).quantize(Decimal('0.0001'))) if obj.produced_quantity else None


class WorkOrderInput(serializers.Serializer):
    bom_id = serializers.IntegerField(required=False)
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3, required=False, min_value=0)
    planned_start = serializers.DateField(required=False, allow_null=True)
    due_date = serializers.DateField(required=False, allow_null=True)
    source_warehouse_id = serializers.IntegerField(required=False)
    target_warehouse_id = serializers.IntegerField(required=False)
    reference = serializers.CharField(required=False, allow_blank=True, max_length=100)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)


class IssueLineInput(serializers.Serializer):
    line_id = serializers.IntegerField()
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3, min_value=0)
    batch_number = serializers.CharField(required=False, allow_blank=True, max_length=50)


class IssueInput(serializers.Serializer):
    entry_date = serializers.DateField(required=False)
    lines = IssueLineInput(many=True, required=False, max_length=200)


class OutputInput(serializers.Serializer):
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3, required=False, allow_null=True, min_value=0)
    scrap = serializers.DecimalField(max_digits=14, decimal_places=3, required=False, allow_null=True, min_value=0)
    batch_number = serializers.CharField(required=False, allow_blank=True, max_length=50)
    expiry_date = serializers.DateField(required=False, allow_null=True)
    entry_date = serializers.DateField(required=False)
