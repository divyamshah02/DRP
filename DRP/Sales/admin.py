from django.contrib import admin

from .models import *


class CustomerContactInline(admin.TabularInline):
    model = CustomerContact
    extra = 0


class SalesQuotationLineInline(admin.TabularInline):
    model = SalesQuotationLine
    extra = 0


class SalesOrderLineInline(admin.TabularInline):
    model = SalesOrderLine
    extra = 0


class DeliveryLineInline(admin.TabularInline):
    model = DeliveryLine
    extra = 0


class SalesReturnLineInline(admin.TabularInline):
    model = SalesReturnLine
    extra = 0


class SalesInvoiceLineInline(admin.TabularInline):
    model = SalesInvoiceLine
    extra = 0


class InvoicePaymentInline(admin.TabularInline):
    model = InvoicePayment
    extra = 0


class CreditNoteLineInline(admin.TabularInline):
    model = CreditNoteLine
    extra = 0


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'organization', 'active', 'created_at')
    search_fields = ('code', 'name', 'email')
    list_filter = ('organization', 'active')
    inlines = [CustomerContactInline]


@admin.register(SalesQuotation)
class SalesQuotationAdmin(admin.ModelAdmin):
    list_display = ('number', 'organization', 'customer', 'status', 'quotation_date', 'created_at')
    search_fields = ('number',)
    list_filter = ('organization', 'status')
    inlines = [SalesQuotationLineInline]


@admin.register(SalesOrder)
class SalesOrderAdmin(admin.ModelAdmin):
    list_display = ('number', 'organization', 'customer', 'warehouse', 'status', 'order_date', 'created_at')
    search_fields = ('number',)
    list_filter = ('organization', 'status')
    inlines = [SalesOrderLineInline]


@admin.register(Delivery)
class DeliveryAdmin(admin.ModelAdmin):
    list_display = ('number', 'organization', 'customer', 'warehouse', 'status', 'delivery_date', 'created_at')
    search_fields = ('number',)
    list_filter = ('organization', 'status')
    inlines = [DeliveryLineInline]


@admin.register(SalesReturn)
class SalesReturnAdmin(admin.ModelAdmin):
    list_display = ('number', 'organization', 'customer', 'status', 'return_date', 'created_at')
    search_fields = ('number',)
    list_filter = ('organization', 'status')
    inlines = [SalesReturnLineInline]


@admin.register(SalesInvoice)
class SalesInvoiceAdmin(admin.ModelAdmin):
    list_display = ('number', 'organization', 'customer', 'status', 'invoice_date', 'created_at')
    search_fields = ('number',)
    list_filter = ('organization', 'status')
    inlines = [SalesInvoiceLineInline, InvoicePaymentInline]


@admin.register(CreditNote)
class CreditNoteAdmin(admin.ModelAdmin):
    list_display = ('number', 'organization', 'customer', 'status', 'credit_date', 'created_at')
    search_fields = ('number',)
    list_filter = ('organization', 'status')
    inlines = [CreditNoteLineInline]

