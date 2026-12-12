from decimal import Decimal

from django.conf import settings
from django.db import models

from utils.document_models import ZERO, Document, Line, PricedDocument, PricedLine
from utils.models import TenantModel


class Customer(TenantModel):
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=200)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    address = models.TextField(blank=True, help_text='Billing address, printed on invoices.')
    shipping_address = models.TextField(blank=True, help_text='Where goods are delivered, when different.')
    tax_number = models.CharField(max_length=50, blank=True)
    payment_terms_days = models.PositiveSmallIntegerField(default=0, help_text='Days allowed to pay after the invoice.')
    notes = models.TextField(blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(fields=['organization', 'code'], name='uniq_customer_code_per_org'),
        ]

    def __str__(self):
        return f'{self.code} {self.name}'


class CustomerContact(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name='contacts')
    name = models.CharField(max_length=150)
    designation = models.CharField(max_length=100, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    is_primary = models.BooleanField(default=False)

    class Meta:
        ordering = ['-is_primary', 'name']

    def __str__(self):
        return f'{self.name} ({self.customer})'


# ---------------------------------------------------------------------------
# Quotations
# ---------------------------------------------------------------------------
class SalesQuotation(PricedDocument):
    DRAFT, SENT, ACCEPTED, REJECTED, ORDERED, CANCELLED = 'draft', 'sent', 'accepted', 'rejected', 'ordered', 'cancelled'
    STATUS_CHOICES = [(DRAFT, 'Draft'), (SENT, 'Sent'), (ACCEPTED, 'Accepted'), (REJECTED, 'Rejected'),
                      (ORDERED, 'Ordered'), (CANCELLED, 'Cancelled')]

    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='quotations')
    quotation_date = models.DateField()
    valid_until = models.DateField(null=True, blank=True)
    reference = models.CharField(max_length=100, blank=True, help_text="The customer's own reference, if any.")

    class Meta:
        ordering = ['-id']
        constraints = [models.UniqueConstraint(fields=['organization', 'number'], name='uniq_sq_number')]

    def __str__(self):
        return self.number


class SalesQuotationLine(PricedLine):
    quotation = models.ForeignKey(SalesQuotation, on_delete=models.CASCADE, related_name='lines')


# ---------------------------------------------------------------------------
# Sales orders
# ---------------------------------------------------------------------------
class SalesOrder(PricedDocument):
    DRAFT, CONFIRMED, PARTIAL, DELIVERED, CLOSED, CANCELLED = (
        'draft', 'confirmed', 'partially_delivered', 'delivered', 'closed', 'cancelled')
    STATUS_CHOICES = [(DRAFT, 'Draft'), (CONFIRMED, 'Confirmed'), (PARTIAL, 'Partially delivered'),
                      (DELIVERED, 'Delivered'), (CLOSED, 'Closed'), (CANCELLED, 'Cancelled')]
    DELIVERABLE = (CONFIRMED, PARTIAL)

    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='orders')
    order_date = models.DateField()
    delivery_date = models.DateField(null=True, blank=True, help_text='When the customer expects delivery.')
    reference = models.CharField(max_length=100, blank=True, help_text="The customer's purchase order number.")
    warehouse = models.ForeignKey('Inventory.Warehouse', null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    payment_terms_days = models.PositiveSmallIntegerField(default=0)
    quotation = models.ForeignKey(SalesQuotation, null=True, blank=True, on_delete=models.SET_NULL, related_name='orders')
    confirmed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    confirmed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-id']
        constraints = [models.UniqueConstraint(fields=['organization', 'number'], name='uniq_so_number')]

    def __str__(self):
        return self.number


class SalesOrderLine(PricedLine):
    order = models.ForeignKey(SalesOrder, on_delete=models.CASCADE, related_name='lines')
    delivered_quantity = models.DecimalField(max_digits=14, decimal_places=3, default=ZERO)
    invoiced_quantity = models.DecimalField(max_digits=14, decimal_places=3, default=ZERO)

    @property
    def outstanding(self):
        return self.quantity - self.delivered_quantity

    @property
    def to_invoice(self):
        return self.quantity - self.invoiced_quantity


# ---------------------------------------------------------------------------
# Deliveries (delivery challans)
# ---------------------------------------------------------------------------
class Delivery(Document):
    DRAFT, POSTED, CANCELLED = 'draft', 'posted', 'cancelled'
    STATUS_CHOICES = [(DRAFT, 'Draft'), (POSTED, 'Posted'), (CANCELLED, 'Cancelled')]

    sales_order = models.ForeignKey(SalesOrder, on_delete=models.PROTECT, related_name='deliveries')
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='deliveries')
    delivery_date = models.DateField()
    warehouse = models.ForeignKey('Inventory.Warehouse', null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    transport = models.CharField(max_length=150, blank=True, help_text='Vehicle, driver or courier reference.')
    stock_entry = models.ForeignKey('Inventory.StockEntry', null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    posted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    posted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-id']
        verbose_name_plural = 'Deliveries'
        constraints = [models.UniqueConstraint(fields=['organization', 'number'], name='uniq_dc_number')]

    def __str__(self):
        return self.number


class DeliveryLine(Line):
    delivery = models.ForeignKey(Delivery, on_delete=models.CASCADE, related_name='lines')
    order_line = models.ForeignKey(SalesOrderLine, on_delete=models.PROTECT, related_name='delivery_lines')
    batch_number = models.CharField(max_length=50, blank=True)
    returned_quantity = models.DecimalField(max_digits=14, decimal_places=3, default=ZERO)


# ---------------------------------------------------------------------------
# Sales returns (goods coming back from a customer)
# ---------------------------------------------------------------------------
class SalesReturn(Document):
    DRAFT, POSTED, CANCELLED = 'draft', 'posted', 'cancelled'
    STATUS_CHOICES = [(DRAFT, 'Draft'), (POSTED, 'Posted'), (CANCELLED, 'Cancelled')]

    delivery = models.ForeignKey(Delivery, on_delete=models.PROTECT, related_name='returns')
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='returns')
    return_date = models.DateField()
    reason = models.CharField(max_length=255, blank=True)
    stock_entry = models.ForeignKey('Inventory.StockEntry', null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    posted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    posted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-id']
        constraints = [models.UniqueConstraint(fields=['organization', 'number'], name='uniq_srt_number')]

    def __str__(self):
        return self.number


class SalesReturnLine(models.Model):
    sales_return = models.ForeignKey(SalesReturn, on_delete=models.CASCADE, related_name='lines')
    delivery_line = models.ForeignKey(DeliveryLine, on_delete=models.PROTECT, related_name='return_lines')
    quantity = models.DecimalField(max_digits=14, decimal_places=3)
    remarks = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['id']


# ---------------------------------------------------------------------------
# Invoices and payments
# ---------------------------------------------------------------------------
class SalesInvoice(PricedDocument):
    DRAFT, ISSUED, PARTIAL, PAID, CREDITED, CANCELLED = 'draft', 'issued', 'partially_paid', 'paid', 'credited', 'cancelled'
    STATUS_CHOICES = [(DRAFT, 'Draft'), (ISSUED, 'Issued'), (PARTIAL, 'Partially paid'), (PAID, 'Paid'),
                      (CREDITED, 'Fully credited'), (CANCELLED, 'Cancelled')]
    OPEN = (ISSUED, PARTIAL)

    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='invoices')
    sales_order = models.ForeignKey(SalesOrder, null=True, blank=True, on_delete=models.PROTECT, related_name='invoices')
    invoice_date = models.DateField()
    due_date = models.DateField(null=True, blank=True)
    payment_terms_days = models.PositiveSmallIntegerField(default=0)
    reference = models.CharField(max_length=100, blank=True)
    paid_amount = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)
    credited_amount = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    issued_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-id']
        constraints = [models.UniqueConstraint(fields=['organization', 'number'], name='uniq_inv_number')]

    @property
    def balance(self):
        """What the customer still owes. Negative when credit notes or refunds leave you owing them."""
        return self.total - self.credited_amount - self.paid_amount

    def __str__(self):
        return self.number


class SalesInvoiceLine(PricedLine):
    invoice = models.ForeignKey(SalesInvoice, on_delete=models.CASCADE, related_name='lines')
    order_line = models.ForeignKey(SalesOrderLine, null=True, blank=True, on_delete=models.PROTECT, related_name='invoice_lines')
    credited_quantity = models.DecimalField(max_digits=14, decimal_places=3, default=ZERO)


class InvoicePayment(models.Model):
    METHODS = [('cash', 'Cash'), ('bank', 'Bank transfer'), ('card', 'Card'), ('cheque', 'Cheque'), ('other', 'Other')]

    invoice = models.ForeignKey(SalesInvoice, on_delete=models.CASCADE, related_name='payments')
    payment_date = models.DateField()
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    method = models.CharField(max_length=10, choices=METHODS, default='bank')
    reference = models.CharField(max_length=100, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['payment_date', 'id']

    def __str__(self):
        return f'{self.invoice} {self.amount}'


# ---------------------------------------------------------------------------
# Credit notes
# ---------------------------------------------------------------------------
class CreditNote(PricedDocument):
    DRAFT, ISSUED, CANCELLED = 'draft', 'issued', 'cancelled'
    STATUS_CHOICES = [(DRAFT, 'Draft'), (ISSUED, 'Issued'), (CANCELLED, 'Cancelled')]

    invoice = models.ForeignKey(SalesInvoice, on_delete=models.PROTECT, related_name='credit_notes')
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='credit_notes')
    sales_return = models.ForeignKey(SalesReturn, null=True, blank=True, on_delete=models.SET_NULL, related_name='credit_notes')
    credit_date = models.DateField()
    reason = models.CharField(max_length=255, blank=True)
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    issued_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-id']
        constraints = [models.UniqueConstraint(fields=['organization', 'number'], name='uniq_cn_number')]

    def __str__(self):
        return self.number


class CreditNoteLine(PricedLine):
    credit_note = models.ForeignKey(CreditNote, on_delete=models.CASCADE, related_name='lines')
    invoice_line = models.ForeignKey(SalesInvoiceLine, null=True, blank=True, on_delete=models.PROTECT, related_name='credit_lines')
