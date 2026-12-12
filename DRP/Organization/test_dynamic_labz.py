from io import StringIO

from django.core.management import call_command
from django.db.models import Sum
from django.test import TestCase

from Finance.models import Journal, JournalLine
from HR.models import PayrollRun
from Inventory.models import StockBalance
from Sales.models import SalesInvoice

from .models import Organization


class DynamicLabzSeedTests(TestCase):
    """The demo company must hold together: books balanced, stock never negative, receivables agree with invoices, and it turns a profit."""

    @classmethod
    def setUpTestData(cls):
        call_command('seed_dynamic_labz', stdout=StringIO())
        cls.org = Organization.objects.get(slug='dynamiclabz')

    def lines(self):
        return JournalLine.objects.filter(journal__organization=self.org, journal__status=Journal.POSTED)

    def balance(self, code):
        total = self.lines().filter(account__code=code).aggregate(d=Sum('debit'), c=Sum('credit'))
        return (total['d'] or 0) - (total['c'] or 0)

    def test_the_books_balance_and_receivables_match_the_invoices(self):
        total = self.lines().aggregate(d=Sum('debit'), c=Sum('credit'))
        self.assertEqual(total['d'], total['c'])
        owed = sum(i.balance for i in SalesInvoice.objects.filter(organization=self.org).exclude(status='cancelled'))
        self.assertEqual(self.balance('1100'), owed)

    def test_stock_never_goes_negative(self):
        self.assertFalse(StockBalance.objects.filter(organization=self.org, quantity__lt=0).exists())

    def test_eight_months_of_trading_with_a_good_profit(self):
        self.assertGreater(SalesInvoice.objects.filter(organization=self.org).count(), 200)
        revenue = -self.balance('4000')
        expenses = sum(self.balance(code) for code in ('5000', '6000', '6100', '6200', '6300', '6400', '6900'))
        self.assertGreater(revenue, 20_000_000)
        self.assertGreater((revenue - expenses) / revenue, 0.10)

    def test_payroll_was_paid_for_the_finished_months(self):
        self.assertGreaterEqual(PayrollRun.objects.filter(organization=self.org, status=PayrollRun.PAID).count(), 7)
