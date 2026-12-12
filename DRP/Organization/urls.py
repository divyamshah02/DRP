from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .views import *
from .views_numbering import NumberingViewSet

router = DefaultRouter()
router.register(r'settings', OrganizationSettingsViewSet, basename='org-settings-api')
router.register(r'branches', BranchViewSet, basename='branches-api')
router.register(r'departments', DepartmentViewSet, basename='departments-api')
router.register(r'modules', ModuleViewSet, basename='modules-api')
router.register(r'tax-rates', TaxRateViewSet, basename='tax-rates-api')
router.register(r'numbering', NumberingViewSet, basename='numbering-api')

urlpatterns = [
    path('', include(router.urls)),
]
