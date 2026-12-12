"""Helpers for the business rules of line-based documents (orders, quotations, invoices...).
Module services call these so every document handles quantities, prices, discounts and tax
the same way."""
from decimal import Decimal, ROUND_HALF_UP

from AccessControl.services import get_enabled_module_keys

from .exceptions import ServiceError

CENT = Decimal('0.01')
Q3 = Decimal('0.001')
Q4 = Decimal('0.0001')
ZERO = Decimal('0')

# Document fields that hold text: clearing one stores '' rather than NULL.
TEXT_FIELDS = {'notes', 'purpose', 'reference', 'reason', 'delivery_note', 'transport', 'terms'}


def money(value):
    return Decimal(value).quantize(CENT, ROUND_HALF_UP)


def quantity(value):
    return Decimal(value or 0).quantize(Q3, ROUND_HALF_UP)


def inventory_enabled(organization):
    return 'inventory' in get_enabled_module_keys(organization)


def require_status(document, allowed, action):
    if document.status not in allowed:
        raise ServiceError(f'{document.number} is {document.get_status_display().lower()} and cannot be {action}.')


def set_fields(document, data, fields):
    for field in fields:
        if field in data:
            setattr(document, field, data[field] if data[field] is not None else ('' if field in TEXT_FIELDS else None))


def clean_lines(organization, lines, *, priced):
    """Validates the lines of a document against the organization's items and tax rates and works
    out each line's net, tax and total. Returns dicts ready to store."""
    from Inventory.models import Item
    from Organization.models import TaxRate

    if not lines:
        raise ServiceError('Add at least one line.')

    item_ids = {line['item_id'] for line in lines if line.get('item_id')}
    if item_ids and not inventory_enabled(organization):
        raise ServiceError('Inventory is not enabled, so lines cannot use stock items. Describe the line instead.')
    items = {i.pk: i for i in Item.objects.filter(organization=organization, pk__in=item_ids, active=True)}
    rate_ids = {line['tax_rate_id'] for line in lines if line.get('tax_rate_id')}
    rates = {r.pk: r for r in TaxRate.objects.filter(organization=organization, pk__in=rate_ids, active=True)}

    cleaned = []
    for number, line in enumerate(lines, 1):
        item = None
        if line.get('item_id'):
            item = items.get(line['item_id'])
            if item is None:
                raise ServiceError(f'Line {number}: item not found.', 404)
        description = (line.get('description') or '').strip() or (item.name if item else '')
        if not description:
            raise ServiceError(f'Line {number}: choose an item or enter a description.')
        qty = quantity(line.get('quantity'))
        if qty <= 0:
            raise ServiceError(f'Line {number}: the quantity must be more than zero.')

        data = {
            'item': item, 'description': description[:255], 'quantity': qty,
            'unit': ((line.get('unit') or '').strip() or (item.unit if item else ''))[:20],
            'remarks': (line.get('remarks') or '')[:255],
        }
        if priced:
            price = Decimal(line.get('unit_price') or 0)
            discount = Decimal(line.get('discount_percent') or 0)
            if price < 0:
                raise ServiceError(f'Line {number}: the price cannot be negative.')
            if not 0 <= discount <= 100:
                raise ServiceError(f'Line {number}: the discount must be between 0 and 100.')
            rate, percent = None, ZERO
            if line.get('tax_rate_id'):
                rate = rates.get(line['tax_rate_id'])
                if rate is None:
                    raise ServiceError(f'Line {number}: tax rate not found.', 404)
                percent = rate.rate
            net = money(qty * price * (1 - discount / 100))
            tax = money(net * percent / 100)
            data.update(unit_price=price.quantize(Q4), discount_percent=discount, tax_rate=rate, tax_percent=percent,
                        line_net=net, line_tax=tax, line_total=net + tax)
        cleaned.append(data)
    return cleaned


def store_lines(model, parent_field, parent, lines):
    parent.lines.all().delete()
    model.objects.bulk_create([model(**{parent_field: parent}, **line) for line in lines])


def apply_totals(document, lines):
    document.subtotal = sum((line['line_net'] for line in lines), ZERO)
    document.tax_total = sum((line['line_tax'] for line in lines), ZERO)
    document.total = document.subtotal + document.tax_total
