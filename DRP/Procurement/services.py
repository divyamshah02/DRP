"""Business rules for procurement documents. Views only validate the shape of a request
and call these functions; every rule that protects data lives here.

Document flows
  Purchase request : draft -> submitted -> approved | rejected -> ordered      (or cancelled)
  Vendor quotation : received -> accepted | rejected -> ordered
  Purchase order   : draft -> approved -> partially_received -> received -> closed  (or cancelled)
  Goods receipt    : draft -> posted -> cancelled         (posting updates the PO and, when
                                                           Inventory is on, adds stock)
  Purchase return  : draft -> posted -> cancelled         (posting reduces stock again)
"""
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from AccessControl.services import user_can_access_branch
from Inventory import services as stock
from Inventory.models import Warehouse
from Organization.models import Department
from Organization.numbering import next_number
from utils import approvals
from utils import events
from utils.exceptions import ServiceError

from .models import (
    GoodsReceipt, GoodsReceiptLine, PurchaseOrder, PurchaseOrderLine, PurchaseRequest, PurchaseRequestLine,
    PurchaseReturn, PurchaseReturnLine, Vendor, VendorContact, VendorQuotation, VendorQuotationLine,
)

from utils.doc_services import (  # noqa: F401
    CENT, Q3, Q4, ZERO, apply_totals as _apply_totals, clean_lines as _clean_lines, inventory_enabled,
    money as _money, quantity as _quantity, require_status as _require_status, set_fields as _set_fields,
    store_lines as _store_lines,
)


# ---------------------------------------------------------------------------
# Lookups that keep every reference inside the organization
# ---------------------------------------------------------------------------
def _vendor(organization, vendor_id):
    vendor = Vendor.objects.filter(organization=organization, pk=vendor_id, active=True).first()
    if vendor is None:
        raise ServiceError('Vendor not found.', 404)
    return vendor


def _department(organization, department_id):
    if not department_id:
        return None
    department = Department.objects.filter(organization=organization, pk=department_id, active=True).first()
    if department is None:
        raise ServiceError('Department not found.', 404)
    return department


def _warehouse(organization, user, warehouse_id):
    if not warehouse_id:
        return None
    if not inventory_enabled(organization):
        raise ServiceError('Inventory is not enabled, so warehouses cannot be used.')
    warehouse = Warehouse.objects.filter(organization=organization, pk=warehouse_id, active=True).select_related('branch').first()
    if warehouse is None:
        raise ServiceError('Warehouse not found.', 404)
    if not user_can_access_branch(user, warehouse.branch):
        raise ServiceError(f'You do not have access to {warehouse.name}.', 403)
    return warehouse


# ---------------------------------------------------------------------------
# Vendors
# ---------------------------------------------------------------------------
def next_vendor_code(organization):
    return next_number(organization, 'procurement.vendor', 'V', yearly=False)


@transaction.atomic
def save_contact(vendor, data, contact=None):
    if contact is None:
        contact = VendorContact(vendor=vendor)
    for field in ('name', 'designation', 'email', 'phone'):
        if field in data:
            setattr(contact, field, data[field] or '')
    if 'is_primary' in data:
        contact.is_primary = bool(data['is_primary'])
    if not contact.name:
        raise ServiceError('Enter the contact name.')
    contact.save()
    if contact.is_primary:  # only one primary contact per vendor
        vendor.contacts.exclude(pk=contact.pk).update(is_primary=False)
    return contact


# ---------------------------------------------------------------------------
# Purchase requests
# ---------------------------------------------------------------------------
@transaction.atomic
def create_request(organization, user, data):
    lines = _clean_lines(organization, data.get('lines'), priced=False)
    request_date = data.get('request_date') or timezone.localdate()
    purchase_request = PurchaseRequest.objects.create(
        organization=organization, number=next_number(organization, 'procurement.request', 'PR', request_date),
        status=PurchaseRequest.DRAFT, created_by=user, request_date=request_date,
        required_by=data.get('required_by'), department=_department(organization, data.get('department_id')),
        purpose=data.get('purpose', ''), notes=data.get('notes', ''),
    )
    _store_lines(PurchaseRequestLine, 'request', purchase_request, lines)
    return purchase_request


@transaction.atomic
def update_request(purchase_request, user, data):
    purchase_request = PurchaseRequest.objects.select_for_update().get(pk=purchase_request.pk)
    _require_status(purchase_request, (PurchaseRequest.DRAFT,), 'edited')
    _set_fields(purchase_request, data, ('request_date', 'required_by', 'purpose', 'notes'))
    if 'department_id' in data:
        purchase_request.department = _department(purchase_request.organization, data['department_id'])
    purchase_request.save()
    if 'lines' in data:
        _store_lines(PurchaseRequestLine, 'request', purchase_request,
                     _clean_lines(purchase_request.organization, data['lines'], priced=False))
    return purchase_request


@transaction.atomic
def submit_request(purchase_request, user):
    purchase_request = PurchaseRequest.objects.select_for_update().get(pk=purchase_request.pk)
    _require_status(purchase_request, (PurchaseRequest.DRAFT,), 'submitted')
    purchase_request.status = PurchaseRequest.SUBMITTED
    purchase_request.save(update_fields=['status', 'updated_at'])
    events.emit('procurement.request_submitted', purchase_request=purchase_request, user=user)
    return purchase_request


@transaction.atomic
def decide_request(purchase_request, user, approve, note=''):
    purchase_request = PurchaseRequest.objects.select_for_update().get(pk=purchase_request.pk)
    _require_status(purchase_request, (PurchaseRequest.SUBMITTED,), 'approved or rejected')
    if approve:
        approvals.gate('procurement.request', purchase_request, user)
    purchase_request.status = PurchaseRequest.APPROVED if approve else PurchaseRequest.REJECTED
    purchase_request.decided_by, purchase_request.decided_at = user, timezone.now()
    purchase_request.decision_note = (note or '')[:255]
    purchase_request.save()
    return purchase_request


@transaction.atomic
def cancel_request(purchase_request, user):
    purchase_request = PurchaseRequest.objects.select_for_update().get(pk=purchase_request.pk)
    _require_status(purchase_request, (PurchaseRequest.DRAFT, PurchaseRequest.SUBMITTED, PurchaseRequest.APPROVED), 'cancelled')
    purchase_request.status = PurchaseRequest.CANCELLED
    purchase_request.save(update_fields=['status', 'updated_at'])
    return purchase_request


@transaction.atomic
def order_from_request(purchase_request, user, vendor_id):
    """Turns an approved request into a draft purchase order for the chosen vendor."""
    purchase_request = PurchaseRequest.objects.select_for_update().get(pk=purchase_request.pk)
    _require_status(purchase_request, (PurchaseRequest.APPROVED,), 'turned into an order')
    vendor = _vendor(purchase_request.organization, vendor_id)
    lines = [{
        'item_id': line.item_id, 'description': line.description, 'unit': line.unit,
        'quantity': line.quantity, 'remarks': line.remarks,
    } for line in purchase_request.lines.all()]
    order = create_order(purchase_request.organization, user, {
        'vendor_id': vendor.pk, 'request': purchase_request, 'lines': lines,
        'expected_date': purchase_request.required_by, 'notes': purchase_request.notes,
    })
    purchase_request.status = PurchaseRequest.ORDERED
    purchase_request.save(update_fields=['status', 'updated_at'])
    return order


# ---------------------------------------------------------------------------
# Vendor quotations
# ---------------------------------------------------------------------------
@transaction.atomic
def create_quotation(organization, user, data):
    vendor = _vendor(organization, data.get('vendor_id'))
    lines = _clean_lines(organization, data.get('lines'), priced=True)
    quotation_date = data.get('quotation_date') or timezone.localdate()
    quotation = VendorQuotation(
        organization=organization, number=next_number(organization, 'procurement.quotation', 'VQ', quotation_date),
        status=VendorQuotation.RECEIVED, created_by=user, vendor=vendor, quotation_date=quotation_date,
        valid_until=data.get('valid_until'), reference=data.get('reference', ''), notes=data.get('notes', ''),
    )
    _apply_totals(quotation, lines)
    quotation.save()
    _store_lines(VendorQuotationLine, 'quotation', quotation, lines)
    return quotation


@transaction.atomic
def update_quotation(quotation, user, data):
    quotation = VendorQuotation.objects.select_for_update().get(pk=quotation.pk)
    _require_status(quotation, (VendorQuotation.RECEIVED,), 'edited')
    _set_fields(quotation, data, ('quotation_date', 'valid_until', 'reference', 'notes'))
    if 'vendor_id' in data:
        quotation.vendor = _vendor(quotation.organization, data['vendor_id'])
    if 'lines' in data:
        lines = _clean_lines(quotation.organization, data['lines'], priced=True)
        _apply_totals(quotation, lines)
        _store_lines(VendorQuotationLine, 'quotation', quotation, lines)
    quotation.save()
    return quotation


@transaction.atomic
def decide_quotation(quotation, user, accept):
    quotation = VendorQuotation.objects.select_for_update().get(pk=quotation.pk)
    _require_status(quotation, (VendorQuotation.RECEIVED,), 'accepted or rejected')
    quotation.status = VendorQuotation.ACCEPTED if accept else VendorQuotation.REJECTED
    quotation.save(update_fields=['status', 'updated_at'])
    return quotation


@transaction.atomic
def order_from_quotation(quotation, user):
    quotation = VendorQuotation.objects.select_for_update().get(pk=quotation.pk)
    _require_status(quotation, (VendorQuotation.ACCEPTED,), 'turned into an order')
    lines = [{
        'item_id': line.item_id, 'description': line.description, 'unit': line.unit, 'quantity': line.quantity,
        'unit_price': line.unit_price, 'discount_percent': line.discount_percent,
        'tax_rate_id': line.tax_rate_id if line.tax_rate and line.tax_rate.active else None, 'remarks': line.remarks,
    } for line in quotation.lines.select_related('tax_rate')]
    order = create_order(quotation.organization, user, {
        'vendor_id': quotation.vendor_id, 'quotation': quotation, 'request': quotation.request,
        'reference': quotation.reference, 'lines': lines, 'notes': quotation.notes,
    })
    quotation.status = VendorQuotation.ORDERED
    quotation.save(update_fields=['status', 'updated_at'])
    return order


# ---------------------------------------------------------------------------
# Purchase orders
# ---------------------------------------------------------------------------
@transaction.atomic
def create_order(organization, user, data):
    vendor = _vendor(organization, data.get('vendor_id'))
    lines = _clean_lines(organization, data.get('lines'), priced=True)
    order_date = data.get('order_date') or timezone.localdate()
    order = PurchaseOrder(
        organization=organization, number=next_number(organization, 'procurement.order', 'PO', order_date),
        status=PurchaseOrder.DRAFT, created_by=user, vendor=vendor, order_date=order_date,
        expected_date=data.get('expected_date'), reference=data.get('reference', ''), notes=data.get('notes', ''),
        delivery_warehouse=_warehouse(organization, user, data.get('delivery_warehouse_id')),
        payment_terms_days=data.get('payment_terms_days', vendor.payment_terms_days),
        request=data.get('request'), quotation=data.get('quotation'),
    )
    _apply_totals(order, lines)
    order.save()
    _store_lines(PurchaseOrderLine, 'order', order, lines)
    return order


@transaction.atomic
def update_order(order, user, data):
    order = PurchaseOrder.objects.select_for_update().get(pk=order.pk)
    _require_status(order, (PurchaseOrder.DRAFT,), 'edited')
    _set_fields(order, data, ('order_date', 'expected_date', 'reference', 'notes', 'payment_terms_days'))
    if 'vendor_id' in data:
        order.vendor = _vendor(order.organization, data['vendor_id'])
    if 'delivery_warehouse_id' in data:
        order.delivery_warehouse = _warehouse(order.organization, user, data['delivery_warehouse_id'])
    if 'lines' in data:
        lines = _clean_lines(order.organization, data['lines'], priced=True)
        _apply_totals(order, lines)
        _store_lines(PurchaseOrderLine, 'order', order, lines)
    order.save()
    return order


@transaction.atomic
def approve_order(order, user):
    order = PurchaseOrder.objects.select_for_update().get(pk=order.pk)
    _require_status(order, (PurchaseOrder.DRAFT,), 'approved')
    approvals.gate('procurement.order', order, user)
    order.status, order.approved_by, order.approved_at = PurchaseOrder.APPROVED, user, timezone.now()
    order.save()
    return order


@transaction.atomic
def cancel_order(order, user):
    order = PurchaseOrder.objects.select_for_update().get(pk=order.pk)
    _require_status(order, (PurchaseOrder.DRAFT, PurchaseOrder.APPROVED), 'cancelled')
    if order.receipts.filter(status=GoodsReceipt.POSTED).exists():
        raise ServiceError('Goods have already been received against this order. Close it instead.')
    order.status = PurchaseOrder.CANCELLED
    order.save(update_fields=['status', 'updated_at'])
    return order


@transaction.atomic
def close_order(order, user):
    order = PurchaseOrder.objects.select_for_update().get(pk=order.pk)
    _require_status(order, (PurchaseOrder.APPROVED, PurchaseOrder.PARTIAL, PurchaseOrder.RECEIVED), 'closed')
    order.status = PurchaseOrder.CLOSED
    order.save(update_fields=['status', 'updated_at'])
    return order


def refresh_order_status(order):
    """Received / partially received follows from what goods receipts have posted."""
    if order.status not in (PurchaseOrder.APPROVED, PurchaseOrder.PARTIAL, PurchaseOrder.RECEIVED):
        return
    lines = list(order.lines.all())
    if all(line.received_quantity >= line.quantity for line in lines):
        status = PurchaseOrder.RECEIVED
    elif any(line.received_quantity > 0 for line in lines):
        status = PurchaseOrder.PARTIAL
    else:
        status = PurchaseOrder.APPROVED
    if status != order.status:
        order.status = status
        order.save(update_fields=['status', 'updated_at'])


# ---------------------------------------------------------------------------
# Goods receipts
# ---------------------------------------------------------------------------
def _net_unit_cost(order_line):
    return (order_line.unit_price * (1 - order_line.discount_percent / 100)).quantize(Q4)


def _clean_receipt_lines(order, lines):
    if not lines:
        raise ServiceError('Add at least one line.')
    order_lines = {line.pk: line for line in order.lines.select_related('item')}
    cleaned = []
    for number, line in enumerate(lines, 1):
        order_line = order_lines.get(line.get('order_line_id'))
        if order_line is None:
            raise ServiceError(f'Line {number}: that line is not on purchase order {order.number}.', 404)
        quantity = _quantity(line.get('quantity'))
        if quantity <= 0:
            raise ServiceError(f'Line {number}: the quantity must be more than zero.')
        cleaned.append({
            'order_line': order_line, 'item': order_line.item, 'description': order_line.description,
            'unit': order_line.unit, 'quantity': quantity, 'unit_cost': _net_unit_cost(order_line),
            'batch_number': (line.get('batch_number') or '').strip()[:50], 'expiry_date': line.get('expiry_date'),
            'remarks': (line.get('remarks') or '')[:255],
        })
    return cleaned


@transaction.atomic
def create_receipt(organization, user, data):
    order = PurchaseOrder.objects.filter(organization=organization, pk=data.get('purchase_order_id')).first()
    if order is None:
        raise ServiceError('Purchase order not found.', 404)
    if order.status not in PurchaseOrder.RECEIVABLE:
        raise ServiceError(f'{order.number} is {order.get_status_display().lower()}. Only approved orders can receive goods.')
    lines = _clean_receipt_lines(order, data.get('lines'))
    receipt_date = data.get('receipt_date') or timezone.localdate()
    receipt = GoodsReceipt.objects.create(
        organization=organization, number=next_number(organization, 'procurement.receipt', 'GRN', receipt_date),
        status=GoodsReceipt.DRAFT, created_by=user, purchase_order=order, vendor=order.vendor,
        receipt_date=receipt_date, delivery_note=data.get('delivery_note', ''), notes=data.get('notes', ''),
        warehouse=_warehouse(organization, user, data.get('warehouse_id') or order.delivery_warehouse_id),
    )
    GoodsReceiptLine.objects.bulk_create([GoodsReceiptLine(receipt=receipt, **line) for line in lines])
    return receipt


@transaction.atomic
def update_receipt(receipt, user, data):
    receipt = GoodsReceipt.objects.select_for_update().get(pk=receipt.pk)
    _require_status(receipt, (GoodsReceipt.DRAFT,), 'edited')
    _set_fields(receipt, data, ('receipt_date', 'delivery_note', 'notes'))
    if 'warehouse_id' in data:
        receipt.warehouse = _warehouse(receipt.organization, user, data['warehouse_id'])
    receipt.save()
    if 'lines' in data:
        receipt.lines.all().delete()
        GoodsReceiptLine.objects.bulk_create(
            [GoodsReceiptLine(receipt=receipt, **line) for line in _clean_receipt_lines(receipt.purchase_order, data['lines'])])
    return receipt


@transaction.atomic
def post_receipt(receipt, user):
    receipt = GoodsReceipt.objects.select_for_update().get(pk=receipt.pk)
    _require_status(receipt, (GoodsReceipt.DRAFT,), 'posted')
    order = PurchaseOrder.objects.select_for_update().get(pk=receipt.purchase_order_id)
    if order.status not in PurchaseOrder.RECEIVABLE:
        raise ServiceError(f'{order.number} is {order.get_status_display().lower()}. Only approved orders can receive goods.')

    lines = list(receipt.lines.select_related('item', 'order_line'))
    locked = {l.pk: l for l in PurchaseOrderLine.objects.select_for_update().filter(order=order)}
    for line in lines:
        order_line = locked[line.order_line_id]
        if line.quantity > order_line.quantity - order_line.received_quantity:
            raise ServiceError(f'"{line.description}": only {order_line.quantity - order_line.received_quantity} '
                               f'{line.unit} still to receive on {order.number}.')
        order_line.received_quantity += line.quantity
        order_line.save(update_fields=['received_quantity'])

    stock_lines = [l for l in lines if l.item_id]
    if stock_lines and inventory_enabled(receipt.organization):
        if receipt.warehouse_id is None:
            raise ServiceError('Choose the receiving warehouse so the stock can be added.')
        entry = stock.create_and_post_entry(receipt.organization, user, {
            'entry_type': 'inward', 'to_warehouse_id': receipt.warehouse_id, 'entry_date': receipt.receipt_date,
            'reference': receipt.number, 'remarks': f'Goods receipt {receipt.number} for {order.number}',
            'source_type': 'procurement.grn', 'source_id': receipt.pk,
            'lines': [{'item_id': l.item_id, 'quantity': l.quantity, 'unit_cost': l.unit_cost,
                       'batch_number': l.batch_number, 'expiry_date': l.expiry_date} for l in stock_lines],
        })
        receipt.stock_entry = entry

    receipt.status, receipt.posted_by, receipt.posted_at = GoodsReceipt.POSTED, user, timezone.now()
    receipt.save()
    refresh_order_status(order)
    events.emit('procurement.receipt_posted', receipt=receipt, user=user)
    return receipt


@transaction.atomic
def cancel_receipt(receipt, user):
    receipt = GoodsReceipt.objects.select_for_update().get(pk=receipt.pk)
    _require_status(receipt, (GoodsReceipt.DRAFT, GoodsReceipt.POSTED), 'cancelled')
    was_posted = receipt.status == GoodsReceipt.POSTED

    if was_posted:
        if receipt.lines.filter(returned_quantity__gt=0).exists():
            raise ServiceError('Part of this receipt was returned to the vendor. Cancel the purchase return first.')
        if receipt.stock_entry_id:
            stock.cancel_entry(receipt.stock_entry, user)
        order = PurchaseOrder.objects.select_for_update().get(pk=receipt.purchase_order_id)
        locked = {l.pk: l for l in PurchaseOrderLine.objects.select_for_update().filter(order=order)}
        for line in receipt.lines.all():
            order_line = locked[line.order_line_id]
            order_line.received_quantity -= line.quantity
            order_line.save(update_fields=['received_quantity'])
        refresh_order_status(order)

    receipt.status = GoodsReceipt.CANCELLED
    receipt.save(update_fields=['status', 'updated_at'])
    if was_posted:
        events.emit('procurement.receipt_cancelled', receipt=receipt, user=user)
    return receipt


# ---------------------------------------------------------------------------
# Purchase returns
# ---------------------------------------------------------------------------
def _clean_return_lines(receipt, lines):
    if not lines:
        raise ServiceError('Add at least one line.')
    receipt_lines = {line.pk: line for line in receipt.lines.all()}
    cleaned = []
    for number, line in enumerate(lines, 1):
        receipt_line = receipt_lines.get(line.get('receipt_line_id'))
        if receipt_line is None:
            raise ServiceError(f'Line {number}: that line is not on goods receipt {receipt.number}.', 404)
        quantity = _quantity(line.get('quantity'))
        if quantity <= 0:
            raise ServiceError(f'Line {number}: the quantity must be more than zero.')
        cleaned.append({'receipt_line': receipt_line, 'quantity': quantity, 'remarks': (line.get('remarks') or '')[:255]})
    return cleaned


@transaction.atomic
def create_return(organization, user, data):
    receipt = GoodsReceipt.objects.filter(organization=organization, pk=data.get('receipt_id')).first()
    if receipt is None:
        raise ServiceError('Goods receipt not found.', 404)
    if receipt.status != GoodsReceipt.POSTED:
        raise ServiceError('Only posted goods receipts can be returned.')
    lines = _clean_return_lines(receipt, data.get('lines'))
    return_date = data.get('return_date') or timezone.localdate()
    purchase_return = PurchaseReturn.objects.create(
        organization=organization, number=next_number(organization, 'procurement.return', 'PRT', return_date),
        status=PurchaseReturn.DRAFT, created_by=user, receipt=receipt, vendor=receipt.vendor,
        return_date=return_date, reason=data.get('reason', ''), notes=data.get('notes', ''),
    )
    PurchaseReturnLine.objects.bulk_create([PurchaseReturnLine(purchase_return=purchase_return, **line) for line in lines])
    return purchase_return


@transaction.atomic
def update_return(purchase_return, user, data):
    purchase_return = PurchaseReturn.objects.select_for_update().get(pk=purchase_return.pk)
    _require_status(purchase_return, (PurchaseReturn.DRAFT,), 'edited')
    _set_fields(purchase_return, data, ('return_date', 'reason', 'notes'))
    purchase_return.save()
    if 'lines' in data:
        purchase_return.lines.all().delete()
        PurchaseReturnLine.objects.bulk_create([
            PurchaseReturnLine(purchase_return=purchase_return, **line)
            for line in _clean_return_lines(purchase_return.receipt, data['lines'])])
    return purchase_return


@transaction.atomic
def post_return(purchase_return, user):
    purchase_return = PurchaseReturn.objects.select_for_update().get(pk=purchase_return.pk)
    _require_status(purchase_return, (PurchaseReturn.DRAFT,), 'posted')
    receipt = GoodsReceipt.objects.select_for_update().get(pk=purchase_return.receipt_id)
    if receipt.status != GoodsReceipt.POSTED:
        raise ServiceError(f'{receipt.number} is no longer posted.')
    order = PurchaseOrder.objects.select_for_update().get(pk=receipt.purchase_order_id)
    locked_order_lines = {l.pk: l for l in PurchaseOrderLine.objects.select_for_update().filter(order=order)}
    locked_receipt_lines = {l.pk: l for l in GoodsReceiptLine.objects.select_for_update().filter(receipt=receipt)}

    stock_lines = []
    for line in purchase_return.lines.all():
        receipt_line = locked_receipt_lines[line.receipt_line_id]
        available = receipt_line.quantity - receipt_line.returned_quantity
        if line.quantity > available:
            raise ServiceError(f'"{receipt_line.description}": only {available} {receipt_line.unit} can still be returned.')
        receipt_line.returned_quantity += line.quantity
        receipt_line.save(update_fields=['returned_quantity'])
        order_line = locked_order_lines[receipt_line.order_line_id]
        order_line.received_quantity -= line.quantity
        order_line.save(update_fields=['received_quantity'])
        if receipt_line.item_id:
            stock_lines.append({'item_id': receipt_line.item_id, 'quantity': line.quantity,
                                'batch_number': receipt_line.batch_number})

    if stock_lines and receipt.stock_entry_id:
        purchase_return.stock_entry = stock.create_and_post_entry(purchase_return.organization, user, {
            'entry_type': 'outward', 'from_warehouse_id': receipt.warehouse_id, 'entry_date': purchase_return.return_date,
            'reason': 'Purchase return', 'reference': purchase_return.number,
            'remarks': f'Purchase return {purchase_return.number} for {receipt.number}',
            'source_type': 'procurement.return', 'source_id': purchase_return.pk, 'lines': stock_lines,
        })

    purchase_return.status, purchase_return.posted_by, purchase_return.posted_at = PurchaseReturn.POSTED, user, timezone.now()
    purchase_return.save()
    refresh_order_status(order)
    events.emit('procurement.return_posted', purchase_return=purchase_return, user=user)
    return purchase_return


@transaction.atomic
def cancel_return(purchase_return, user):
    purchase_return = PurchaseReturn.objects.select_for_update().get(pk=purchase_return.pk)
    _require_status(purchase_return, (PurchaseReturn.DRAFT, PurchaseReturn.POSTED), 'cancelled')
    was_posted = purchase_return.status == PurchaseReturn.POSTED

    if was_posted:
        if purchase_return.stock_entry_id:
            stock.cancel_entry(purchase_return.stock_entry, user)
        receipt = purchase_return.receipt
        order = PurchaseOrder.objects.select_for_update().get(pk=receipt.purchase_order_id)
        for line in purchase_return.lines.select_related('receipt_line__order_line'):
            receipt_line = GoodsReceiptLine.objects.select_for_update().get(pk=line.receipt_line_id)
            receipt_line.returned_quantity -= line.quantity
            receipt_line.save(update_fields=['returned_quantity'])
            order_line = PurchaseOrderLine.objects.select_for_update().get(pk=receipt_line.order_line_id)
            order_line.received_quantity += line.quantity
            order_line.save(update_fields=['received_quantity'])
        refresh_order_status(order)

    purchase_return.status = PurchaseReturn.CANCELLED
    purchase_return.save(update_fields=['status', 'updated_at'])
    if was_posted:
        events.emit('procurement.return_cancelled', purchase_return=purchase_return, user=user)
    return purchase_return
