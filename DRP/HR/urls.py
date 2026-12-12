from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .views import *

router = DefaultRouter()
router.register(r'employees', EmployeeViewSet, basename='hr-employees-api')
router.register(r'leave-types', LeaveTypeViewSet, basename='hr-leave-types-api')
router.register(r'holidays', HolidayViewSet, basename='hr-holidays-api')
router.register(r'leave', LeaveViewSet, basename='hr-leave-api')
router.register(r'attendance', AttendanceViewSet, basename='hr-attendance-api')
router.register(r'payroll', PayrollViewSet, basename='hr-payroll-api')
router.register(r'components', SalaryComponentViewSet, basename='hr-components-api')
router.register(r'identity-types', IdentityTypeViewSet, basename='hr-identity-types-api')
router.register(r'asset-categories', AssetCategoryViewSet, basename='hr-asset-categories-api')
router.register(r'assets', AssetViewSet, basename='hr-assets-api')
router.register(r'asset-movements', AssetMovementViewSet, basename='hr-asset-movements-api')
router.register(r'documents', EmployeeDocumentViewSet, basename='hr-documents-api')
router.register(r'settings', HRSettingsViewSet, basename='hr-settings-api')

urlpatterns = [
    path('', include(router.urls)),
]
