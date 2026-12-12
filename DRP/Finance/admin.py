from django.contrib import admin

from .models import *


class JournalLineInline(admin.TabularInline):
    model = JournalLine
    extra = 0


class BillLineInline(admin.TabularInline):
    model = BillLine
    extra = 0


class BillPaymentInline(admin.TabularInline):
    model = BillPayment
    extra = 0


@admin.register(Account)
class AccountAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'organization', 'account_type', 'active', 'created_at')
    search_fields = ('code', 'name')
    list_filter = ('organization', 'active', 'account_type')


@admin.register(Journal)
class JournalAdmin(admin.ModelAdmin):
    list_display = ('number', 'organization', 'status', 'journal_date', 'created_at')
    search_fields = ('number',)
    list_filter = ('organization', 'status')
    inlines = [JournalLineInline]


@admin.register(Bill)
class BillAdmin(admin.ModelAdmin):
    list_display = ('number', 'organization', 'status', 'bill_date', 'created_at')
    search_fields = ('number',)
    list_filter = ('organization', 'status')
    inlines = [BillLineInline, BillPaymentInline]

