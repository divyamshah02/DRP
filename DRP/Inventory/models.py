from django.conf import settings
from django.db import models

from utils.models import TenantModel


class Category(TenantModel):
    name = models.CharField(max_length=100)
    description = models.CharField(max_length=255, blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'Categories'
        constraints = [
            models.UniqueConstraint(fields=['organization', 'name'], name='uniq_inv_category_name'),
        ]

    def __str__(self):
        return self.name


class Item(TenantModel):
    """Something the organization stocks. Quantities live in StockBalance, not here."""

    sku = models.CharField(max_length=50)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    category = models.ForeignKey(Category, null=True, blank=True, on_delete=models.PROTECT, related_name='items')
    unit = models.CharField(max_length=20, default='pcs')
    track_batches = models.BooleanField(default=False)
    sale_price = models.DecimalField(max_digits=14, decimal_places=4, default=0,
                                     help_text='Default price on sales documents. 0 means enter it each time.')
    reorder_level = models.DecimalField(max_digits=14, decimal_places=3, default=0,
                                        help_text='Total stock at or below this is reported as low. 0 turns it off.')
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['sku']
        constraints = [
            models.UniqueConstraint(fields=['organization', 'sku'], name='uniq_inv_item_sku'),
        ]

    def __str__(self):
        return f'{self.sku} - {self.name}'


class Warehouse(TenantModel):
    name = models.CharField(max_length=150)
    code = models.CharField(max_length=20)
    branch = models.ForeignKey('Organization.Branch', null=True, blank=True, on_delete=models.PROTECT,
                               related_name='warehouses')
    address = models.CharField(max_length=255, blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(fields=['organization', 'code'], name='uniq_inv_warehouse_code'),
        ]

    def __str__(self):
        return f'{self.name} ({self.code})'


class Batch(TenantModel):
    """A batch or lot reference of an item (only for items that track batches)."""

    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name='batches')
    batch_number = models.CharField(max_length=50)
    expiry_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ['item', 'batch_number']
        verbose_name_plural = 'Batches'
        constraints = [
            models.UniqueConstraint(fields=['organization', 'item', 'batch_number'], name='uniq_inv_batch'),
        ]

    def __str__(self):
        return f'{self.item.sku} / {self.batch_number}'


class StockEntry(TenantModel):
    """A stock document: inward, outward, transfer or adjustment.

    draft -> posted (stock changes) -> cancelled (stock changes are reversed).
    Other modules create entries through Inventory.services, never by writing balances."""

    INWARD, OUTWARD, TRANSFER, ADJUSTMENT = 'inward', 'outward', 'transfer', 'adjustment'
    TYPE_CHOICES = [(INWARD, 'Stock inward'), (OUTWARD, 'Stock outward'), (TRANSFER, 'Warehouse transfer'),
                    (ADJUSTMENT, 'Stock adjustment')]
    DRAFT, POSTED, CANCELLED = 'draft', 'posted', 'cancelled'
    STATUS_CHOICES = [(DRAFT, 'Draft'), (POSTED, 'Posted'), (CANCELLED, 'Cancelled')]

    entry_type = models.CharField(max_length=12, choices=TYPE_CHOICES)
    number = models.CharField(max_length=30)
    entry_date = models.DateField()
    # inward and adjustment use to_warehouse; outward uses from_warehouse; transfer uses both
    from_warehouse = models.ForeignKey(Warehouse, null=True, blank=True, on_delete=models.PROTECT, related_name='entries_out')
    to_warehouse = models.ForeignKey(Warehouse, null=True, blank=True, on_delete=models.PROTECT, related_name='entries_in')
    reason = models.CharField(max_length=100, blank=True)
    reference = models.CharField(max_length=100, blank=True)
    source_type = models.CharField(max_length=50, blank=True, help_text='Set when another module created this entry.')
    source_id = models.PositiveIntegerField(null=True, blank=True)
    remarks = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=DRAFT)

    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    posted_at = models.DateTimeField(null=True, blank=True)
    posted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='+')

    class Meta:
        ordering = ['-entry_date', '-id']
        verbose_name_plural = 'Stock entries'
        constraints = [
            models.UniqueConstraint(fields=['organization', 'number'], name='uniq_inv_entry_number'),
        ]

    def __str__(self):
        return self.number


class StockEntryLine(models.Model):
    """One item on a stock entry. Adjustment quantities are signed (+ adds, - removes)."""

    entry = models.ForeignKey(StockEntry, on_delete=models.CASCADE, related_name='lines')
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name='entry_lines')
    quantity = models.DecimalField(max_digits=14, decimal_places=3)
    unit_cost = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    batch_number = models.CharField(max_length=50, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    remarks = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['id']


class StockMovement(TenantModel):
    """The stock ledger: one signed row per change of stock. Written only when an entry is
    posted or cancelled, and never edited. Balances are always derivable from these rows."""

    INWARD, OUTWARD, TRANSFER_IN, TRANSFER_OUT, ADJUSTMENT = 'inward', 'outward', 'transfer_in', 'transfer_out', 'adjustment'
    TYPE_CHOICES = [(INWARD, 'Inward'), (OUTWARD, 'Outward'), (TRANSFER_IN, 'Transfer in'),
                    (TRANSFER_OUT, 'Transfer out'), (ADJUSTMENT, 'Adjustment')]

    entry = models.ForeignKey(StockEntry, on_delete=models.PROTECT, related_name='movements')
    line = models.ForeignKey(StockEntryLine, null=True, on_delete=models.PROTECT, related_name='movements')
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name='movements')
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name='movements')
    batch = models.ForeignKey(Batch, null=True, blank=True, on_delete=models.PROTECT, related_name='movements')
    movement_type = models.CharField(max_length=12, choices=TYPE_CHOICES)
    movement_date = models.DateField()
    quantity = models.DecimalField(max_digits=14, decimal_places=3, help_text='Positive adds stock, negative removes it.')
    unit_cost = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    reversal_of = models.OneToOneField('self', null=True, blank=True, on_delete=models.PROTECT, related_name='reversed_by')

    class Meta:
        ordering = ['-movement_date', '-id']
        indexes = [
            models.Index(fields=['organization', 'item', 'warehouse']),
            models.Index(fields=['organization', 'movement_date']),
        ]

    @property
    def value(self):
        return self.quantity * self.unit_cost


class StockBalance(TenantModel):
    """Quantity on hand and weighted average cost of an item in a warehouse. A fast copy of
    what the ledger says; rebuild_stock_balances checks and repairs it."""

    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name='balances')
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name='balances')
    quantity = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    avg_cost = models.DecimalField(max_digits=14, decimal_places=4, default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['organization', 'item', 'warehouse'], name='uniq_inv_balance'),
        ]

    @property
    def value(self):
        return self.quantity * self.avg_cost


class BatchBalance(TenantModel):
    """Quantity of one batch in one warehouse (items that track batches only)."""

    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name='batch_balances')
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name='batch_balances')
    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, related_name='balances')
    quantity = models.DecimalField(max_digits=14, decimal_places=3, default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['organization', 'item', 'warehouse', 'batch'], name='uniq_inv_batch_balance'),
        ]
