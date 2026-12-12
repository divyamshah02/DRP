from django.conf import settings
from django.db import models

from utils.document_models import ZERO, Document
from utils.models import TenantModel


class BillOfMaterials(TenantModel):
    """The recipe for one item: what goes into `output_quantity` of it."""

    code = models.CharField(max_length=30)
    name = models.CharField(max_length=200)
    item = models.ForeignKey('Inventory.Item', on_delete=models.PROTECT, related_name='+', help_text='The finished item this makes.')
    output_quantity = models.DecimalField(max_digits=14, decimal_places=3, default=1, help_text='How many the quantities below make.')
    notes = models.TextField(blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'Bills of materials'
        constraints = [models.UniqueConstraint(fields=['organization', 'code'], name='uniq_bom_code')]

    def __str__(self):
        return f'{self.code} {self.name}'


class BomLine(models.Model):
    bom = models.ForeignKey(BillOfMaterials, on_delete=models.CASCADE, related_name='lines')
    item = models.ForeignKey('Inventory.Item', on_delete=models.PROTECT, related_name='+')
    quantity = models.DecimalField(max_digits=14, decimal_places=4)
    scrap_percent = models.DecimalField(max_digits=5, decimal_places=2, default=ZERO, help_text='Extra to allow for waste.')
    remarks = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['id']


class WorkOrder(Document):
    DRAFT, RELEASED, IN_PROGRESS, COMPLETED, CANCELLED = 'draft', 'released', 'in_progress', 'completed', 'cancelled'
    STATUS_CHOICES = [(DRAFT, 'Draft'), (RELEASED, 'Released'), (IN_PROGRESS, 'In progress'), (COMPLETED, 'Completed'), (CANCELLED, 'Cancelled')]
    OPEN = (RELEASED, IN_PROGRESS)

    bom = models.ForeignKey(BillOfMaterials, on_delete=models.PROTECT, related_name='work_orders')
    item = models.ForeignKey('Inventory.Item', on_delete=models.PROTECT, related_name='+')
    quantity = models.DecimalField(max_digits=14, decimal_places=3)
    produced_quantity = models.DecimalField(max_digits=14, decimal_places=3, default=ZERO)
    scrapped_quantity = models.DecimalField(max_digits=14, decimal_places=3, default=ZERO)
    planned_start = models.DateField(null=True, blank=True)
    due_date = models.DateField(null=True, blank=True)
    source_warehouse = models.ForeignKey('Inventory.Warehouse', on_delete=models.PROTECT, related_name='+', help_text='Where the materials come from.')
    target_warehouse = models.ForeignKey('Inventory.Warehouse', on_delete=models.PROTECT, related_name='+', help_text='Where the finished goods go.')
    reference = models.CharField(max_length=100, blank=True, help_text='For example the sales order this is made for.')
    material_cost = models.DecimalField(max_digits=16, decimal_places=4, default=ZERO)
    absorbed_cost = models.DecimalField(max_digits=16, decimal_places=4, default=ZERO)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-id']
        constraints = [models.UniqueConstraint(fields=['organization', 'number'], name='uniq_wo_number')]

    @property
    def remaining_quantity(self):
        return self.quantity - self.produced_quantity - self.scrapped_quantity

    def __str__(self):
        return self.number


class WorkOrderLine(models.Model):
    work_order = models.ForeignKey(WorkOrder, on_delete=models.CASCADE, related_name='lines')
    item = models.ForeignKey('Inventory.Item', on_delete=models.PROTECT, related_name='+')
    required_quantity = models.DecimalField(max_digits=14, decimal_places=3)
    issued_quantity = models.DecimalField(max_digits=14, decimal_places=3, default=ZERO)
    issued_cost = models.DecimalField(max_digits=16, decimal_places=4, default=ZERO)

    class Meta:
        ordering = ['id']

    @property
    def outstanding(self):
        return self.required_quantity - self.issued_quantity


class WorkOrderEvent(models.Model):
    """What happened on a work order: materials issued, goods produced."""

    ISSUE, OUTPUT, COMPLETE = 'issue', 'output', 'complete'
    work_order = models.ForeignKey(WorkOrder, on_delete=models.CASCADE, related_name='events')
    kind = models.CharField(max_length=10)
    event_date = models.DateField()
    summary = models.CharField(max_length=255)
    quantity = models.DecimalField(max_digits=14, decimal_places=3, default=ZERO)
    cost = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)
    stock_entry = models.ForeignKey('Inventory.StockEntry', null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']
