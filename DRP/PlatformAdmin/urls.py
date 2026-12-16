from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .views import *

router = DefaultRouter()
router.register(r'organizations', PlatformOrganizationViewSet, basename='platform-organizations-api')
router.register(r'modules', PlatformModuleViewSet, basename='platform-modules-api')
router.register(r'summary', PlatformSummaryViewSet, basename='platform-summary-api')
router.register(r'pricing', PlatformPricingViewSet, basename='platform-pricing-api')

urlpatterns = [
    path('', include(router.urls)),
]
