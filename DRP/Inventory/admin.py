from django.contrib import admin

from .models import *


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'organization', 'active')
    search_fields = ('name',)
    list_filter = ('organization', 'active')


@admin.register(Item)
class ItemAdmin(admin.ModelAdmin):
    list_display = ('sku', 'name', 'organization', 'category', 'unit', 'track_batches', 'reorder_level', 'active')
    search_fields = ('sku', 'name')
    list_filter = ('organization', 'active', 'track_batches')


@admin.register(Warehouse)
class WarehouseAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'organization', 'branch', 'active')
    search_fields = ('name', 'code')
    list_filter = ('organization', 'active')


@admin.register(Batch)
class BatchAdmin(admin.ModelAdmin):
    list_display = ('batch_number', 'item', 'organization', 'expiry_date')
    search_fields = ('batch_number', 'item__sku')
    list_filter = ('organization',)


class StockEntryLineInline(admin.TabularInline):
    model = StockEntryLine
    extra = 0


@admin.register(StockEntry)
class StockEntryAdmin(admin.ModelAdmin):
    list_display = ('number', 'entry_type', 'entry_date', 'status', 'organization', 'created_by')
    search_fields = ('number', 'reference')
    list_filter = ('organization', 'entry_type', 'status')
    inlines = [StockEntryLineInline]


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    """The ledger is read-only: stock changes by posting entries."""
    list_display = ('movement_date', 'entry', 'item', 'warehouse', 'movement_type', 'quantity', 'unit_cost')
    search_fields = ('entry__number', 'item__sku')
    list_filter = ('organization', 'movement_type')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(StockBalance)
class StockBalanceAdmin(admin.ModelAdmin):
    list_display = ('item', 'warehouse', 'organization', 'quantity', 'avg_cost')
    search_fields = ('item__sku', 'item__name')
    list_filter = ('organization', 'warehouse')
    readonly_fields = ('item', 'warehouse', 'organization', 'quantity', 'avg_cost')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(BatchBalance)
class BatchBalanceAdmin(admin.ModelAdmin):
    list_display = ('item', 'warehouse', 'batch', 'quantity', 'organization')
    list_filter = ('organization', 'warehouse')
    readonly_fields = ('item', 'warehouse', 'batch', 'organization', 'quantity')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
