from django.contrib import admin

from .models import *


class VendorContactInline(admin.TabularInline):
    model = VendorContact
    extra = 0


@admin.register(Vendor)
class VendorAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'organization', 'email', 'phone', 'active')
    search_fields = ('code', 'name', 'email')
    list_filter = ('organization', 'active')
    inlines = [VendorContactInline]


class _LineInline(admin.TabularInline):
    extra = 0


class RequestLineInline(_LineInline):
    model = PurchaseRequestLine


class QuotationLineInline(_LineInline):
    model = VendorQuotationLine


class OrderLineInline(_LineInline):
    model = PurchaseOrderLine


class ReceiptLineInline(_LineInline):
    model = GoodsReceiptLine


class ReturnLineInline(_LineInline):
    model = PurchaseReturnLine


@admin.register(PurchaseRequest)
class PurchaseRequestAdmin(admin.ModelAdmin):
    list_display = ('number', 'organization', 'status', 'request_date', 'created_by')
    list_filter = ('organization', 'status')
    search_fields = ('number',)
    inlines = [RequestLineInline]


@admin.register(VendorQuotation)
class VendorQuotationAdmin(admin.ModelAdmin):
    list_display = ('number', 'organization', 'vendor', 'status', 'total', 'quotation_date')
    list_filter = ('organization', 'status')
    search_fields = ('number', 'reference')
    inlines = [QuotationLineInline]


@admin.register(PurchaseOrder)
class PurchaseOrderAdmin(admin.ModelAdmin):
    list_display = ('number', 'organization', 'vendor', 'status', 'total', 'order_date')
    list_filter = ('organization', 'status')
    search_fields = ('number', 'reference')
    inlines = [OrderLineInline]


@admin.register(GoodsReceipt)
class GoodsReceiptAdmin(admin.ModelAdmin):
    list_display = ('number', 'organization', 'purchase_order', 'vendor', 'status', 'receipt_date')
    list_filter = ('organization', 'status')
    search_fields = ('number', 'delivery_note')
    inlines = [ReceiptLineInline]


@admin.register(PurchaseReturn)
class PurchaseReturnAdmin(admin.ModelAdmin):
    list_display = ('number', 'organization', 'receipt', 'vendor', 'status', 'return_date')
    list_filter = ('organization', 'status')
    search_fields = ('number',)
    inlines = [ReturnLineInline]
