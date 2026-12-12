from decimal import Decimal

from django.conf import settings
from django.db import models

from utils.document_models import ZERO, Document, Line, PricedDocument, PricedLine  # noqa: F401
from utils.models import TenantModel


class Vendor(TenantModel):
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=200)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    address = models.TextField(blank=True)
    tax_number = models.CharField(max_length=50, blank=True)
    payment_terms_days = models.PositiveSmallIntegerField(default=0, help_text='Days allowed to pay after the invoice.')
    notes = models.TextField(blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(fields=['organization', 'code'], name='uniq_vendor_code_per_org'),
        ]

    def __str__(self):
        return f'{self.code} {self.name}'


class VendorContact(models.Model):
    vendor = models.ForeignKey(Vendor, on_delete=models.CASCADE, related_name='contacts')
    name = models.CharField(max_length=150)
    designation = models.CharField(max_length=100, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    is_primary = models.BooleanField(default=False)

    class Meta:
        ordering = ['-is_primary', 'name']

    def __str__(self):
        return f'{self.name} ({self.vendor})'


# ---------------------------------------------------------------------------
# Purchase requests (requisitions)
# ---------------------------------------------------------------------------
class PurchaseRequest(Document):
    DRAFT, SUBMITTED, APPROVED, REJECTED, ORDERED, CANCELLED = (
        'draft', 'submitted', 'approved', 'rejected', 'ordered', 'cancelled')
    STATUS_CHOICES = [(DRAFT, 'Draft'), (SUBMITTED, 'Submitted'), (APPROVED, 'Approved'), (REJECTED, 'Rejected'),
                      (ORDERED, 'Ordered'), (CANCELLED, 'Cancelled')]

    request_date = models.DateField()
    required_by = models.DateField(null=True, blank=True)
    department = models.ForeignKey('Organization.Department', null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    purpose = models.CharField(max_length=255, blank=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['-id']
        constraints = [models.UniqueConstraint(fields=['organization', 'number'], name='uniq_pr_number')]

    def __str__(self):
        return self.number


class PurchaseRequestLine(Line):
    request = models.ForeignKey(PurchaseRequest, on_delete=models.CASCADE, related_name='lines')


# ---------------------------------------------------------------------------
# Vendor quotations
# ---------------------------------------------------------------------------
class VendorQuotation(PricedDocument):
    RECEIVED, ACCEPTED, REJECTED, ORDERED = 'received', 'accepted', 'rejected', 'ordered'
    STATUS_CHOICES = [(RECEIVED, 'Received'), (ACCEPTED, 'Accepted'), (REJECTED, 'Rejected'), (ORDERED, 'Ordered')]

    vendor = models.ForeignKey(Vendor, on_delete=models.PROTECT, related_name='quotations')
    quotation_date = models.DateField()
    valid_until = models.DateField(null=True, blank=True)
    reference = models.CharField(max_length=100, blank=True, help_text="The vendor's own quotation number.")
    request = models.ForeignKey(PurchaseRequest, null=True, blank=True, on_delete=models.SET_NULL, related_name='quotations')

    class Meta:
        ordering = ['-id']
        constraints = [models.UniqueConstraint(fields=['organization', 'number'], name='uniq_vq_number')]

    def __str__(self):
        return self.number


class VendorQuotationLine(PricedLine):
    quotation = models.ForeignKey(VendorQuotation, on_delete=models.CASCADE, related_name='lines')


# ---------------------------------------------------------------------------
# Purchase orders
# ---------------------------------------------------------------------------
class PurchaseOrder(PricedDocument):
    DRAFT, APPROVED, PARTIAL, RECEIVED, CLOSED, CANCELLED = (
        'draft', 'approved', 'partially_received', 'received', 'closed', 'cancelled')
    STATUS_CHOICES = [(DRAFT, 'Draft'), (APPROVED, 'Approved'), (PARTIAL, 'Partially received'),
                      (RECEIVED, 'Received'), (CLOSED, 'Closed'), (CANCELLED, 'Cancelled')]
    RECEIVABLE = (APPROVED, PARTIAL)

    vendor = models.ForeignKey(Vendor, on_delete=models.PROTECT, related_name='orders')
    order_date = models.DateField()
    expected_date = models.DateField(null=True, blank=True)
    reference = models.CharField(max_length=100, blank=True)
    delivery_warehouse = models.ForeignKey('Inventory.Warehouse', null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    payment_terms_days = models.PositiveSmallIntegerField(default=0)
    request = models.ForeignKey(PurchaseRequest, null=True, blank=True, on_delete=models.SET_NULL, related_name='orders')
    quotation = models.ForeignKey(VendorQuotation, null=True, blank=True, on_delete=models.SET_NULL, related_name='orders')
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-id']
        constraints = [models.UniqueConstraint(fields=['organization', 'number'], name='uniq_po_number')]

    def __str__(self):
        return self.number


class PurchaseOrderLine(PricedLine):
    order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name='lines')
    received_quantity = models.DecimalField(max_digits=14, decimal_places=3, default=ZERO)

    @property
    def outstanding(self):
        return self.quantity - self.received_quantity


# ---------------------------------------------------------------------------
# Goods receipts (GRN)
# ---------------------------------------------------------------------------
class GoodsReceipt(Document):
    DRAFT, POSTED, CANCELLED = 'draft', 'posted', 'cancelled'
    STATUS_CHOICES = [(DRAFT, 'Draft'), (POSTED, 'Posted'), (CANCELLED, 'Cancelled')]

    purchase_order = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, related_name='receipts')
    vendor = models.ForeignKey(Vendor, on_delete=models.PROTECT, related_name='receipts')
    receipt_date = models.DateField()
    warehouse = models.ForeignKey('Inventory.Warehouse', null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    delivery_note = models.CharField(max_length=100, blank=True, help_text="The vendor's delivery note number.")
    stock_entry = models.ForeignKey('Inventory.StockEntry', null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    posted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    posted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-id']
        constraints = [models.UniqueConstraint(fields=['organization', 'number'], name='uniq_grn_number')]

    def __str__(self):
        return self.number


class GoodsReceiptLine(Line):
    receipt = models.ForeignKey(GoodsReceipt, on_delete=models.CASCADE, related_name='lines')
    order_line = models.ForeignKey(PurchaseOrderLine, on_delete=models.PROTECT, related_name='receipt_lines')
    unit_cost = models.DecimalField(max_digits=14, decimal_places=4, default=ZERO)
    batch_number = models.CharField(max_length=50, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    returned_quantity = models.DecimalField(max_digits=14, decimal_places=3, default=ZERO)


# ---------------------------------------------------------------------------
# Purchase returns
# ---------------------------------------------------------------------------
class PurchaseReturn(Document):
    DRAFT, POSTED, CANCELLED = 'draft', 'posted', 'cancelled'
    STATUS_CHOICES = [(DRAFT, 'Draft'), (POSTED, 'Posted'), (CANCELLED, 'Cancelled')]

    receipt = models.ForeignKey(GoodsReceipt, on_delete=models.PROTECT, related_name='returns')
    vendor = models.ForeignKey(Vendor, on_delete=models.PROTECT, related_name='returns')
    return_date = models.DateField()
    reason = models.CharField(max_length=255, blank=True)
    stock_entry = models.ForeignKey('Inventory.StockEntry', null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    posted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    posted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-id']
        constraints = [models.UniqueConstraint(fields=['organization', 'number'], name='uniq_prt_number')]

    def __str__(self):
        return self.number


class PurchaseReturnLine(models.Model):
    purchase_return = models.ForeignKey(PurchaseReturn, on_delete=models.CASCADE, related_name='lines')
    receipt_line = models.ForeignKey(GoodsReceiptLine, on_delete=models.PROTECT, related_name='return_lines')
    quantity = models.DecimalField(max_digits=14, decimal_places=3)
    remarks = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['id']
