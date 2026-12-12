"""Business rules for the books. Views only validate the shape of a request and call these
functions; every rule that protects the ledger lives here.

  Journal : draft -> posted -> reversed        (entries from other modules are posted at once;
                                                they are undone by cancelling the source document)
  Bill    : draft -> posted -> partially_paid -> paid     (or cancelled while unpaid)

The ledger is double entry: every journal's debits equal its credits. Nothing is ever edited
once posted; a mistake is corrected by a reversing entry.
"""
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from Organization.numbering import next_number
from utils import approvals
from utils.doc_services import ZERO, money as _money, require_status as _require_status, set_fields as _set_fields
from utils.exceptions import ServiceError

from .models import Account, Bill, BillLine, BillPayment, Journal, JournalLine

DEFAULT_ACCOUNTS = [
    ('1000', 'Cash', Account.ASSET), ('1010', 'Bank', Account.ASSET), ('1100', 'Accounts receivable', Account.ASSET),
    ('1200', 'Inventory', Account.ASSET), ('1210', 'Work in progress', Account.ASSET),
    ('1300', 'Input tax recoverable', Account.ASSET),
    ('2000', 'Accounts payable', Account.LIABILITY), ('2100', 'Goods received not invoiced', Account.LIABILITY),
    ('2200', 'Salaries payable', Account.LIABILITY), ('2210', 'Payroll deductions payable', Account.LIABILITY),
    ('2300', 'Sales tax payable', Account.LIABILITY),
    ('3000', "Owner's equity", Account.EQUITY), ('3100', 'Retained earnings', Account.EQUITY),
    ('4000', 'Sales revenue', Account.INCOME), ('4100', 'Sales returns and allowances', Account.INCOME),
    ('4900', 'Other income', Account.INCOME),
    ('5000', 'Cost of goods sold', Account.EXPENSE), ('6000', 'General expenses', Account.EXPENSE),
    ('6100', 'Salaries and wages', Account.EXPENSE), ('6200', 'Rent and utilities', Account.EXPENSE),
    ('6300', 'Office supplies', Account.EXPENSE), ('6400', 'Travel and transport', Account.EXPENSE),
    ('6900', 'Bank charges', Account.EXPENSE),
]
CASH, BANK, RECEIVABLE, INVENTORY, WIP, INPUT_TAX = '1000', '1010', '1100', '1200', '1210', '1300'
PAYABLE, GRNI, SALARIES_PAYABLE, DEDUCTIONS_PAYABLE, SALES_TAX = '2000', '2100', '2200', '2210', '2300'
RETAINED = '3100'
REVENUE, RETURNS, COGS, SALARIES = '4000', '4100', '5000', '6100'


# ---------------------------------------------------------------------------
# Chart of accounts
# ---------------------------------------------------------------------------
def ensure_accounts(organization):
    """Creates any of the standard accounts the organization does not have yet. Safe to repeat."""
    existing = set(Account.objects.filter(organization=organization).values_list('code', flat=True))
    missing = [Account(organization=organization, code=code, name=name, account_type=kind, is_system=True)
               for code, name, kind in DEFAULT_ACCOUNTS if code not in existing]
    if missing:
        Account.objects.bulk_create(missing)


def get_account(organization, code):
    account = Account.objects.filter(organization=organization, code=code).first()
    if account is None:
        ensure_accounts(organization)
        account = Account.objects.get(organization=organization, code=code)
    return account


def payment_account(organization, method):
    """Cash payments hit the cash account; everything else goes through the bank."""
    return get_account(organization, CASH if method == 'cash' else BANK)


def _active_account(organization, account_id, *, label='Account'):
    account = Account.objects.filter(organization=organization, pk=account_id, active=True).first()
    if account is None:
        raise ServiceError(f'{label} not found.', 404)
    return account


# ---------------------------------------------------------------------------
# Journal entries
# ---------------------------------------------------------------------------
def _clean_journal_lines(organization, lines):
    cleaned = []
    for number, line in enumerate(lines or [], 1):
        account = line.get('account')
        if not isinstance(account, Account):
            account = (get_account(organization, account) if isinstance(account, str)
                       else _active_account(organization, line.get('account_id'), label=f'Line {number}: account'))
        if account.organization_id != organization.pk:
            raise ServiceError(f'Line {number}: account not found.', 404)
        debit, credit = _money(line.get('debit') or 0), _money(line.get('credit') or 0)
        if debit < 0 or credit < 0:
            raise ServiceError(f'Line {number}: amounts cannot be negative.')
        if debit and credit:
            raise ServiceError(f'Line {number}: enter either a debit or a credit, not both.')
        if not debit and not credit:
            continue
        cleaned.append({'account': account, 'debit': debit, 'credit': credit, 'memo': (line.get('memo') or '')[:255]})
    if len(cleaned) < 2:
        raise ServiceError('A journal entry needs at least two lines with an amount.')
    debits = sum((l['debit'] for l in cleaned), ZERO)
    credits = sum((l['credit'] for l in cleaned), ZERO)
    if debits != credits:
        raise ServiceError(f'The entry does not balance: debits {debits} and credits {credits}.')
    return cleaned, debits


def _store_journal_lines(journal, lines):
    journal.lines.all().delete()
    JournalLine.objects.bulk_create([JournalLine(journal=journal, **line) for line in lines])


@transaction.atomic
def post_journal(organization, user, *, date, memo, lines, source_type='', source_id=None, reversal_of=None):
    """Writes a balanced entry straight into the books. Used by the other modules' event handlers."""
    ensure_accounts(organization)
    cleaned, total = _clean_journal_lines(organization, lines)
    journal = Journal.objects.create(
        organization=organization, number=next_number(organization, 'finance.journal', 'JV', date),
        status=Journal.POSTED, created_by=user, journal_date=date, memo=memo[:255], source_type=source_type,
        source_id=source_id, reversal_of=reversal_of, total=total, posted_by=user, posted_at=timezone.now())
    _store_journal_lines(journal, cleaned)
    return journal


@transaction.atomic
def reverse_journal(journal, user, *, date=None, memo=None):
    journal = Journal.objects.select_for_update().get(pk=journal.pk)
    _require_status(journal, (Journal.POSTED,), 'reversed')
    reversal = post_journal(
        journal.organization, user, date=date or timezone.localdate(), memo=memo or f'Reversal of {journal.number}',
        lines=[{'account': l.account, 'debit': l.credit, 'credit': l.debit, 'memo': l.memo} for l in journal.lines.select_related('account')],
        source_type=journal.source_type, source_id=journal.source_id, reversal_of=journal)
    journal.status = Journal.REVERSED
    journal.save(update_fields=['status', 'updated_at'])
    return reversal


def void_source(organization, user, source_type, source_id):
    """Undoes every entry a document created, when that document is cancelled."""
    for journal in Journal.objects.select_for_update().filter(
            organization=organization, source_type=source_type, source_id=source_id,
            status=Journal.POSTED, reversal_of__isnull=True):
        reverse_journal(journal, user, memo=f'Reversal of {journal.number} ({journal.memo})')


def has_entry(organization, source_type, source_id):
    return Journal.objects.filter(organization=organization, source_type=source_type, source_id=source_id,
                                  reversal_of__isnull=True).exists()


@transaction.atomic
def create_journal(organization, user, data):
    cleaned, total = _clean_journal_lines(organization, data.get('lines'))
    date = data.get('journal_date') or timezone.localdate()
    journal = Journal.objects.create(
        organization=organization, number=next_number(organization, 'finance.journal', 'JV', date),
        status=Journal.DRAFT, created_by=user, journal_date=date, memo=data.get('memo', ''), notes=data.get('notes', ''),
        total=total)
    _store_journal_lines(journal, cleaned)
    return journal


@transaction.atomic
def update_journal(journal, user, data):
    journal = Journal.objects.select_for_update().get(pk=journal.pk)
    _require_status(journal, (Journal.DRAFT,), 'edited')
    _set_fields(journal, data, ('journal_date', 'memo', 'notes'))
    if 'lines' in data:
        cleaned, total = _clean_journal_lines(journal.organization, data['lines'])
        journal.total = total
        _store_journal_lines(journal, cleaned)
    journal.save()
    return journal


@transaction.atomic
def post_draft_journal(journal, user):
    journal = Journal.objects.select_for_update().get(pk=journal.pk)
    _require_status(journal, (Journal.DRAFT,), 'posted')
    journal.status, journal.posted_by, journal.posted_at = Journal.POSTED, user, timezone.now()
    journal.save()
    return journal


@transaction.atomic
def cancel_journal(journal, user):
    """Discards a draft, or reverses a posted manual entry."""
    journal = Journal.objects.select_for_update().get(pk=journal.pk)
    _require_status(journal, (Journal.DRAFT, Journal.POSTED), 'cancelled')
    if journal.status == Journal.DRAFT:
        journal.status = Journal.CANCELLED
        journal.save(update_fields=['status', 'updated_at'])
        return journal
    if journal.source_type or journal.reversal_of_id:
        raise ServiceError('This entry was created automatically. Cancel the document it came from instead.')
    reverse_journal(journal, user)
    journal.refresh_from_db()
    return journal


# ---------------------------------------------------------------------------
# Bills and payments
# ---------------------------------------------------------------------------
def _clean_bill_lines(organization, lines):
    if not lines:
        raise ServiceError('Add at least one line.')
    cleaned = []
    for number, line in enumerate(lines, 1):
        account = _active_account(organization, line.get('account_id'), label=f'Line {number}: account')
        if account.code == PAYABLE:
            raise ServiceError(f'Line {number}: choose the account the cost belongs to, not accounts payable.')
        description = (line.get('description') or '').strip()
        if not description:
            raise ServiceError(f'Line {number}: enter a description.')
        amount, tax = _money(line.get('amount') or 0), _money(line.get('tax_amount') or 0)
        if amount <= 0:
            raise ServiceError(f'Line {number}: the amount must be more than zero.')
        if tax < 0:
            raise ServiceError(f'Line {number}: the tax cannot be negative.')
        cleaned.append({'description': description[:255], 'account': account, 'amount': amount, 'tax_amount': tax})
    return cleaned


def _apply_bill_totals(bill, lines):
    bill.subtotal = sum((l['amount'] for l in lines), ZERO)
    bill.tax_total = sum((l['tax_amount'] for l in lines), ZERO)
    bill.total = bill.subtotal + bill.tax_total


def _store_bill_lines(bill, lines):
    bill.lines.all().delete()
    BillLine.objects.bulk_create([BillLine(bill=bill, **line) for line in lines])


@transaction.atomic
def create_bill(organization, user, data):
    ensure_accounts(organization)
    supplier = (data.get('supplier') or '').strip()
    if not supplier:
        raise ServiceError('Enter who the bill is from.')
    lines = _clean_bill_lines(organization, data.get('lines'))
    bill_date = data.get('bill_date') or timezone.localdate()
    bill = Bill(
        organization=organization, number=next_number(organization, 'finance.bill', 'BILL', bill_date),
        status=Bill.DRAFT, created_by=user, supplier=supplier[:200], reference=data.get('reference', ''),
        bill_date=bill_date, due_date=data.get('due_date'), notes=data.get('notes', ''))
    _apply_bill_totals(bill, lines)
    bill.save()
    _store_bill_lines(bill, lines)
    return bill


@transaction.atomic
def update_bill(bill, user, data):
    bill = Bill.objects.select_for_update().get(pk=bill.pk)
    _require_status(bill, (Bill.DRAFT,), 'edited')
    _set_fields(bill, data, ('reference', 'bill_date', 'due_date', 'notes'))
    if 'supplier' in data:
        if not (data['supplier'] or '').strip():
            raise ServiceError('Enter who the bill is from.')
        bill.supplier = data['supplier'].strip()[:200]
    if 'lines' in data:
        lines = _clean_bill_lines(bill.organization, data['lines'])
        _apply_bill_totals(bill, lines)
        _store_bill_lines(bill, lines)
    bill.save()
    return bill


@transaction.atomic
def post_bill(bill, user):
    bill = Bill.objects.select_for_update().get(pk=bill.pk)
    _require_status(bill, (Bill.DRAFT,), 'posted')
    approvals.gate('finance.bill', bill, user)
    organization = bill.organization
    lines = [{'account': l.account, 'debit': l.amount, 'memo': l.description} for l in bill.lines.select_related('account')]
    if bill.tax_total:
        lines.append({'account': INPUT_TAX, 'debit': bill.tax_total, 'memo': 'Tax on ' + bill.number})
    lines.append({'account': PAYABLE, 'credit': bill.total, 'memo': bill.supplier})
    post_journal(organization, user, date=bill.bill_date, memo=f'Bill {bill.number} from {bill.supplier}', lines=lines,
                 source_type='finance.bill', source_id=bill.pk)
    bill.due_date = bill.due_date or bill.bill_date
    bill.status, bill.posted_by, bill.posted_at = Bill.POSTED, user, timezone.now()
    bill.save()
    return bill


@transaction.atomic
def cancel_bill(bill, user):
    bill = Bill.objects.select_for_update().get(pk=bill.pk)
    _require_status(bill, (Bill.DRAFT, Bill.POSTED), 'cancelled')
    if bill.payments.exists():
        raise ServiceError('Payments have been recorded on this bill. Remove them first.')
    if bill.status == Bill.POSTED:
        void_source(bill.organization, user, 'finance.bill', bill.pk)
    bill.status = Bill.CANCELLED
    bill.save(update_fields=['status', 'updated_at'])
    return bill


def _refresh_bill_status(bill):
    paid = sum((p.amount for p in bill.payments.all()), ZERO)
    bill.paid_amount = paid
    bill.status = Bill.PAID if paid >= bill.total else (Bill.PARTIAL if paid > 0 else Bill.POSTED)
    bill.save(update_fields=['paid_amount', 'status', 'updated_at'])


@transaction.atomic
def record_bill_payment(bill, user, data):
    bill = Bill.objects.select_for_update().get(pk=bill.pk)
    _require_status(bill, Bill.OPEN, 'paid')
    amount = _money(data.get('amount') or 0)
    if amount <= 0:
        raise ServiceError('The payment amount must be more than zero.')
    if amount > bill.balance:
        raise ServiceError(f'The payment is more than the {bill.balance} still owed on {bill.number}.')
    source = _active_account(bill.organization, data.get('paid_from_id'), label='Paid-from account')
    if source.account_type != Account.ASSET:
        raise ServiceError('Pay from a cash, bank or other asset account.')
    payment = BillPayment.objects.create(
        bill=bill, amount=amount, paid_from=source, payment_date=data.get('payment_date') or timezone.localdate(),
        reference=(data.get('reference') or '')[:100], created_by=user)
    post_journal(bill.organization, user, date=payment.payment_date, memo=f'Payment of {bill.number} to {bill.supplier}',
                 lines=[{'account': PAYABLE, 'debit': amount, 'memo': bill.number},
                        {'account': source, 'credit': amount, 'memo': payment.reference}],
                 source_type='finance.billpayment', source_id=payment.pk)
    _refresh_bill_status(bill)
    return payment


@transaction.atomic
def remove_bill_payment(bill, user, payment_id):
    bill = Bill.objects.select_for_update().get(pk=bill.pk)
    payment = bill.payments.filter(pk=payment_id).first()
    if payment is None:
        raise ServiceError('Payment not found.', 404)
    void_source(bill.organization, user, 'finance.billpayment', payment.pk)
    payment.delete()
    _refresh_bill_status(bill)
    return bill


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------
def _totals(organization, *, date_from=None, date_to=None):
    """{account_id: (debits, credits)} over the posted entries in the period."""
    lines = JournalLine.objects.filter(journal__organization=organization, journal__status__in=Journal.LEDGER)
    if date_from:
        lines = lines.filter(journal__journal_date__gte=date_from)
    if date_to:
        lines = lines.filter(journal__journal_date__lte=date_to)
    return {row['account_id']: (row['d'] or ZERO, row['c'] or ZERO)
            for row in lines.values('account_id').annotate(d=Sum('debit'), c=Sum('credit'))}


def _natural(account, debits, credits):
    return debits - credits if account.debit_normal else credits - debits


def trial_balance(organization, as_of=None):
    ensure_accounts(organization)
    totals = _totals(organization, date_to=as_of)
    rows, debit_sum, credit_sum = [], ZERO, ZERO
    for account in Account.objects.filter(organization=organization):
        debits, credits = totals.get(account.pk, (ZERO, ZERO))
        net = debits - credits
        if not net and not (debits or credits):
            continue
        row = {'id': account.pk, 'code': account.code, 'name': account.name, 'type': account.account_type,
               'debit': net if net > 0 else ZERO, 'credit': -net if net < 0 else ZERO}
        debit_sum += row['debit']
        credit_sum += row['credit']
        rows.append(row)
    return {'as_of': as_of, 'rows': rows, 'total_debit': debit_sum, 'total_credit': credit_sum}


def income_statement(organization, date_from, date_to):
    ensure_accounts(organization)
    totals = _totals(organization, date_from=date_from, date_to=date_to)
    sections = {Account.INCOME: [], Account.EXPENSE: []}
    for account in Account.objects.filter(organization=organization, account_type__in=sections):
        debits, credits = totals.get(account.pk, (ZERO, ZERO))
        amount = _natural(account, debits, credits)
        if amount:
            sections[account.account_type].append({'id': account.pk, 'code': account.code, 'name': account.name, 'amount': amount})
    income = sum((r['amount'] for r in sections[Account.INCOME]), ZERO)
    expenses = sum((r['amount'] for r in sections[Account.EXPENSE]), ZERO)
    return {'date_from': date_from, 'date_to': date_to, 'income': sections[Account.INCOME], 'expenses': sections[Account.EXPENSE],
            'total_income': income, 'total_expenses': expenses, 'net_profit': income - expenses}


def balance_sheet(organization, as_of):
    ensure_accounts(organization)
    totals = _totals(organization, date_to=as_of)
    sections = {Account.ASSET: [], Account.LIABILITY: [], Account.EQUITY: []}
    earnings = ZERO
    for account in Account.objects.filter(organization=organization):
        debits, credits = totals.get(account.pk, (ZERO, ZERO))
        amount = _natural(account, debits, credits)
        if account.account_type == Account.INCOME:
            earnings += amount
        elif account.account_type == Account.EXPENSE:
            earnings -= amount
        elif amount:
            sections[account.account_type].append({'id': account.pk, 'code': account.code, 'name': account.name, 'amount': amount})
    equity = sections[Account.EQUITY] + ([{'id': None, 'code': '', 'name': 'Profit for the period', 'amount': earnings}] if earnings else [])
    totals_by = {key: sum((r['amount'] for r in rows), ZERO) for key, rows in
                 {'assets': sections[Account.ASSET], 'liabilities': sections[Account.LIABILITY], 'equity': equity}.items()}
    return {'as_of': as_of, 'assets': sections[Account.ASSET], 'liabilities': sections[Account.LIABILITY], 'equity': equity,
            'total_assets': totals_by['assets'], 'total_liabilities': totals_by['liabilities'], 'total_equity': totals_by['equity'],
            'balanced': totals_by['assets'] == totals_by['liabilities'] + totals_by['equity']}


def account_ledger(organization, account, date_from=None, date_to=None):
    opening_totals = (_totals_for_account(account, date_to=date_from - timedelta(days=1)) if date_from else (ZERO, ZERO))
    opening = _natural(account, *opening_totals)
    lines = (JournalLine.objects.filter(account=account, journal__status__in=Journal.LEDGER)
             .select_related('journal').order_by('journal__journal_date', 'journal_id', 'id'))
    if date_from:
        lines = lines.filter(journal__journal_date__gte=date_from)
    if date_to:
        lines = lines.filter(journal__journal_date__lte=date_to)
    balance, rows = opening, []
    for line in lines:
        balance += (line.debit - line.credit) if account.debit_normal else (line.credit - line.debit)
        rows.append({'date': line.journal.journal_date, 'journal': line.journal_id, 'number': line.journal.number,
                     'memo': line.memo or line.journal.memo, 'debit': line.debit, 'credit': line.credit, 'balance': balance})
    return {'account': {'id': account.pk, 'code': account.code, 'name': account.name, 'type': account.account_type},
            'date_from': date_from, 'date_to': date_to, 'opening': opening, 'rows': rows, 'closing': balance}


def _totals_for_account(account, *, date_to):
    row = (JournalLine.objects.filter(account=account, journal__status__in=Journal.LEDGER, journal__journal_date__lte=date_to)
           .aggregate(d=Sum('debit'), c=Sum('credit')))
    return row['d'] or ZERO, row['c'] or ZERO


def account_balance(organization, code, as_of=None):
    """Current balance of one account in its natural direction (zero when it has no entries)."""
    account = Account.objects.filter(organization=organization, code=code).first()
    if account is None:
        return ZERO
    debits, credits = _totals(organization, date_to=as_of).get(account.pk, (ZERO, ZERO))
    return _natural(account, debits, credits)
