from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .views import *

router = DefaultRouter()
router.register(r'customers', CustomerViewSet, basename='sales-customers-api')
router.register(r'quotations', SalesQuotationViewSet, basename='sales-quotations-api')
router.register(r'orders', SalesOrderViewSet, basename='sales-orders-api')
router.register(r'deliveries', DeliveryViewSet, basename='sales-deliveries-api')
router.register(r'returns', SalesReturnViewSet, basename='sales-returns-api')
router.register(r'credit-notes', CreditNoteViewSet, basename='sales-creditnotes-api')
router.register(r'invoices', SalesInvoiceViewSet, basename='sales-invoices-api')
router.register(r'reports/by-customer', SalesByCustomerViewSet, basename='sales-report-customers-api')
router.register(r'reports/receivables', ReceivablesViewSet, basename='sales-report-receivables-api')
router.register(r'reports/pending-deliveries', PendingDeliveriesViewSet, basename='sales-report-pending-api')

urlpatterns = [
    path('', include(router.urls)),
]
