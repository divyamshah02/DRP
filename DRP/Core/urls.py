from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views_print import PrintViewSet
from .views_tasks import TaskViewSet
from .views_data import ExportViewSet, ImportViewSet
from .views import ApprovalViewSet, AuditViewSet, FileViewSet, NotificationViewSet, ReportViewSet, WorkflowViewSet

router = DefaultRouter()
router.register(r'audit', AuditViewSet, basename='core-audit-api')
router.register(r'notifications', NotificationViewSet, basename='core-notifications-api')
router.register(r'approvals', ApprovalViewSet, basename='core-approvals-api')
router.register(r'workflows', WorkflowViewSet, basename='core-workflows-api')
router.register(r'files', FileViewSet, basename='core-files-api')
router.register(r'reports', ReportViewSet, basename='core-reports-api')
router.register(r'tasks', TaskViewSet, basename='core-tasks-api')
router.register(r'exports', ExportViewSet, basename='core-exports-api')
router.register(r'imports', ImportViewSet, basename='core-imports-api')

urlpatterns = [
    path('print/<str:doc_type>/<int:pk>/pdf/', PrintViewSet.as_view({'get': 'pdf'}), name='core-print-pdf'),
    path('', include(router.urls)),
]
