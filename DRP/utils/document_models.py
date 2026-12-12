"""Abstract bases shared by every business document (purchase orders, invoices, deliveries...)."""
from decimal import Decimal

from django.conf import settings
from django.db import models

from .models import TenantModel

ZERO = Decimal('0')


class Document(TenantModel):
    """Common header of every business document."""

    number = models.CharField(max_length=30)
    status = models.CharField(max_length=20)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')

    class Meta:
        abstract = True
        ordering = ['-id']

    def get_status_display(self):
        """The label of the status; each document type lists its own STATUS_CHOICES."""
        return dict(self.STATUS_CHOICES).get(self.status, self.status)


class PricedDocument(Document):
    subtotal = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)
    tax_total = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)
    total = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)

    class Meta:
        abstract = True
        ordering = ['-id']


class Line(models.Model):
    """What is being bought or sold: a stock item (when Inventory is used) or a free-text description."""

    item = models.ForeignKey('Inventory.Item', null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    description = models.CharField(max_length=255)
    unit = models.CharField(max_length=20, blank=True)
    quantity = models.DecimalField(max_digits=14, decimal_places=3)
    remarks = models.CharField(max_length=255, blank=True)

    class Meta:
        abstract = True
        ordering = ['id']


class PricedLine(Line):
    unit_price = models.DecimalField(max_digits=14, decimal_places=4, default=ZERO)
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=ZERO)
    tax_rate = models.ForeignKey('Organization.TaxRate', null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    tax_percent = models.DecimalField(max_digits=5, decimal_places=2, default=ZERO)
    line_net = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)
    line_tax = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)
    line_total = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)

    class Meta:
        abstract = True
        ordering = ['id']


