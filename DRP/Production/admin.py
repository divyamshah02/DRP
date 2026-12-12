from django.contrib import admin

from .models import *


class BomLineInline(admin.TabularInline):
    model = BomLine
    extra = 0


class WorkOrderLineInline(admin.TabularInline):
    model = WorkOrderLine
    extra = 0


class WorkOrderEventInline(admin.TabularInline):
    model = WorkOrderEvent
    extra = 0


@admin.register(BillOfMaterials)
class BillOfMaterialsAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'organization', 'item', 'active', 'created_at')
    search_fields = ('code', 'name')
    list_filter = ('organization', 'active')
    inlines = [BomLineInline]


@admin.register(WorkOrder)
class WorkOrderAdmin(admin.ModelAdmin):
    list_display = ('number', 'organization', 'bom', 'item', 'status', 'planned_start', 'created_at')
    search_fields = ('number',)
    list_filter = ('organization', 'status')
    inlines = [WorkOrderLineInline, WorkOrderEventInline]

