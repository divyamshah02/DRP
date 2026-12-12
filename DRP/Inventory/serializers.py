from rest_framework import serializers

from .models import (
    BatchBalance, Category, Item, StockEntry, StockEntryLine, StockMovement, Warehouse,
)


class _UniqueInOrganization:
    """Helper for fields that must be unique inside the organization."""

    def _check_unique(self, model, field, value, message):
        clash = model.objects.filter(organization=self.context['organization'], **{f'{field}__iexact': value})
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError(message)
        return value


class CategorySerializer(_UniqueInOrganization, serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ('id', 'name', 'description', 'active')
        read_only_fields = ('id',)

    def validate_name(self, value):
        return self._check_unique(Category, 'name', value.strip(), 'A category with this name already exists.')


class ItemSerializer(_UniqueInOrganization, serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name', read_only=True, default=None)

    class Meta:
        model = Item
        fields = ('id', 'sku', 'name', 'description', 'category', 'category_name', 'unit', 'track_batches',
                  'sale_price', 'reorder_level', 'active')
        read_only_fields = ('id',)

    def validate_sku(self, value):
        return self._check_unique(Item, 'sku', value.strip().upper(), 'An item with this SKU already exists.')

    def validate_category(self, value):
        if value is not None and value.organization_id != self.context['organization'].pk:
            raise serializers.ValidationError('Category not found.')
        return value

    def validate_sale_price(self, value):
        if value < 0:
            raise serializers.ValidationError('The selling price cannot be negative.')
        return value

    def validate_reorder_level(self, value):
        if value < 0:
            raise serializers.ValidationError('The reorder level cannot be negative.')
        return value

    def validate(self, attrs):
        if self.instance and 'track_batches' in attrs and attrs['track_batches'] != self.instance.track_batches:
            if self.instance.movements.exists():
                raise serializers.ValidationError('Batch tracking cannot change once the item has stock history.')
        return attrs


class WarehouseSerializer(_UniqueInOrganization, serializers.ModelSerializer):
    branch_name = serializers.CharField(source='branch.name', read_only=True, default=None)

    class Meta:
        model = Warehouse
        fields = ('id', 'name', 'code', 'branch', 'branch_name', 'address', 'active')
        read_only_fields = ('id',)

    def validate_code(self, value):
        return self._check_unique(Warehouse, 'code', value.strip().upper(), 'A warehouse with this code already exists.')

    def validate_branch(self, value):
        if value is not None and value.organization_id != self.context['organization'].pk:
            raise serializers.ValidationError('Branch not found.')
        return value


class StockEntryLineSerializer(serializers.ModelSerializer):
    item_sku = serializers.CharField(source='item.sku', read_only=True)
    item_name = serializers.CharField(source='item.name', read_only=True)
    unit = serializers.CharField(source='item.unit', read_only=True)
    track_batches = serializers.BooleanField(source='item.track_batches', read_only=True)

    class Meta:
        model = StockEntryLine
        fields = ('id', 'item', 'item_sku', 'item_name', 'unit', 'track_batches', 'quantity', 'unit_cost',
                  'batch_number', 'expiry_date', 'remarks')


class StockEntryListSerializer(serializers.ModelSerializer):
    entry_type_label = serializers.CharField(source='get_entry_type_display', read_only=True)
    from_warehouse_name = serializers.CharField(source='from_warehouse.name', read_only=True, default=None)
    to_warehouse_name = serializers.CharField(source='to_warehouse.name', read_only=True, default=None)
    created_by_name = serializers.SerializerMethodField()
    line_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = StockEntry
        fields = ('id', 'number', 'entry_type', 'entry_type_label', 'entry_date', 'status', 'reference',
                  'from_warehouse', 'from_warehouse_name', 'to_warehouse', 'to_warehouse_name',
                  'created_by', 'created_by_name', 'line_count')

    def get_created_by_name(self, obj):
        return obj.created_by.get_full_name() or obj.created_by.email


class StockEntrySerializer(StockEntryListSerializer):
    lines = StockEntryLineSerializer(many=True, read_only=True)
    posted_by_name = serializers.SerializerMethodField()

    class Meta(StockEntryListSerializer.Meta):
        fields = StockEntryListSerializer.Meta.fields + (
            'reason', 'remarks', 'source_type', 'source_id', 'posted_at', 'posted_by_name', 'cancelled_at', 'lines')

    def get_posted_by_name(self, obj):
        return (obj.posted_by.get_full_name() or obj.posted_by.email) if obj.posted_by_id else None


class StockEntryLineInputSerializer(serializers.Serializer):
    item_id = serializers.IntegerField()
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3)
    unit_cost = serializers.DecimalField(max_digits=14, decimal_places=4, required=False, min_value=0)
    batch_number = serializers.CharField(required=False, allow_blank=True, max_length=50)
    expiry_date = serializers.DateField(required=False, allow_null=True)
    remarks = serializers.CharField(required=False, allow_blank=True, max_length=255)


class StockEntryInputSerializer(serializers.Serializer):
    """Shape of the request only. Warehouses, items and batches are checked in Inventory.services."""

    entry_type = serializers.ChoiceField(choices=[key for key, _ in StockEntry.TYPE_CHOICES], required=False)
    entry_date = serializers.DateField(required=False)
    from_warehouse_id = serializers.IntegerField(required=False, allow_null=True)
    to_warehouse_id = serializers.IntegerField(required=False, allow_null=True)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=100)
    reference = serializers.CharField(required=False, allow_blank=True, max_length=100)
    remarks = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    lines = StockEntryLineInputSerializer(many=True, required=False, max_length=200)


class StockMovementSerializer(serializers.ModelSerializer):
    entry_number = serializers.CharField(source='entry.number', read_only=True)
    item_sku = serializers.CharField(source='item.sku', read_only=True)
    item_name = serializers.CharField(source='item.name', read_only=True)
    unit = serializers.CharField(source='item.unit', read_only=True)
    warehouse_name = serializers.CharField(source='warehouse.name', read_only=True)
    batch_number = serializers.CharField(source='batch.batch_number', read_only=True, default='')
    movement_type_label = serializers.CharField(source='get_movement_type_display', read_only=True)
    value = serializers.DecimalField(max_digits=18, decimal_places=2, read_only=True)

    class Meta:
        model = StockMovement
        fields = ('id', 'movement_date', 'entry', 'entry_number', 'movement_type', 'movement_type_label',
                  'item', 'item_sku', 'item_name', 'unit', 'warehouse', 'warehouse_name', 'batch_number',
                  'quantity', 'unit_cost', 'value', 'reversal_of')


class BatchBalanceSerializer(serializers.ModelSerializer):
    batch_number = serializers.CharField(source='batch.batch_number', read_only=True)
    expiry_date = serializers.DateField(source='batch.expiry_date', read_only=True)
    warehouse_name = serializers.CharField(source='warehouse.name', read_only=True)

    class Meta:
        model = BatchBalance
        fields = ('id', 'item', 'warehouse', 'warehouse_name', 'batch', 'batch_number', 'expiry_date', 'quantity')
