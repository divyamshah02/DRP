from django.contrib import admin

from .models import *


@admin.register(Permission)
class PermissionAdmin(admin.ModelAdmin):
    list_display = ('code', 'label', 'module_key', 'group', 'scopable')
    search_fields = ('code', 'label')
    list_filter = ('module_key', 'group')


class RolePermissionInline(admin.TabularInline):
    model = RolePermission
    extra = 0


@admin.register(Role)
class RoleAdmin(admin.ModelAdmin):
    list_display = ('name', 'organization', 'is_system', 'active', 'created_at')
    search_fields = ('name',)
    list_filter = ('organization', 'is_system', 'active')
    inlines = [RolePermissionInline]


@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ('user', 'organization', 'designation', 'department', 'reports_to', 'all_branches', 'active')
    search_fields = ('user__email', 'user__first_name', 'user__last_name', 'employee_code')
    list_filter = ('organization', 'active', 'all_branches')
    filter_horizontal = ('branches', 'roles')
    autocomplete_fields = ('user',)
    raw_id_fields = ('reports_to',)
