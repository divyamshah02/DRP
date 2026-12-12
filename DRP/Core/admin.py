from django.contrib import admin

from .models import *


class ApprovalFlowStepInline(admin.TabularInline):
    model = ApprovalFlowStep
    extra = 0


class ApprovalStepInline(admin.TabularInline):
    model = ApprovalStep
    extra = 0


class FileVersionInline(admin.TabularInline):
    model = FileVersion
    extra = 0


@admin.register(AuditEntry)
class AuditEntryAdmin(admin.ModelAdmin):
    list_display = ('organization', 'user', 'action', 'model_label', 'created_at')
    search_fields = ('summary', 'object_repr', 'user_label')
    list_filter = ('organization', 'action')
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('title', 'organization', 'user', 'level', 'kind', 'created_at')
    search_fields = ('title',)
    list_filter = ('organization', 'level', 'kind')


@admin.register(ApprovalFlow)
class ApprovalFlowAdmin(admin.ModelAdmin):
    list_display = ('name', 'organization', 'doc_type', 'active', 'created_at')
    search_fields = ('name',)
    list_filter = ('organization', 'active', 'doc_type')
    inlines = [ApprovalFlowStepInline]


@admin.register(ApprovalRequest)
class ApprovalRequestAdmin(admin.ModelAdmin):
    list_display = ('organization', 'status', 'doc_type', 'created_at')
    search_fields = ('doc_number',)
    list_filter = ('organization', 'status', 'doc_type')
    inlines = [ApprovalStepInline]


@admin.register(StoredFile)
class StoredFileAdmin(admin.ModelAdmin):
    list_display = ('title', 'organization', 'created_at')
    search_fields = ('title',)
    list_filter = ('organization',)
    inlines = [FileVersionInline]



class TaskAssigneeInline(admin.TabularInline):
    model = TaskAssignee
    extra = 0


class TaskLinkInline(admin.TabularInline):
    model = TaskLink
    extra = 0


class TaskCommentInline(admin.TabularInline):
    model = TaskComment
    extra = 0


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ('number', 'title', 'organization', 'priority', 'status', 'due_date', 'created_by')
    search_fields = ('number', 'title')
    list_filter = ('organization', 'status', 'priority')
    inlines = [TaskAssigneeInline, TaskLinkInline, TaskCommentInline]


@admin.register(ImportJob)
class ImportJobAdmin(admin.ModelAdmin):
    list_display = ('kind', 'original_name', 'organization', 'status', 'total_rows', 'ready_rows', 'imported_rows', 'created_at')
    list_filter = ('organization', 'kind', 'status')
    search_fields = ('original_name',)
