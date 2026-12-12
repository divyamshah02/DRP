from django.contrib import admin

from .models import *


class EmployeeComponentInline(admin.TabularInline):
    model = EmployeeComponent
    extra = 0


class EmergencyContactInline(admin.TabularInline):
    model = EmergencyContact
    extra = 0


class PayrollLineInline(admin.TabularInline):
    model = PayrollLine
    extra = 0


class AssetMovementInline(admin.TabularInline):
    model = AssetMovement
    extra = 0


@admin.register(LeaveType)
class LeaveTypeAdmin(admin.ModelAdmin):
    list_display = ('name', 'organization', 'active', 'created_at')
    search_fields = ('name',)
    list_filter = ('organization', 'active')


@admin.register(Holiday)
class HolidayAdmin(admin.ModelAdmin):
    list_display = ('name', 'organization', 'active', 'holiday_date', 'created_at')
    search_fields = ('name',)
    list_filter = ('organization', 'active')


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ('code', 'organization', 'user', 'department', 'branch', 'active', 'hire_date', 'created_at')
    search_fields = ('code', 'first_name', 'last_name', 'email')
    list_filter = ('organization', 'active')
    inlines = [EmployeeComponentInline, EmergencyContactInline]


@admin.register(LeaveRequest)
class LeaveRequestAdmin(admin.ModelAdmin):
    list_display = ('number', 'organization', 'employee', 'status', 'start_date', 'created_at')
    search_fields = ('number',)
    list_filter = ('organization', 'status')


@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = ('organization', 'employee', 'status', 'work_date', 'created_at')
    list_filter = ('organization', 'status')


@admin.register(PayrollRun)
class PayrollRunAdmin(admin.ModelAdmin):
    list_display = ('number', 'organization', 'status', 'period_start', 'created_at')
    search_fields = ('number',)
    list_filter = ('organization', 'status')
    inlines = [PayrollLineInline]


@admin.register(HRSettings)
class HRSettingsAdmin(admin.ModelAdmin):
    list_display = ('organization', 'created_at')
    list_filter = ('organization',)


@admin.register(SalaryComponent)
class SalaryComponentAdmin(admin.ModelAdmin):
    list_display = ('name', 'organization', 'kind', 'active', 'created_at')
    search_fields = ('name',)
    list_filter = ('organization', 'active', 'kind')


@admin.register(IdentityType)
class IdentityTypeAdmin(admin.ModelAdmin):
    list_display = ('name', 'organization', 'active', 'created_at')
    search_fields = ('name',)
    list_filter = ('organization', 'active')


@admin.register(EmployeeDocument)
class EmployeeDocumentAdmin(admin.ModelAdmin):
    list_display = ('number', 'title', 'organization', 'employee', 'kind', 'expiry_date', 'created_at')
    search_fields = ('number', 'title')
    list_filter = ('organization', 'kind')


@admin.register(AssetCategory)
class AssetCategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'organization', 'active', 'created_at')
    search_fields = ('name',)
    list_filter = ('organization', 'active')


@admin.register(Asset)
class AssetAdmin(admin.ModelAdmin):
    list_display = ('number', 'name', 'organization', 'status', 'purchase_date', 'created_at')
    search_fields = ('number', 'name')
    list_filter = ('organization', 'status')
    inlines = [AssetMovementInline]



@admin.register(PayrollItem)
class PayrollItemAdmin(admin.ModelAdmin):
    list_display = ('name', 'kind', 'amount', 'line')
    list_filter = ('kind',)
    search_fields = ('name',)
