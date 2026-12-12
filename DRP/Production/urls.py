from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .views import *

router = DefaultRouter()
router.register(r'boms', BomViewSet, basename='prod-boms-api')
router.register(r'work-orders', WorkOrderViewSet, basename='prod-orders-api')
router.register(r'reports/material-requirements', MaterialRequirementsViewSet, basename='prod-report-materials-api')

urlpatterns = [
    path('', include(router.urls)),
]
