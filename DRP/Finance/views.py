from datetime import date

from django.db.models import Q, Sum
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action

from AccessControl.services import require_organization
from utils.crud import TenantCrudViewSet
from utils.decorators import authorize, check_authentication, handle_exceptions
from utils.doc_views import DocumentViewSet, first_error
from utils.responses import api_error, api_response

from . import services
from .models import Account, Bill, Journal
from .serializers import (
    AccountSerializer, BillInput, BillListSerializer, BillPaymentInput, BillPaymentSerializer, BillSerializer,
    JournalInput, JournalListSerializer, JournalSerializer,
)


class AccountViewSet(TenantCrudViewSet):
    model = Account
    serializer_class = AccountSerializer
    view_permission = 'finance.account.view'
    manage_permission = 'finance.account.manage'
    search_fields = ('code', 'name')
    ordering_fields = ('code', 'name')
    default_ordering = 'code'
    filter_fields = {'type': 'account_type'}
    not_found_message = 'Account not found.'

    def get_queryset(self, request, organization):
        services.ensure_accounts(organization)
        posted = Q(journal_lines__journal__status__in=Journal.LEDGER)
        return (super().get_queryset(request, organization)
                .annotate(debits=Sum('journal_lines__debit', filter=posted), credits=Sum('journal_lines__credit', filter=posted)))

    def before_deactivate(self, obj):
        from utils.exceptions import ServiceError
        if obj.is_system:
            raise ServiceError('Standard accounts cannot be switched off.')


class JournalViewSet(DocumentViewSet):
    model = Journal
    list_serializer = JournalListSerializer
    detail_serializer = JournalSerializer
    input_serializer = JournalInput
    permission = 'finance.journal'
    date_field = 'journal_date'
    filter_fields = {'status': 'status', 'source': 'source_type'}
    search_fields = ('number', 'memo', 'source_type')
    select_related = ('posted_by',)
    create_service = staticmethod(services.create_journal)
    update_service = staticmethod(services.update_journal)
    not_found_message = 'Journal entry not found.'

    def extra_filters(self, queryset, params):
        if params.get('kind') == 'manual':
            queryset = queryset.filter(source_type='')
        elif params.get('kind') == 'automatic':
            queryset = queryset.exclude(source_type='')
        return queryset

    @action(detail=True, methods=['post'], url_path='post')
    @handle_exceptions
    def post_entry(self, request, pk):
        return self._transition(request, pk, 'finance.journal.post', services.post_draft_journal)

    @action(detail=True, methods=['post'], url_path='cancel')
    @handle_exceptions
    def cancel(self, request, pk):
        return self._transition(request, pk, 'finance.journal.post', services.cancel_journal)


class BillViewSet(DocumentViewSet):
    model = Bill
    list_serializer = BillListSerializer
    detail_serializer = BillSerializer
    input_serializer = BillInput
    permission = 'finance.bill'
    date_field = 'bill_date'
    filter_fields = {'status': 'status'}
    search_fields = ('number', 'supplier', 'reference')
    select_related = ('posted_by',)
    create_service = staticmethod(services.create_bill)
    update_service = staticmethod(services.update_bill)
    not_found_message = 'Bill not found.'

    def extra_filters(self, queryset, params):
        if params.get('overdue') == 'true':
            queryset = queryset.filter(status__in=Bill.OPEN, due_date__lt=timezone.localdate())
        return queryset

    @action(detail=True, methods=['post'], url_path='post')
    @handle_exceptions
    def post_bill(self, request, pk):
        return self._transition(request, pk, 'finance.bill.post', services.post_bill)

    @action(detail=True, methods=['post'], url_path='cancel')
    @handle_exceptions
    def cancel(self, request, pk):
        return self._transition(request, pk, 'finance.bill.post', services.cancel_bill)

    @action(detail=True, methods=['post'], url_path='payments')
    @handle_exceptions
    def payments(self, request, pk):
        denied = authorize(request, 'finance.payment.manage')
        if denied:
            return denied
        bill = self._document(request, pk, 'finance.bill.view')
        serializer = BillPaymentInput(data=request.data)
        if not serializer.is_valid():
            return api_error(first_error(serializer))
        payment = services.record_bill_payment(bill, request.user, dict(serializer.validated_data))
        return api_response(data=BillPaymentSerializer(payment).data, status_code=status.HTTP_201_CREATED)

    @action(detail=True, methods=['delete'], url_path=r'payments/(?P<payment_id>\d+)')
    @handle_exceptions
    def payment(self, request, pk, payment_id):
        denied = authorize(request, 'finance.payment.manage')
        if denied:
            return denied
        bill = self._document(request, pk, 'finance.bill.view')
        services.remove_bill_payment(bill, request.user, int(payment_id))
        return api_response(data={'id': int(payment_id), 'deleted': True})


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------
def _date(value, default):
    if not value:
        return default
    try:
        return date.fromisoformat(value)
    except ValueError:
        from utils.exceptions import ServiceError
        raise ServiceError('Dates must look like 2026-12-31.')


class TrialBalanceViewSet(viewsets.ViewSet):
    @handle_exceptions
    @check_authentication('finance.report.view')
    def list(self, request):
        organization = require_organization(request.user)
        return api_response(data=services.trial_balance(organization, _date(request.query_params.get('as_of'), timezone.localdate())))


class IncomeStatementViewSet(viewsets.ViewSet):
    @handle_exceptions
    @check_authentication('finance.report.view')
    def list(self, request):
        organization = require_organization(request.user)
        today = timezone.localdate()
        start = _date(request.query_params.get('date_from'), today.replace(month=1, day=1))
        end = _date(request.query_params.get('date_to'), today)
        return api_response(data=services.income_statement(organization, start, end))


class BalanceSheetViewSet(viewsets.ViewSet):
    @handle_exceptions
    @check_authentication('finance.report.view')
    def list(self, request):
        organization = require_organization(request.user)
        return api_response(data=services.balance_sheet(organization, _date(request.query_params.get('as_of'), timezone.localdate())))


class LedgerViewSet(viewsets.ViewSet):
    """Every line posted to one account, with a running balance."""

    @handle_exceptions
    @check_authentication('finance.report.view')
    def list(self, request):
        organization = require_organization(request.user)
        params = request.query_params
        account = Account.objects.filter(organization=organization, pk=params.get('account') or 0).first()
        if account is None:
            return api_error('Choose an account.', status.HTTP_404_NOT_FOUND)
        return api_response(data=services.account_ledger(
            organization, account, _date(params.get('date_from'), None), _date(params.get('date_to'), None)))
