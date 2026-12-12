from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .views import *

router = DefaultRouter()
router.register(r'accounts', AccountViewSet, basename='fin-accounts-api')
router.register(r'journals', JournalViewSet, basename='fin-journals-api')
router.register(r'bills', BillViewSet, basename='fin-bills-api')
router.register(r'reports/trial-balance', TrialBalanceViewSet, basename='fin-report-trial-api')
router.register(r'reports/income-statement', IncomeStatementViewSet, basename='fin-report-income-api')
router.register(r'reports/balance-sheet', BalanceSheetViewSet, basename='fin-report-balance-api')
router.register(r'reports/ledger', LedgerViewSet, basename='fin-report-ledger-api')

urlpatterns = [
    path('', include(router.urls)),
]
