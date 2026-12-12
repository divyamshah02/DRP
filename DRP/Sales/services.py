"""Business rules for sales documents. Views only validate the shape of a request and call
these functions; every rule that protects data lives here.

Document flows
  Quotation : draft -> sent -> accepted | rejected -> ordered              (or cancelled)
  Order     : draft -> confirmed -> partially_delivered -> delivered -> closed   (or cancelled)
  Delivery  : draft -> posted -> cancelled    (posting counts the order's delivered quantity and,
                                               when Inventory is on, takes the stock out)
  Return    : draft -> posted -> cancelled    (goods back from a customer: stock goes back in and
                                               the order's delivered quantity drops)
  Invoice   : draft -> issued -> partially_paid -> paid | fully credited    (or cancelled)
              An invoice can bill an order (up to what is not yet invoiced) or stand alone.
  Credit note: draft -> issued -> cancelled    (issuing lowers what the customer owes on the invoice;
                                               a customer who already paid is left owed a refund)
"""
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from AccessControl.services import user_can_access_branch
from Inventory import services as stock
from Inventory.models import Warehouse
from Organization.numbering import next_number
from utils import approvals
from utils.doc_services import (
    ZERO, apply_totals as _apply_totals, clean_lines as _clean_lines, inventory_enabled, money as _money,
    quantity as _quantity, require_status as _require_status, set_fields as _set_fields, store_lines as _store_lines,
)
from utils import events
from utils.exceptions import ServiceError

from .models import (
    CreditNote, CreditNoteLine, Customer, CustomerContact, Delivery, DeliveryLine, InvoicePayment, SalesInvoice,
    SalesInvoiceLine, SalesOrder, SalesOrderLine, SalesQuotation, SalesQuotationLine, SalesReturn, SalesReturnLine,
)


# ---------------------------------------------------------------------------
# Lookups that keep every reference inside the organization
# ---------------------------------------------------------------------------
def _customer(organization, customer_id):
    customer = Customer.objects.filter(organization=organization, pk=customer_id, active=True).first()
    if customer is None:
        raise ServiceError('Customer not found.', 404)
    return customer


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


def _lines_to_copy(lines):
    """Order or quotation lines as the input of a new document's lines."""
    return [{
        'item_id': line.item_id, 'description': line.description, 'unit': line.unit, 'quantity': line.quantity,
        'unit_price': line.unit_price, 'discount_percent': line.discount_percent,
        'tax_rate_id': line.tax_rate_id if line.tax_rate and line.tax_rate.active else None, 'remarks': line.remarks,
    } for line in lines.select_related('tax_rate')]


# ---------------------------------------------------------------------------
# Customers
# ---------------------------------------------------------------------------
def next_customer_code(organization):
    return next_number(organization, 'sales.customer', 'C', yearly=False)


@transaction.atomic
def save_contact(customer, data, contact=None):
    if contact is None:
        contact = CustomerContact(customer=customer)
    for field in ('name', 'designation', 'email', 'phone'):
        if field in data:
            setattr(contact, field, data[field] or '')
    if 'is_primary' in data:
        contact.is_primary = bool(data['is_primary'])
    if not contact.name:
        raise ServiceError('Enter the contact name.')
    contact.save()
    if contact.is_primary:  # only one primary contact per customer
        customer.contacts.exclude(pk=contact.pk).update(is_primary=False)
    return contact


# ---------------------------------------------------------------------------
# Quotations
# ---------------------------------------------------------------------------
@transaction.atomic
def create_quotation(organization, user, data):
    customer = _customer(organization, data.get('customer_id'))
    lines = _clean_lines(organization, data.get('lines'), priced=True)
    quotation_date = data.get('quotation_date') or timezone.localdate()
    quotation = SalesQuotation(
        organization=organization, number=next_number(organization, 'sales.quotation', 'QT', quotation_date),
        status=SalesQuotation.DRAFT, created_by=user, customer=customer, quotation_date=quotation_date,
        valid_until=data.get('valid_until'), reference=data.get('reference', ''), notes=data.get('notes', ''),
    )
    _apply_totals(quotation, lines)
    quotation.save()
    _store_lines(SalesQuotationLine, 'quotation', quotation, lines)
    return quotation


@transaction.atomic
def update_quotation(quotation, user, data):
    quotation = SalesQuotation.objects.select_for_update().get(pk=quotation.pk)
    _require_status(quotation, (SalesQuotation.DRAFT,), 'edited')
    _set_fields(quotation, data, ('quotation_date', 'valid_until', 'reference', 'notes'))
    if 'customer_id' in data:
        quotation.customer = _customer(quotation.organization, data['customer_id'])
    if 'lines' in data:
        lines = _clean_lines(quotation.organization, data['lines'], priced=True)
        _apply_totals(quotation, lines)
        _store_lines(SalesQuotationLine, 'quotation', quotation, lines)
    quotation.save()
    return quotation


@transaction.atomic
def send_quotation(quotation, user):
    quotation = SalesQuotation.objects.select_for_update().get(pk=quotation.pk)
    _require_status(quotation, (SalesQuotation.DRAFT,), 'sent')
    quotation.status = SalesQuotation.SENT
    quotation.save(update_fields=['status', 'updated_at'])
    return quotation


@transaction.atomic
def decide_quotation(quotation, user, accept):
    quotation = SalesQuotation.objects.select_for_update().get(pk=quotation.pk)
    _require_status(quotation, (SalesQuotation.SENT,), 'accepted or rejected')
    if accept and quotation.valid_until and quotation.valid_until < timezone.localdate():
        raise ServiceError(f'{quotation.number} expired on {quotation.valid_until}. Create a new quotation instead.')
    quotation.status = SalesQuotation.ACCEPTED if accept else SalesQuotation.REJECTED
    quotation.save(update_fields=['status', 'updated_at'])
    return quotation


@transaction.atomic
def cancel_quotation(quotation, user):
    quotation = SalesQuotation.objects.select_for_update().get(pk=quotation.pk)
    _require_status(quotation, (SalesQuotation.DRAFT, SalesQuotation.SENT, SalesQuotation.ACCEPTED), 'cancelled')
    quotation.status = SalesQuotation.CANCELLED
    quotation.save(update_fields=['status', 'updated_at'])
    return quotation


@transaction.atomic
def order_from_quotation(quotation, user):
    quotation = SalesQuotation.objects.select_for_update().get(pk=quotation.pk)
    _require_status(quotation, (SalesQuotation.ACCEPTED,), 'turned into an order')
    order = create_order(quotation.organization, user, {
        'customer_id': quotation.customer_id, 'quotation': quotation, 'reference': quotation.reference,
        'lines': _lines_to_copy(quotation.lines), 'notes': quotation.notes,
    })
    quotation.status = SalesQuotation.ORDERED
    quotation.save(update_fields=['status', 'updated_at'])
    return order


# ---------------------------------------------------------------------------
# Sales orders
# ---------------------------------------------------------------------------
@transaction.atomic
def create_order(organization, user, data):
    customer = _customer(organization, data.get('customer_id'))
    lines = _clean_lines(organization, data.get('lines'), priced=True)
    order_date = data.get('order_date') or timezone.localdate()
    order = SalesOrder(
        organization=organization, number=next_number(organization, 'sales.order', 'SO', order_date),
        status=SalesOrder.DRAFT, created_by=user, customer=customer, order_date=order_date,
        delivery_date=data.get('delivery_date'), reference=data.get('reference', ''), notes=data.get('notes', ''),
        warehouse=_warehouse(organization, user, data.get('warehouse_id')),
        payment_terms_days=data.get('payment_terms_days', customer.payment_terms_days),
        quotation=data.get('quotation'),
    )
    _apply_totals(order, lines)
    order.save()
    _store_lines(SalesOrderLine, 'order', order, lines)
    return order


@transaction.atomic
def update_order(order, user, data):
    order = SalesOrder.objects.select_for_update().get(pk=order.pk)
    _require_status(order, (SalesOrder.DRAFT,), 'edited')
    _set_fields(order, data, ('order_date', 'delivery_date', 'reference', 'notes', 'payment_terms_days'))
    if 'customer_id' in data:
        order.customer = _customer(order.organization, data['customer_id'])
    if 'warehouse_id' in data:
        order.warehouse = _warehouse(order.organization, user, data['warehouse_id'])
    if 'lines' in data:
        lines = _clean_lines(order.organization, data['lines'], priced=True)
        _apply_totals(order, lines)
        _store_lines(SalesOrderLine, 'order', order, lines)
    order.save()
    return order


@transaction.atomic
def confirm_order(order, user):
    order = SalesOrder.objects.select_for_update().get(pk=order.pk)
    _require_status(order, (SalesOrder.DRAFT,), 'confirmed')
    approvals.gate('sales.order', order, user)
    order.status, order.confirmed_by, order.confirmed_at = SalesOrder.CONFIRMED, user, timezone.now()
    order.save()
    return order


@transaction.atomic
def cancel_order(order, user):
    order = SalesOrder.objects.select_for_update().get(pk=order.pk)
    _require_status(order, (SalesOrder.DRAFT, SalesOrder.CONFIRMED), 'cancelled')
    if order.deliveries.filter(status=Delivery.POSTED).exists():
        raise ServiceError('Goods have already been delivered against this order. Close it instead.')
    if order.invoices.exclude(status=SalesInvoice.CANCELLED).exists():
        raise ServiceError('This order has invoices. Cancel them first, or close the order instead.')
    order.status = SalesOrder.CANCELLED
    order.save(update_fields=['status', 'updated_at'])
    return order


@transaction.atomic
def close_order(order, user):
    order = SalesOrder.objects.select_for_update().get(pk=order.pk)
    _require_status(order, (SalesOrder.CONFIRMED, SalesOrder.PARTIAL, SalesOrder.DELIVERED), 'closed')
    order.status = SalesOrder.CLOSED
    order.save(update_fields=['status', 'updated_at'])
    return order


def refresh_order_status(order):
    """Delivered / partially delivered follows from what posted deliveries have taken out."""
    if order.status not in (SalesOrder.CONFIRMED, SalesOrder.PARTIAL, SalesOrder.DELIVERED):
        return
    lines = list(order.lines.all())
    if all(line.delivered_quantity >= line.quantity for line in lines):
        status = SalesOrder.DELIVERED
    elif any(line.delivered_quantity > 0 for line in lines):
        status = SalesOrder.PARTIAL
    else:
        status = SalesOrder.CONFIRMED
    if status != order.status:
        order.status = status
        order.save(update_fields=['status', 'updated_at'])


# ---------------------------------------------------------------------------
# Deliveries
# ---------------------------------------------------------------------------
def _clean_delivery_lines(order, lines):
    if not lines:
        raise ServiceError('Add at least one line.')
    order_lines = {line.pk: line for line in order.lines.select_related('item')}
    cleaned = []
    for number, line in enumerate(lines, 1):
        order_line = order_lines.get(line.get('order_line_id'))
        if order_line is None:
            raise ServiceError(f'Line {number}: that line is not on sales order {order.number}.', 404)
        qty = _quantity(line.get('quantity'))
        if qty <= 0:
            raise ServiceError(f'Line {number}: the quantity must be more than zero.')
        cleaned.append({
            'order_line': order_line, 'item': order_line.item, 'description': order_line.description,
            'unit': order_line.unit, 'quantity': qty, 'batch_number': (line.get('batch_number') or '').strip()[:50],
            'remarks': (line.get('remarks') or '')[:255],
        })
    return cleaned


@transaction.atomic
def create_delivery(organization, user, data):
    order = SalesOrder.objects.filter(organization=organization, pk=data.get('sales_order_id')).first()
    if order is None:
        raise ServiceError('Sales order not found.', 404)
    if order.status not in SalesOrder.DELIVERABLE:
        raise ServiceError(f'{order.number} is {order.get_status_display().lower()}. Only confirmed orders can be delivered.')
    lines = _clean_delivery_lines(order, data.get('lines'))
    delivery_date = data.get('delivery_date') or timezone.localdate()
    delivery = Delivery.objects.create(
        organization=organization, number=next_number(organization, 'sales.delivery', 'DC', delivery_date),
        status=Delivery.DRAFT, created_by=user, sales_order=order, customer=order.customer, delivery_date=delivery_date,
        transport=data.get('transport', ''), notes=data.get('notes', ''),
        warehouse=_warehouse(organization, user, data.get('warehouse_id') or order.warehouse_id),
    )
    DeliveryLine.objects.bulk_create([DeliveryLine(delivery=delivery, **line) for line in lines])
    return delivery


@transaction.atomic
def update_delivery(delivery, user, data):
    delivery = Delivery.objects.select_for_update().get(pk=delivery.pk)
    _require_status(delivery, (Delivery.DRAFT,), 'edited')
    _set_fields(delivery, data, ('delivery_date', 'transport', 'notes'))
    if 'warehouse_id' in data:
        delivery.warehouse = _warehouse(delivery.organization, user, data['warehouse_id'])
    delivery.save()
    if 'lines' in data:
        delivery.lines.all().delete()
        DeliveryLine.objects.bulk_create(
            [DeliveryLine(delivery=delivery, **line) for line in _clean_delivery_lines(delivery.sales_order, data['lines'])])
    return delivery


@transaction.atomic
def post_delivery(delivery, user):
    delivery = Delivery.objects.select_for_update().get(pk=delivery.pk)
    _require_status(delivery, (Delivery.DRAFT,), 'posted')
    order = SalesOrder.objects.select_for_update().get(pk=delivery.sales_order_id)
    if order.status not in SalesOrder.DELIVERABLE:
        raise ServiceError(f'{order.number} is {order.get_status_display().lower()}. Only confirmed orders can be delivered.')

    lines = list(delivery.lines.select_related('item', 'order_line'))
    locked = {l.pk: l for l in SalesOrderLine.objects.select_for_update().filter(order=order)}
    for line in lines:
        order_line = locked[line.order_line_id]
        if line.quantity > order_line.quantity - order_line.delivered_quantity:
            raise ServiceError(f'"{line.description}": only {order_line.quantity - order_line.delivered_quantity} '
                               f'{line.unit} still to deliver on {order.number}.')
        order_line.delivered_quantity += line.quantity
        order_line.save(update_fields=['delivered_quantity'])

    stock_lines = [l for l in lines if l.item_id]
    if stock_lines and inventory_enabled(delivery.organization):
        if delivery.warehouse_id is None:
            raise ServiceError('Choose the warehouse the goods leave from so the stock can be reduced.')
        delivery.stock_entry = stock.create_and_post_entry(delivery.organization, user, {
            'entry_type': 'outward', 'from_warehouse_id': delivery.warehouse_id, 'entry_date': delivery.delivery_date,
            'reason': 'Sales delivery', 'reference': delivery.number,
            'remarks': f'Delivery {delivery.number} for {order.number}',
            'source_type': 'sales.delivery', 'source_id': delivery.pk,
            'lines': [{'item_id': l.item_id, 'quantity': l.quantity, 'batch_number': l.batch_number} for l in stock_lines],
        })

    delivery.status, delivery.posted_by, delivery.posted_at = Delivery.POSTED, user, timezone.now()
    delivery.save()
    refresh_order_status(order)
    events.emit('sales.delivery_posted', delivery=delivery, user=user)
    return delivery


@transaction.atomic
def cancel_delivery(delivery, user):
    delivery = Delivery.objects.select_for_update().get(pk=delivery.pk)
    _require_status(delivery, (Delivery.DRAFT, Delivery.POSTED), 'cancelled')
    was_posted = delivery.status == Delivery.POSTED

    if was_posted:
        if delivery.lines.filter(returned_quantity__gt=0).exists():
            raise ServiceError('Part of this delivery was returned by the customer. Cancel the sales return first.')
        if delivery.stock_entry_id:
            stock.cancel_entry(delivery.stock_entry, user)
        order = SalesOrder.objects.select_for_update().get(pk=delivery.sales_order_id)
        locked = {l.pk: l for l in SalesOrderLine.objects.select_for_update().filter(order=order)}
        for line in delivery.lines.all():
            order_line = locked[line.order_line_id]
            order_line.delivered_quantity -= line.quantity
            order_line.save(update_fields=['delivered_quantity'])
        refresh_order_status(order)

    delivery.status = Delivery.CANCELLED
    delivery.save(update_fields=['status', 'updated_at'])
    if was_posted:
        events.emit('sales.delivery_cancelled', delivery=delivery, user=user)
    return delivery


# ---------------------------------------------------------------------------
# Invoices
# ---------------------------------------------------------------------------
def _invoice_lines_from_order(order, lines):
    """Lines of an invoice that bills an order: quantities only, prices come from the order."""
    if not lines:
        raise ServiceError('Add at least one line.')
    order_lines = {line.pk: line for line in order.lines.select_related('item', 'tax_rate')}
    cleaned = []
    for number, line in enumerate(lines, 1):
        order_line = order_lines.get(line.get('order_line_id'))
        if order_line is None:
            raise ServiceError(f'Line {number}: that line is not on sales order {order.number}.', 404)
        qty = _quantity(line.get('quantity'))
        if qty <= 0:
            raise ServiceError(f'Line {number}: the quantity must be more than zero.')
        net = _money(qty * order_line.unit_price * (1 - order_line.discount_percent / 100))
        tax = _money(net * order_line.tax_percent / 100)
        cleaned.append({
            'order_line': order_line, 'item': order_line.item, 'description': order_line.description, 'unit': order_line.unit,
            'quantity': qty, 'remarks': (line.get('remarks') or '')[:255], 'unit_price': order_line.unit_price,
            'discount_percent': order_line.discount_percent, 'tax_rate': order_line.tax_rate,
            'tax_percent': order_line.tax_percent, 'line_net': net, 'line_tax': tax, 'line_total': net + tax,
        })
    return cleaned


def _invoice_lines(organization, data, order):
    if order is not None:
        return _invoice_lines_from_order(order, data.get('lines'))
    return _clean_lines(organization, data.get('lines'), priced=True)


def _order_for_invoice(organization, customer, order_id):
    if not order_id:
        return None
    order = SalesOrder.objects.filter(organization=organization, pk=order_id).first()
    if order is None:
        raise ServiceError('Sales order not found.', 404)
    if order.customer_id != customer.pk:
        raise ServiceError(f'{order.number} belongs to another customer.')
    if order.status in (SalesOrder.DRAFT, SalesOrder.CANCELLED):
        raise ServiceError(f'{order.number} is {order.get_status_display().lower()} and cannot be invoiced.')
    return order


@transaction.atomic
def create_invoice(organization, user, data):
    order = None
    if data.get('sales_order_id'):
        order = SalesOrder.objects.filter(organization=organization, pk=data['sales_order_id']).select_related('customer').first()
        if order is None:
            raise ServiceError('Sales order not found.', 404)
        customer = order.customer
    else:
        customer = _customer(organization, data.get('customer_id'))
    order = _order_for_invoice(organization, customer, order.pk if order else None)

    lines = _invoice_lines(organization, data, order)
    invoice_date = data.get('invoice_date') or timezone.localdate()
    invoice = SalesInvoice(
        organization=organization, number=next_number(organization, 'sales.invoice', 'INV', invoice_date),
        status=SalesInvoice.DRAFT, created_by=user, customer=customer, sales_order=order, invoice_date=invoice_date,
        reference=data.get('reference', order.reference if order else ''), notes=data.get('notes', ''),
        payment_terms_days=data.get('payment_terms_days', order.payment_terms_days if order else customer.payment_terms_days),
    )
    _apply_totals(invoice, lines)
    invoice.save()
    _store_invoice_lines(invoice, lines)
    return invoice


def _store_invoice_lines(invoice, lines):
    invoice.lines.all().delete()
    SalesInvoiceLine.objects.bulk_create([SalesInvoiceLine(invoice=invoice, **line) for line in lines])


@transaction.atomic
def update_invoice(invoice, user, data):
    invoice = SalesInvoice.objects.select_for_update().get(pk=invoice.pk)
    _require_status(invoice, (SalesInvoice.DRAFT,), 'edited')
    _set_fields(invoice, data, ('invoice_date', 'reference', 'notes', 'payment_terms_days'))
    if 'customer_id' in data and invoice.sales_order_id is None:
        invoice.customer = _customer(invoice.organization, data['customer_id'])
    if 'lines' in data:
        lines = _invoice_lines(invoice.organization, data, invoice.sales_order)
        _apply_totals(invoice, lines)
        _store_invoice_lines(invoice, lines)
    invoice.save()
    return invoice


@transaction.atomic
def issue_invoice(invoice, user):
    invoice = SalesInvoice.objects.select_for_update().get(pk=invoice.pk)
    _require_status(invoice, (SalesInvoice.DRAFT,), 'issued')

    if invoice.sales_order_id:
        order = SalesOrder.objects.select_for_update().get(pk=invoice.sales_order_id)
        if order.status in (SalesOrder.DRAFT, SalesOrder.CANCELLED):
            raise ServiceError(f'{order.number} is {order.get_status_display().lower()} and cannot be invoiced.')
        locked = {l.pk: l for l in SalesOrderLine.objects.select_for_update().filter(order=order)}
        for line in invoice.lines.all():
            order_line = locked[line.order_line_id]
            if line.quantity > order_line.quantity - order_line.invoiced_quantity:
                raise ServiceError(f'"{line.description}": only {order_line.quantity - order_line.invoiced_quantity} '
                                   f'{line.unit} left to invoice on {order.number}.')
            order_line.invoiced_quantity += line.quantity
            order_line.save(update_fields=['invoiced_quantity'])

    invoice.due_date = invoice.invoice_date + timedelta(days=invoice.payment_terms_days)
    invoice.status = SalesInvoice.PAID if invoice.total <= 0 else SalesInvoice.ISSUED
    invoice.issued_by, invoice.issued_at = user, timezone.now()
    invoice.save()
    events.emit('sales.invoice_issued', invoice=invoice, user=user)
    return invoice


@transaction.atomic
def cancel_invoice(invoice, user):
    invoice = SalesInvoice.objects.select_for_update().get(pk=invoice.pk)
    _require_status(invoice, (SalesInvoice.DRAFT, SalesInvoice.ISSUED), 'cancelled')
    was_issued = invoice.status == SalesInvoice.ISSUED
    if invoice.payments.exists():
        raise ServiceError('Payments have been recorded on this invoice. Remove them first.')
    if invoice.credited_amount > 0:
        raise ServiceError('Credit notes have been issued against this invoice. Cancel them first.')

    if invoice.status == SalesInvoice.ISSUED and invoice.sales_order_id:
        locked = {l.pk: l for l in SalesOrderLine.objects.select_for_update().filter(order_id=invoice.sales_order_id)}
        for line in invoice.lines.all():
            order_line = locked[line.order_line_id]
            order_line.invoiced_quantity -= line.quantity
            order_line.save(update_fields=['invoiced_quantity'])

    invoice.status = SalesInvoice.CANCELLED
    invoice.save(update_fields=['status', 'updated_at'])
    if was_issued:
        events.emit('sales.invoice_cancelled', invoice=invoice, user=user)
    return invoice


def _refresh_payment_status(invoice):
    paid = sum((p.amount for p in invoice.payments.all()), ZERO)
    invoice.paid_amount = paid
    due = invoice.total - invoice.credited_amount
    if due <= 0 and paid <= 0:
        invoice.status = SalesInvoice.CREDITED if invoice.credited_amount > 0 else SalesInvoice.PAID
    elif paid >= due:
        invoice.status = SalesInvoice.PAID
    elif paid > 0:
        invoice.status = SalesInvoice.PARTIAL
    else:
        invoice.status = SalesInvoice.ISSUED
    invoice.save(update_fields=['paid_amount', 'status', 'updated_at'])


@transaction.atomic
def record_payment(invoice, user, data):
    invoice = SalesInvoice.objects.select_for_update().get(pk=invoice.pk)
    _require_status(invoice, SalesInvoice.OPEN, 'paid')
    amount = _money(data.get('amount') or 0)
    if amount <= 0:
        raise ServiceError('The payment amount must be more than zero.')
    if amount > invoice.balance:
        raise ServiceError(f'The payment is more than the {invoice.balance} still owed on {invoice.number}.')
    payment = InvoicePayment.objects.create(
        invoice=invoice, amount=amount, payment_date=data.get('payment_date') or timezone.localdate(),
        method=data.get('method') or 'bank', reference=(data.get('reference') or '')[:100], created_by=user)
    _refresh_payment_status(invoice)
    events.emit('sales.payment_recorded', payment=payment, user=user)
    return payment


@transaction.atomic
def remove_payment(invoice, user, payment_id):
    invoice = SalesInvoice.objects.select_for_update().get(pk=invoice.pk)
    payment = invoice.payments.filter(pk=payment_id).first()
    if payment is None:
        raise ServiceError('Payment not found.', 404)
    if invoice.status == SalesInvoice.CANCELLED:
        raise ServiceError(f'{invoice.number} is cancelled.')
    removed_id = payment.pk
    payment.delete()
    _refresh_payment_status(invoice)
    events.emit('sales.payment_removed', payment_id=removed_id, invoice=invoice, user=user)
    return invoice


@transaction.atomic
def record_refund(invoice, user, data):
    """Money paid back to a customer who has overpaid after credit notes."""
    invoice = SalesInvoice.objects.select_for_update().get(pk=invoice.pk)
    _require_status(invoice, (SalesInvoice.PAID, SalesInvoice.PARTIAL, SalesInvoice.CREDITED), 'refunded')
    owed = -invoice.balance
    if owed <= 0:
        raise ServiceError(f'Nothing is owed back to the customer on {invoice.number}.')
    amount = _money(data.get('amount') or 0)
    if amount <= 0:
        raise ServiceError('The refund amount must be more than zero.')
    if amount > owed:
        raise ServiceError(f'The refund is more than the {owed} owed back on {invoice.number}.')
    payment = InvoicePayment.objects.create(
        invoice=invoice, amount=-amount, payment_date=data.get('payment_date') or timezone.localdate(),
        method=data.get('method') or 'bank', reference=(data.get('reference') or '')[:100], created_by=user)
    _refresh_payment_status(invoice)
    events.emit('sales.payment_recorded', payment=payment, user=user)
    return payment


# ---------------------------------------------------------------------------
# Sales returns
# ---------------------------------------------------------------------------
def _clean_return_lines(delivery, lines):
    if not lines:
        raise ServiceError('Add at least one line.')
    delivery_lines = {line.pk: line for line in delivery.lines.all()}
    cleaned = []
    for number, line in enumerate(lines, 1):
        delivery_line = delivery_lines.get(line.get('delivery_line_id'))
        if delivery_line is None:
            raise ServiceError(f'Line {number}: that line is not on delivery {delivery.number}.', 404)
        qty = _quantity(line.get('quantity'))
        if qty <= 0:
            raise ServiceError(f'Line {number}: the quantity must be more than zero.')
        cleaned.append({'delivery_line': delivery_line, 'quantity': qty, 'remarks': (line.get('remarks') or '')[:255]})
    return cleaned


@transaction.atomic
def create_return(organization, user, data):
    delivery = Delivery.objects.filter(organization=organization, pk=data.get('delivery_id')).first()
    if delivery is None:
        raise ServiceError('Delivery not found.', 404)
    if delivery.status != Delivery.POSTED:
        raise ServiceError('Only posted deliveries can be returned.')
    lines = _clean_return_lines(delivery, data.get('lines'))
    return_date = data.get('return_date') or timezone.localdate()
    sales_return = SalesReturn.objects.create(
        organization=organization, number=next_number(organization, 'sales.return', 'SRT', return_date),
        status=SalesReturn.DRAFT, created_by=user, delivery=delivery, customer=delivery.customer,
        return_date=return_date, reason=data.get('reason', ''), notes=data.get('notes', ''))
    SalesReturnLine.objects.bulk_create([SalesReturnLine(sales_return=sales_return, **line) for line in lines])
    return sales_return


@transaction.atomic
def update_return(sales_return, user, data):
    sales_return = SalesReturn.objects.select_for_update().get(pk=sales_return.pk)
    _require_status(sales_return, (SalesReturn.DRAFT,), 'edited')
    _set_fields(sales_return, data, ('return_date', 'reason', 'notes'))
    sales_return.save()
    if 'lines' in data:
        sales_return.lines.all().delete()
        SalesReturnLine.objects.bulk_create([
            SalesReturnLine(sales_return=sales_return, **line)
            for line in _clean_return_lines(sales_return.delivery, data['lines'])])
    return sales_return


def _issue_cost(delivery, item_id):
    """What the item cost when the delivery took it out, so it comes back at the same value."""
    if not delivery.stock_entry_id:
        return None
    movement = delivery.stock_entry.movements.filter(item_id=item_id).first()
    return movement.unit_cost if movement else None


@transaction.atomic
def post_return(sales_return, user):
    sales_return = SalesReturn.objects.select_for_update().get(pk=sales_return.pk)
    _require_status(sales_return, (SalesReturn.DRAFT,), 'posted')
    delivery = Delivery.objects.select_for_update().get(pk=sales_return.delivery_id)
    if delivery.status != Delivery.POSTED:
        raise ServiceError(f'{delivery.number} is no longer posted.')
    order = SalesOrder.objects.select_for_update().get(pk=delivery.sales_order_id)
    locked_order_lines = {l.pk: l for l in SalesOrderLine.objects.select_for_update().filter(order=order)}
    locked_delivery_lines = {l.pk: l for l in DeliveryLine.objects.select_for_update().filter(delivery=delivery)}

    stock_lines = []
    for line in sales_return.lines.all():
        delivery_line = locked_delivery_lines[line.delivery_line_id]
        available = delivery_line.quantity - delivery_line.returned_quantity
        if line.quantity > available:
            raise ServiceError(f'"{delivery_line.description}": only {available} {delivery_line.unit} can still be returned.')
        delivery_line.returned_quantity += line.quantity
        delivery_line.save(update_fields=['returned_quantity'])
        order_line = locked_order_lines[delivery_line.order_line_id]
        order_line.delivered_quantity -= line.quantity
        order_line.save(update_fields=['delivered_quantity'])
        if delivery_line.item_id:
            stock_lines.append({'item_id': delivery_line.item_id, 'quantity': line.quantity,
                                'batch_number': delivery_line.batch_number,
                                'unit_cost': _issue_cost(delivery, delivery_line.item_id) or 0})

    if stock_lines and delivery.stock_entry_id:
        sales_return.stock_entry = stock.create_and_post_entry(sales_return.organization, user, {
            'entry_type': 'inward', 'to_warehouse_id': delivery.warehouse_id, 'entry_date': sales_return.return_date,
            'reason': 'Sales return', 'reference': sales_return.number,
            'remarks': f'Sales return {sales_return.number} for {delivery.number}',
            'source_type': 'sales.return', 'source_id': sales_return.pk, 'lines': stock_lines,
        })

    sales_return.status, sales_return.posted_by, sales_return.posted_at = SalesReturn.POSTED, user, timezone.now()
    sales_return.save()
    refresh_order_status(order)
    events.emit('sales.return_posted', sales_return=sales_return, user=user)
    return sales_return


@transaction.atomic
def cancel_return(sales_return, user):
    sales_return = SalesReturn.objects.select_for_update().get(pk=sales_return.pk)
    _require_status(sales_return, (SalesReturn.DRAFT, SalesReturn.POSTED), 'cancelled')
    was_posted = sales_return.status == SalesReturn.POSTED

    if was_posted:
        if sales_return.stock_entry_id:
            stock.cancel_entry(sales_return.stock_entry, user)
        delivery = sales_return.delivery
        order = SalesOrder.objects.select_for_update().get(pk=delivery.sales_order_id)
        for line in sales_return.lines.all():
            delivery_line = DeliveryLine.objects.select_for_update().get(pk=line.delivery_line_id)
            delivery_line.returned_quantity -= line.quantity
            delivery_line.save(update_fields=['returned_quantity'])
            order_line = SalesOrderLine.objects.select_for_update().get(pk=delivery_line.order_line_id)
            order_line.delivered_quantity += line.quantity
            order_line.save(update_fields=['delivered_quantity'])
        refresh_order_status(order)

    sales_return.status = SalesReturn.CANCELLED
    sales_return.save(update_fields=['status', 'updated_at'])
    if was_posted:
        events.emit('sales.return_cancelled', sales_return=sales_return, user=user)
    return sales_return


# ---------------------------------------------------------------------------
# Credit notes
# ---------------------------------------------------------------------------
CREDITABLE = (SalesInvoice.ISSUED, SalesInvoice.PARTIAL, SalesInvoice.PAID)


def _credit_lines(organization, invoice, lines):
    """Lines either credit part of an invoice line (price copied) or are free-form price adjustments."""
    if not lines:
        raise ServiceError('Add at least one line.')
    invoice_lines = {line.pk: line for line in invoice.lines.select_related('item', 'tax_rate')}
    cleaned = []
    for number, line in enumerate(lines, 1):
        if line.get('invoice_line_id'):
            invoice_line = invoice_lines.get(line['invoice_line_id'])
            if invoice_line is None:
                raise ServiceError(f'Line {number}: that line is not on invoice {invoice.number}.', 404)
            qty = _quantity(line.get('quantity'))
            if qty <= 0:
                raise ServiceError(f'Line {number}: the quantity must be more than zero.')
            net = _money(qty * invoice_line.unit_price * (1 - invoice_line.discount_percent / 100))
            tax = _money(net * invoice_line.tax_percent / 100)
            cleaned.append({
                'invoice_line': invoice_line, 'item': invoice_line.item, 'description': invoice_line.description,
                'unit': invoice_line.unit, 'quantity': qty, 'remarks': (line.get('remarks') or '')[:255],
                'unit_price': invoice_line.unit_price, 'discount_percent': invoice_line.discount_percent,
                'tax_rate': invoice_line.tax_rate, 'tax_percent': invoice_line.tax_percent,
                'line_net': net, 'line_tax': tax, 'line_total': net + tax,
            })
        else:
            manual = _clean_lines(organization, [line], priced=True)[0]
            manual['invoice_line'] = None
            manual['item'] = None
            cleaned.append(manual)
    return cleaned


def _credit_invoice(organization, invoice_id):
    invoice = SalesInvoice.objects.filter(organization=organization, pk=invoice_id).select_related('customer').first()
    if invoice is None:
        raise ServiceError('Invoice not found.', 404)
    if invoice.status not in CREDITABLE:
        raise ServiceError(f'{invoice.number} is {invoice.get_status_display().lower()}. Only issued invoices can be credited.')
    return invoice


def _store_credit_lines(credit_note, lines):
    credit_note.lines.all().delete()
    CreditNoteLine.objects.bulk_create([CreditNoteLine(credit_note=credit_note, **line) for line in lines])


@transaction.atomic
def create_credit_note(organization, user, data):
    invoice = _credit_invoice(organization, data.get('invoice_id'))
    sales_return = None
    if data.get('sales_return_id'):
        sales_return = SalesReturn.objects.filter(organization=organization, pk=data['sales_return_id'],
                                                  customer_id=invoice.customer_id).first()
        if sales_return is None:
            raise ServiceError('Sales return not found for this customer.', 404)
    lines = _credit_lines(organization, invoice, data.get('lines'))
    credit_date = data.get('credit_date') or timezone.localdate()
    credit_note = CreditNote(
        organization=organization, number=next_number(organization, 'sales.creditnote', 'CN', credit_date),
        status=CreditNote.DRAFT, created_by=user, invoice=invoice, customer=invoice.customer,
        sales_return=sales_return, credit_date=credit_date, reason=data.get('reason', ''), notes=data.get('notes', ''))
    _apply_totals(credit_note, lines)
    credit_note.save()
    _store_credit_lines(credit_note, lines)
    return credit_note


@transaction.atomic
def update_credit_note(credit_note, user, data):
    credit_note = CreditNote.objects.select_for_update().get(pk=credit_note.pk)
    _require_status(credit_note, (CreditNote.DRAFT,), 'edited')
    _set_fields(credit_note, data, ('credit_date', 'reason', 'notes'))
    if 'lines' in data:
        lines = _credit_lines(credit_note.organization, credit_note.invoice, data['lines'])
        _apply_totals(credit_note, lines)
        _store_credit_lines(credit_note, lines)
    credit_note.save()
    return credit_note


@transaction.atomic
def issue_credit_note(credit_note, user):
    credit_note = CreditNote.objects.select_for_update().get(pk=credit_note.pk)
    _require_status(credit_note, (CreditNote.DRAFT,), 'issued')
    invoice = SalesInvoice.objects.select_for_update().get(pk=credit_note.invoice_id)
    if invoice.status not in CREDITABLE:
        raise ServiceError(f'{invoice.number} is {invoice.get_status_display().lower()}. Only issued invoices can be credited.')
    if credit_note.total <= 0:
        raise ServiceError('The credit note has no value.')
    if invoice.credited_amount + credit_note.total > invoice.total:
        raise ServiceError(f'The credit is more than the {invoice.total - invoice.credited_amount} still creditable on {invoice.number}.')

    locked = {l.pk: l for l in SalesInvoiceLine.objects.select_for_update().filter(invoice=invoice)}
    for line in credit_note.lines.all():
        if line.invoice_line_id is None:
            continue
        invoice_line = locked[line.invoice_line_id]
        left = invoice_line.quantity - invoice_line.credited_quantity
        if line.quantity > left:
            raise ServiceError(f'"{line.description}": only {left} {line.unit} left to credit on {invoice.number}.')
        invoice_line.credited_quantity += line.quantity
        invoice_line.save(update_fields=['credited_quantity'])

    invoice.credited_amount += credit_note.total
    invoice.save(update_fields=['credited_amount', 'updated_at'])
    _refresh_payment_status(invoice)
    credit_note.status, credit_note.issued_by, credit_note.issued_at = CreditNote.ISSUED, user, timezone.now()
    credit_note.save()
    events.emit('sales.credit_note_issued', credit_note=credit_note, user=user)
    return credit_note


@transaction.atomic
def cancel_credit_note(credit_note, user):
    credit_note = CreditNote.objects.select_for_update().get(pk=credit_note.pk)
    _require_status(credit_note, (CreditNote.DRAFT, CreditNote.ISSUED), 'cancelled')
    was_issued = credit_note.status == CreditNote.ISSUED

    if was_issued:
        invoice = SalesInvoice.objects.select_for_update().get(pk=credit_note.invoice_id)
        locked = {l.pk: l for l in SalesInvoiceLine.objects.select_for_update().filter(invoice=invoice)}
        for line in credit_note.lines.all():
            if line.invoice_line_id:
                invoice_line = locked[line.invoice_line_id]
                invoice_line.credited_quantity -= line.quantity
                invoice_line.save(update_fields=['credited_quantity'])
        invoice.credited_amount -= credit_note.total
        invoice.save(update_fields=['credited_amount', 'updated_at'])
        _refresh_payment_status(invoice)

    credit_note.status = CreditNote.CANCELLED
    credit_note.save(update_fields=['status', 'updated_at'])
    if was_issued:
        events.emit('sales.credit_note_cancelled', credit_note=credit_note, user=user)
    return credit_note
