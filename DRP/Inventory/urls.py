from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .views import *

router = DefaultRouter()
router.register(r'categories', CategoryViewSet, basename='inv-categories-api')
router.register(r'items', ItemViewSet, basename='inv-items-api')
router.register(r'warehouses', WarehouseViewSet, basename='inv-warehouses-api')
router.register(r'entries', StockEntryViewSet, basename='inv-entries-api')
router.register(r'stock', StockViewSet, basename='inv-stock-api')
router.register(r'ledger', StockLedgerViewSet, basename='inv-ledger-api')
router.register(r'batches', BatchViewSet, basename='inv-batches-api')

urlpatterns = [
    path('', include(router.urls)),
]
