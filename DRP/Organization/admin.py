from django.contrib import admin

from .models import *


class OrganizationSettingsInline(admin.StackedInline):
    model = OrganizationSettings
    can_delete = False
    extra = 0


class SubscriptionInline(admin.StackedInline):
    model = Subscription
    can_delete = False
    extra = 0


class OrganizationModuleInline(admin.TabularInline):
    model = OrganizationModule
    extra = 0


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'email', 'user_limit', 'active', 'created_at')
    search_fields = ('name', 'slug', 'email')
    list_filter = ('active', 'created_at')
    inlines = [SubscriptionInline, OrganizationSettingsInline, OrganizationModuleInline]


@admin.register(Branch)
class BranchAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'organization', 'is_head_office', 'active')
    search_fields = ('name', 'code')
    list_filter = ('organization', 'active')


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'organization', 'branch', 'active')
    search_fields = ('name', 'code')
    list_filter = ('organization', 'active')


@admin.register(Module)
class ModuleAdmin(admin.ModelAdmin):
    list_display = ('name', 'key', 'is_core', 'active', 'sort_order')
    list_filter = ('is_core', 'active')
    filter_horizontal = ('requires', 'enhanced_by')


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ('organization', 'plan_name', 'status', 'start_date', 'end_date', 'trial_ends_on')
    list_filter = ('status',)
    search_fields = ('organization__name',)


@admin.register(ModuleSetting)
class ModuleSettingAdmin(admin.ModelAdmin):
    list_display = ('organization', 'module_key', 'key', 'updated_at')
    list_filter = ('organization', 'module_key')


@admin.register(TaxRate)
class TaxRateAdmin(admin.ModelAdmin):
    list_display = ('name', 'rate', 'organization', 'active')
    list_filter = ('organization', 'active')
    search_fields = ('name',)


@admin.register(DocumentSequence)
class DocumentSequenceAdmin(admin.ModelAdmin):
    list_display = ('organization', 'doc_type', 'year', 'last_number')
    list_filter = ('organization', 'doc_type')
    search_fields = ('doc_type',)


@admin.register(NumberingRule)
class NumberingRuleAdmin(admin.ModelAdmin):
    list_display = ('doc_type', 'organization', 'branch', 'prefix', 'suffix', 'separator', 'include_year', 'restart_yearly', 'width')
    list_filter = ('organization', 'doc_type')
    search_fields = ('doc_type', 'prefix')
