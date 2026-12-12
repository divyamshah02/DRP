from django.conf import settings
from django.db import models

from utils.document_models import ZERO, Document, PricedDocument
from utils.models import TenantModel


class Account(TenantModel):
    """One account of the chart of accounts. System accounts are the ones the other modules post to."""

    ASSET, LIABILITY, EQUITY, INCOME, EXPENSE = 'asset', 'liability', 'equity', 'income', 'expense'
    TYPE_CHOICES = [(ASSET, 'Asset'), (LIABILITY, 'Liability'), (EQUITY, 'Equity'), (INCOME, 'Income'), (EXPENSE, 'Expense')]
    DEBIT_NORMAL = (ASSET, EXPENSE)

    code = models.CharField(max_length=20)
    name = models.CharField(max_length=150)
    account_type = models.CharField(max_length=10, choices=TYPE_CHOICES)
    description = models.CharField(max_length=255, blank=True)
    is_system = models.BooleanField(default=False)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['code']
        constraints = [models.UniqueConstraint(fields=['organization', 'code'], name='uniq_account_code_per_org')]

    @property
    def debit_normal(self):
        return self.account_type in self.DEBIT_NORMAL

    def __str__(self):
        return f'{self.code} {self.name}'


class Journal(Document):
    """A balanced set of debits and credits. Entries made by other modules carry their source."""

    DRAFT, POSTED, REVERSED, CANCELLED = 'draft', 'posted', 'reversed', 'cancelled'
    STATUS_CHOICES = [(DRAFT, 'Draft'), (POSTED, 'Posted'), (REVERSED, 'Reversed'), (CANCELLED, 'Cancelled')]
    LEDGER = (POSTED, REVERSED)          # statuses that count in the books

    journal_date = models.DateField()
    memo = models.CharField(max_length=255, blank=True)
    source_type = models.CharField(max_length=40, blank=True)
    source_id = models.PositiveIntegerField(null=True, blank=True)
    reversal_of = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT, related_name='reversals')
    total = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)
    posted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    posted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-id']
        constraints = [models.UniqueConstraint(fields=['organization', 'number'], name='uniq_journal_number')]
        indexes = [models.Index(fields=['organization', 'source_type', 'source_id'])]

    def __str__(self):
        return self.number


class JournalLine(models.Model):
    journal = models.ForeignKey(Journal, on_delete=models.CASCADE, related_name='lines')
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name='journal_lines')
    debit = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)
    credit = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)
    memo = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['id']


class Bill(PricedDocument):
    """Money owed to a supplier (or an expense to pay), posted to the books and paid in one or more payments."""

    DRAFT, POSTED, PARTIAL, PAID, CANCELLED = 'draft', 'posted', 'partially_paid', 'paid', 'cancelled'
    STATUS_CHOICES = [(DRAFT, 'Draft'), (POSTED, 'Posted'), (PARTIAL, 'Partially paid'), (PAID, 'Paid'), (CANCELLED, 'Cancelled')]
    OPEN = (POSTED, PARTIAL)

    supplier = models.CharField(max_length=200)
    reference = models.CharField(max_length=100, blank=True, help_text="The supplier's own invoice number.")
    bill_date = models.DateField()
    due_date = models.DateField(null=True, blank=True)
    paid_amount = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)
    posted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    posted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-id']
        constraints = [models.UniqueConstraint(fields=['organization', 'number'], name='uniq_bill_number')]

    @property
    def balance(self):
        return self.total - self.paid_amount

    def __str__(self):
        return self.number


class BillLine(models.Model):
    bill = models.ForeignKey(Bill, on_delete=models.CASCADE, related_name='lines')
    description = models.CharField(max_length=255)
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name='bill_lines')
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    tax_amount = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)

    class Meta:
        ordering = ['id']


class BillPayment(models.Model):
    bill = models.ForeignKey(Bill, on_delete=models.CASCADE, related_name='payments')
    payment_date = models.DateField()
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    paid_from = models.ForeignKey(Account, on_delete=models.PROTECT, related_name='bill_payments')
    reference = models.CharField(max_length=100, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['payment_date', 'id']
