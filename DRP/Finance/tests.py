from datetime import timedelta
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from AccessControl.services import save_role
from Finance import services as books
from Finance.models import Account, Bill, Journal
from Organization.services import create_organization, set_module_enabled
from Sales import services as sales
from Sales.tests import PASSWORD, SalesCase
from UserDetail.services import create_member
from utils.exceptions import ServiceError

D = Decimal


class FinanceCase(SalesCase):
    def setUp(self):
        super().setUp()
        set_module_enabled(self.org, 'finance', True)

    def balance(self, code):
        return books.account_balance(self.org, code)

    def assertBooksBalance(self):
        trial = books.trial_balance(self.org)
        self.assertEqual(trial['total_debit'], trial['total_credit'])
        sheet = books.balance_sheet(self.org, timezone.localdate())
        self.assertTrue(sheet['balanced'], sheet)


class AccountTests(FinanceCase):
    def test_standard_accounts_appear_when_finance_is_switched_on(self):
        codes = set(Account.objects.filter(organization=self.org).values_list('code', flat=True))
        self.assertTrue({'1000', '1010', '1100', '1200', '2000', '4000', '5000', '6100'} <= codes)
        self.assertEqual(len(codes), len(books.DEFAULT_ACCOUNTS))


class JournalTests(FinanceCase):
    def entry(self, **extra):
        cash = Account.objects.get(organization=self.org, code='1000')
        equity = Account.objects.get(organization=self.org, code='3000')
        return books.create_journal(self.org, self.admin, {'memo': 'Capital', 'lines': [
            {'account_id': cash.pk, 'debit': D('500')}, {'account_id': equity.pk, 'credit': D('500')}], **extra})

    def test_entries_must_balance_and_have_two_lines(self):
        cash = Account.objects.get(organization=self.org, code='1000')
        equity = Account.objects.get(organization=self.org, code='3000')
        with self.assertRaises(ServiceError):
            books.create_journal(self.org, self.admin, {'lines': [
                {'account_id': cash.pk, 'debit': D('10')}, {'account_id': equity.pk, 'credit': D('9')}]})
        with self.assertRaises(ServiceError):
            books.create_journal(self.org, self.admin, {'lines': [{'account_id': cash.pk, 'debit': D('10')}]})
        with self.assertRaises(ServiceError):
            books.create_journal(self.org, self.admin, {'lines': [
                {'account_id': cash.pk, 'debit': D('10'), 'credit': D('10')}, {'account_id': equity.pk, 'credit': D('0')}]})

    def test_drafts_do_not_count_until_posted(self):
        journal = self.entry()
        self.assertEqual(self.balance('1000'), D('0'))
        books.post_draft_journal(journal, self.admin)
        self.assertEqual(self.balance('1000'), D('500'))
        with self.assertRaises(ServiceError):
            books.update_journal(journal, self.admin, {'memo': 'changed'})

    def test_reversing_a_posted_entry_nets_it_out(self):
        journal = books.post_draft_journal(self.entry(), self.admin)
        books.cancel_journal(journal, self.admin)
        journal.refresh_from_db()
        self.assertEqual(journal.status, Journal.REVERSED)
        self.assertEqual(self.balance('1000'), D('0'))
        self.assertEqual(journal.reversals.count(), 1)
        self.assertBooksBalance()

    def test_accounts_of_other_organizations_cannot_be_used(self):
        other, _ = create_organization(name='Globex', slug='globex', admin_email='a@globex.test', admin_password=PASSWORD, module_keys=['finance'])
        foreign = Account.objects.get(organization=other, code='1000')
        mine = Account.objects.get(organization=self.org, code='3000')
        with self.assertRaises(ServiceError):
            books.create_journal(self.org, self.admin, {'lines': [
                {'account_id': foreign.pk, 'debit': D('5')}, {'account_id': mine.pk, 'credit': D('5')}]})

    def test_discarding_a_draft(self):
        journal = self.entry()
        books.cancel_journal(journal, self.admin)
        journal.refresh_from_db()
        self.assertEqual(journal.status, Journal.CANCELLED)


class SalesPostingTests(FinanceCase):
    def test_invoice_payment_and_cancellation(self):
        order = self.confirmed_order([{'item_id': self.bolt.pk, 'quantity': D('40'), 'unit_price': D('5'), 'tax_rate_id': self.vat.pk}])
        invoice = self.invoice(order, [D('40')])                        # 200 + 20 tax
        self.assertEqual((self.balance('1100'), self.balance('4000'), self.balance('2300')), (D('220'), D('200'), D('20')))

        payment = sales.record_payment(invoice, self.admin, {'amount': D('120'), 'method': 'bank'})
        self.assertEqual((self.balance('1010'), self.balance('1100')), (D('120'), D('100')))
        sales.record_payment(invoice, self.admin, {'amount': D('50'), 'method': 'cash'})
        self.assertEqual(self.balance('1000'), D('50'))

        sales.remove_payment(invoice, self.admin, payment.pk)
        self.assertEqual((self.balance('1010'), self.balance('1100')), (D('0'), D('170')))
        sales.remove_payment(invoice, self.admin, invoice.payments.get().pk)
        sales.cancel_invoice(invoice, self.admin)
        self.assertEqual((self.balance('1100'), self.balance('4000'), self.balance('2300')), (D('0'), D('0'), D('0')))
        self.assertBooksBalance()

    def test_delivery_and_return_move_stock_value_through_cost_of_goods_sold(self):
        order = self.confirmed_order()
        delivery = self.deliver(order, [D('30')])                     # stock was added at cost 1.00
        self.assertEqual((self.balance('5000'), self.balance('1200')), (D('30'), D('-30')))
        record = sales.post_return(sales.create_return(self.org, self.admin, {
            'delivery_id': delivery.pk, 'lines': [{'delivery_line_id': delivery.lines.get().pk, 'quantity': D('10')}]}), self.admin)
        self.assertEqual(self.balance('5000'), D('20'))
        sales.cancel_return(record, self.admin)
        self.assertEqual(self.balance('5000'), D('30'))
        sales.cancel_delivery(delivery, self.admin)
        self.assertEqual((self.balance('5000'), self.balance('1200')), (D('0'), D('0')))

    def test_credit_note_and_refund(self):
        order = self.confirmed_order([{'item_id': self.bolt.pk, 'quantity': D('10'), 'unit_price': D('10'), 'tax_rate_id': self.vat.pk}])
        invoice = self.invoice(order, [D('10')])                       # 100 + 10
        sales.record_payment(invoice, self.admin, {'amount': D('110'), 'method': 'bank'})
        note = sales.issue_credit_note(sales.create_credit_note(self.org, self.admin, {
            'invoice_id': invoice.pk, 'lines': [{'invoice_line_id': invoice.lines.get().pk, 'quantity': D('4')}]}), self.admin)  # 40 + 4
        self.assertEqual((self.balance('4100'), self.balance('1100')), (D('-40'), D('-44')))
        sales.record_refund(invoice, self.admin, {'amount': D('44'), 'method': 'bank'})
        self.assertEqual((self.balance('1100'), self.balance('1010')), (D('0'), D('66')))
        self.assertBooksBalance()
        self.assertEqual(note.status, 'issued')

    def test_nothing_is_posted_when_finance_is_off(self):
        set_module_enabled(self.org, 'finance', False)
        self.invoice(self.confirmed_order(), [D('10')])
        self.assertFalse(Journal.objects.filter(organization=self.org).exists())

    def test_each_document_is_posted_once(self):
        order = self.confirmed_order()
        invoice = self.invoice(order, [D('10')])
        count = Journal.objects.filter(organization=self.org, source_type='sales.invoice').count()
        from utils import events
        events.emit('sales.invoice_issued', invoice=invoice, user=self.admin)
        self.assertEqual(Journal.objects.filter(organization=self.org, source_type='sales.invoice').count(), count)


class BillTests(FinanceCase):
    def bill(self, amount='100', tax='10', **extra):
        expense = Account.objects.get(organization=self.org, code='6200')
        return books.create_bill(self.org, self.admin, {
            'supplier': 'City Power', 'reference': 'P-77',
            'lines': [{'description': 'Electricity', 'account_id': expense.pk, 'amount': D(amount), 'tax_amount': D(tax)}], **extra})

    def test_posting_a_bill_books_the_cost_and_the_payable(self):
        bill = books.post_bill(self.bill(), self.admin)
        self.assertEqual((bill.total, bill.due_date, bill.status), (D('110.00'), bill.bill_date, Bill.POSTED))
        self.assertEqual((self.balance('6200'), self.balance('1300'), self.balance('2000')), (D('100'), D('10'), D('110')))

    def test_payments_move_the_bill_to_paid_and_can_be_removed(self):
        bill = books.post_bill(self.bill(), self.admin)
        bank = Account.objects.get(organization=self.org, code='1010')
        first = books.record_bill_payment(bill, self.admin, {'amount': D('60'), 'paid_from_id': bank.pk})
        bill.refresh_from_db()
        self.assertEqual((bill.status, bill.paid_amount), (Bill.PARTIAL, D('60.00')))
        with self.assertRaises(ServiceError):
            books.record_bill_payment(bill, self.admin, {'amount': D('50.01'), 'paid_from_id': bank.pk})
        books.record_bill_payment(bill, self.admin, {'amount': D('50'), 'paid_from_id': bank.pk})
        bill.refresh_from_db()
        self.assertEqual((bill.status, self.balance('2000'), self.balance('1010')), (Bill.PAID, D('0'), D('-110')))
        with self.assertRaises(ServiceError):
            books.cancel_bill(bill, self.admin)
        books.remove_bill_payment(bill, self.admin, first.pk)
        bill.refresh_from_db()
        self.assertEqual((bill.status, bill.paid_amount), (Bill.PARTIAL, D('50.00')))
        self.assertBooksBalance()

    def test_cancelling_an_unpaid_bill_reverses_it(self):
        bill = books.post_bill(self.bill(), self.admin)
        books.cancel_bill(bill, self.admin)
        self.assertEqual((self.balance('6200'), self.balance('2000')), (D('0'), D('0')))

    def test_bill_lines_cannot_use_accounts_payable_or_other_organizations(self):
        payable = Account.objects.get(organization=self.org, code='2000')
        with self.assertRaises(ServiceError):
            books.create_bill(self.org, self.admin, {'supplier': 'x', 'lines': [
                {'description': 'x', 'account_id': payable.pk, 'amount': D('5')}]})


class ReportTests(FinanceCase):
    def test_statements_follow_the_postings(self):
        order = self.confirmed_order()
        self.deliver(order, [D('40')])
        invoice = self.invoice(order, [D('40')])                       # revenue 200, cost 40
        sales.record_payment(invoice, self.admin, {'amount': D('200'), 'method': 'bank'})
        today = timezone.localdate()

        income = books.income_statement(self.org, today - timedelta(days=30), today)
        self.assertEqual((income['total_income'], income['total_expenses'], income['net_profit']), (D('200'), D('40'), D('160')))
        sheet = books.balance_sheet(self.org, today)
        self.assertEqual((sheet['total_assets'], sheet['total_equity']), (D('160'), D('160')))
        self.assertTrue(sheet['balanced'])

        ledger = books.account_ledger(self.org, Account.objects.get(organization=self.org, code='1010'), today - timedelta(days=30), today)
        self.assertEqual((len(ledger['rows']), ledger['closing']), (1, D('200')))

    def test_reports_honour_the_date_range(self):
        order = self.confirmed_order()
        self.invoice(order, [D('10')])
        long_ago = timezone.localdate() - timedelta(days=400)
        self.assertEqual(books.income_statement(self.org, long_ago - timedelta(days=30), long_ago)['net_profit'], D('0'))


class ApiTests(FinanceCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        cache.clear()
        self.client.post('/user-api/auth/', {'email': 'admin@acme.test', 'password': PASSWORD}, format='json', HTTP_HOST='acme.localhost')

    def test_accounts_with_balances_and_protections(self):
        self.invoice(self.confirmed_order(), [D('10')])
        accounts = self.client.get('/finance-api/accounts/?page_size=100').json()['data']['results']
        receivable = next(a for a in accounts if a['code'] == '1100')
        self.assertEqual(D(str(receivable['balance'])), D('50'))
        self.assertEqual(self.client.delete(f"/finance-api/accounts/{receivable['id']}/").status_code, 400)

        created = self.client.post('/finance-api/accounts/', {'code': '6500', 'name': 'Marketing', 'account_type': 'expense'}, format='json')
        self.assertEqual(created.status_code, 201, created.content)
        dup = self.client.post('/finance-api/accounts/', {'code': '6500', 'name': 'Again', 'account_type': 'expense'}, format='json')
        self.assertEqual(dup.status_code, 400)
        self.assertEqual(self.client.delete(f"/finance-api/accounts/{created.json()['data']['id']}/").status_code, 200)

    def test_journal_bill_and_report_endpoints(self):
        cash = Account.objects.get(organization=self.org, code='1000').pk
        equity = Account.objects.get(organization=self.org, code='3000').pk
        reply = self.client.post('/finance-api/journals/', {'memo': 'Seed capital', 'lines': [
            {'account_id': cash, 'debit': '1000'}, {'account_id': equity, 'credit': '1000'}]}, format='json')
        self.assertEqual(reply.status_code, 201, reply.content)
        journal_id = reply.json()['data']['id']
        self.assertEqual(self.client.post(f'/finance-api/journals/{journal_id}/post/').status_code, 200)

        trial = self.client.get('/finance-api/reports/trial-balance/').json()['data']
        self.assertEqual((trial['total_debit'], trial['total_credit']), (1000.0, 1000.0))
        sheet = self.client.get('/finance-api/reports/balance-sheet/').json()['data']
        self.assertTrue(sheet['balanced'])
        ledger = self.client.get(f'/finance-api/reports/ledger/?account={cash}').json()['data']
        self.assertEqual(ledger['closing'], 1000.0)
        self.assertEqual(self.client.get('/finance-api/reports/ledger/?account=999999').status_code, 404)
        self.assertEqual(self.client.get('/finance-api/reports/income-statement/?date_from=bad').status_code, 400)

        expense = Account.objects.get(organization=self.org, code='6000').pk
        bill = self.client.post('/finance-api/bills/', {'supplier': 'Paper Co', 'lines': [
            {'description': 'Paper', 'account_id': expense, 'amount': '40'}]}, format='json')
        self.assertEqual(bill.status_code, 201, bill.content)
        bill_id = bill.json()['data']['id']
        self.assertEqual(self.client.post(f'/finance-api/bills/{bill_id}/post/').status_code, 200)
        bank = Account.objects.get(organization=self.org, code='1010').pk
        paid = self.client.post(f'/finance-api/bills/{bill_id}/payments/', {'amount': '40', 'paid_from_id': bank}, format='json')
        self.assertEqual(paid.status_code, 201, paid.content)
        self.assertEqual(self.client.get(f'/finance-api/bills/{bill_id}/').json()['data']['status'], 'paid')

    def test_permissions_and_isolation(self):
        role = save_role(self.org, self.admin, {'name': 'Clerk', 'permissions': [{'code': 'finance.bill.view'}, {'code': 'finance.bill.manage'}, {'code': 'finance.account.view'}]})
        create_member(self.org, self.admin, {'email': 'clerk@acme.test', 'password': PASSWORD, 'all_branches': True, 'role_ids': [role.pk]})
        cache.clear()
        clerk = APIClient()
        clerk.post('/user-api/auth/', {'email': 'clerk@acme.test', 'password': PASSWORD}, format='json', HTTP_HOST='acme.localhost')
        self.assertEqual(clerk.get('/finance-api/reports/trial-balance/').status_code, 403)
        self.assertEqual(clerk.get('/finance-api/journals/').status_code, 403)
        expense = Account.objects.get(organization=self.org, code='6000').pk
        made = clerk.post('/finance-api/bills/', {'supplier': 'X', 'lines': [{'description': 'x', 'account_id': expense, 'amount': '5'}]}, format='json')
        self.assertEqual(made.status_code, 201, made.content)
        self.assertEqual(clerk.post(f"/finance-api/bills/{made.json()['data']['id']}/post/").status_code, 403)

    def test_module_off_blocks_the_api(self):
        set_module_enabled(self.org, 'finance', False)
        self.assertEqual(self.client.get('/finance-api/accounts/').status_code, 403)


class BackfillTests(SalesCase):
    def test_documents_that_existed_before_finance_are_posted_when_it_is_switched_on(self):
        order = self.confirmed_order()
        delivery = self.deliver(order, [D('20')])
        invoice = self.invoice(order, [D('20')])
        sales.record_payment(invoice, self.admin, {'amount': D('30'), 'method': 'bank'})
        self.assertFalse(Journal.objects.filter(organization=self.org).exists())

        set_module_enabled(self.org, 'finance', True)
        self.assertEqual(books.account_balance(self.org, '1100'), D('70'))
        self.assertEqual(books.account_balance(self.org, '1010'), D('30'))
        self.assertEqual(books.account_balance(self.org, '5000'), D('20'))
        count = Journal.objects.filter(organization=self.org).count()

        from Finance.postings import backfill
        backfill(self.org)
        self.assertEqual(Journal.objects.filter(organization=self.org).count(), count)
        trial = books.trial_balance(self.org)
        self.assertEqual(trial['total_debit'], trial['total_credit'])
