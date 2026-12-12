from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .views import *

router = DefaultRouter()
router.register(r'vendors', VendorViewSet, basename='proc-vendors-api')
router.register(r'requests', PurchaseRequestViewSet, basename='proc-requests-api')
router.register(r'quotations', VendorQuotationViewSet, basename='proc-quotations-api')
router.register(r'orders', PurchaseOrderViewSet, basename='proc-orders-api')
router.register(r'receipts', GoodsReceiptViewSet, basename='proc-receipts-api')
router.register(r'returns', PurchaseReturnViewSet, basename='proc-returns-api')
router.register(r'reports/by-vendor', PurchaseByVendorViewSet, basename='proc-report-vendors-api')
router.register(r'reports/pending-deliveries', PendingDeliveriesViewSet, basename='proc-report-pending-api')

urlpatterns = [
    path('', include(router.urls)),
]
