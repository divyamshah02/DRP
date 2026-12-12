"""Inventory business logic. The only code that changes stock.

Rules:
  * Stock changes only when an entry is POSTED (or a posted entry is CANCELLED, which writes
    reversing rows). Drafts never touch stock.
  * Every change is a signed StockMovement row; StockBalance / BatchBalance are updated in
    the same database transaction, with the balance rows locked.
  * Weighted average cost: receipts re-average the cost, issues leave at the current average.
  * Stock cannot go below zero unless the organization turns on `allow_negative_stock`
    (module setting). A batch can never go below zero.

Other modules (Procurement, Sales, Production) use create_entry() and post_entry(); they
never write balances themselves.
"""
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.utils import timezone

from AccessControl.services import user_can_access_branch
from Organization.numbering import next_number
from Organization.services import get_module_setting
from utils.exceptions import ServiceError

from .models import (
    Batch, BatchBalance, Item, StockBalance, StockEntry, StockEntryLine, StockMovement, Warehouse,
)

QTY = Decimal('0.001')
COST = Decimal('0.0001')
NUMBER_PREFIX = {
    StockEntry.INWARD: 'IN', StockEntry.OUTWARD: 'OUT',
    StockEntry.TRANSFER: 'TRF', StockEntry.ADJUSTMENT: 'ADJ',
}


def _qty(value):
    return Decimal(value).quantize(QTY, ROUND_HALF_UP)


def _cost(value):
    return Decimal(value).quantize(COST, ROUND_HALF_UP)


# ---------------------------------------------------------------------------
# Drafts
# ---------------------------------------------------------------------------
def _warehouse(organization, user, warehouse_id, label):
    if not warehouse_id:
        raise ServiceError(f'{label} warehouse is required.')
    warehouse = Warehouse.objects.select_related('branch').filter(
        organization=organization, pk=warehouse_id, active=True).first()
    if warehouse is None:
        raise ServiceError(f'{label} warehouse not found.', 404)
    if not user_can_access_branch(user, warehouse.branch):
        raise ServiceError(f'You do not have access to the warehouse "{warehouse.name}".', 403)
    return warehouse


def _resolve_warehouses(organization, user, entry_type, data):
    """(from_warehouse, to_warehouse) for the entry type, checked against the user's branches."""
    source = destination = None
    if entry_type in (StockEntry.OUTWARD, StockEntry.TRANSFER):
        source = _warehouse(organization, user, data.get('from_warehouse_id'), 'Source')
    if entry_type in (StockEntry.INWARD, StockEntry.TRANSFER, StockEntry.ADJUSTMENT):
        label = {StockEntry.TRANSFER: 'Destination', StockEntry.INWARD: 'Receiving'}.get(entry_type, 'Adjusted')
        destination = _warehouse(organization, user, data.get('to_warehouse_id'), label)
    if source and destination and source.pk == destination.pk:
        raise ServiceError('The source and destination warehouses must be different.')
    return source, destination


def _clean_lines(organization, entry_type, lines):
    if not lines:
        raise ServiceError('Add at least one line.')
    items = {
        item.pk: item for item in Item.objects.filter(
            organization=organization, pk__in={line['item_id'] for line in lines}, active=True)
    }
    cleaned = []
    for number, line in enumerate(lines, start=1):
        item = items.get(line['item_id'])
        if item is None:
            raise ServiceError(f'Line {number}: item not found.', 404)
        quantity = _qty(line['quantity'])
        if entry_type == StockEntry.ADJUSTMENT:
            if quantity == 0:
                raise ServiceError(f'Line {number}: the adjustment quantity cannot be zero.')
        elif quantity <= 0:
            raise ServiceError(f'Line {number}: quantity must be greater than zero.')

        unit_cost = _cost(line.get('unit_cost') or 0)
        if unit_cost < 0:
            raise ServiceError(f'Line {number}: cost cannot be negative.')

        batch_number = (line.get('batch_number') or '').strip() if item.track_batches else ''
        if item.track_batches and not batch_number:
            raise ServiceError(f'Line {number}: a batch number is required for {item.name}.')

        cleaned.append({
            'item': item, 'quantity': quantity, 'unit_cost': unit_cost, 'batch_number': batch_number,
            'expiry_date': line.get('expiry_date') if item.track_batches else None,
            'remarks': line.get('remarks', ''),
        })
    return cleaned


def _save_lines(entry, lines):
    entry.lines.all().delete()
    StockEntryLine.objects.bulk_create([StockEntryLine(entry=entry, **line) for line in lines])


@transaction.atomic
def create_entry(organization, user, data):
    """Creates a draft entry. `data`: entry_type, entry_date, from_warehouse_id, to_warehouse_id,
    reason, reference, remarks, lines=[{item_id, quantity, unit_cost, batch_number, expiry_date, remarks}],
    and optionally source_type / source_id when another module creates the entry."""
    entry_type = data.get('entry_type')
    if entry_type not in NUMBER_PREFIX:
        raise ServiceError('Choose a valid entry type.')

    source, destination = _resolve_warehouses(organization, user, entry_type, data)
    lines = _clean_lines(organization, entry_type, data.get('lines'))
    entry_date = data.get('entry_date') or timezone.localdate()

    entry = StockEntry.objects.create(
        organization=organization, entry_type=entry_type,
        number=next_number(organization, f'inventory.{entry_type}', NUMBER_PREFIX[entry_type], entry_date),
        entry_date=entry_date, from_warehouse=source, to_warehouse=destination,
        reason=data.get('reason', ''), reference=data.get('reference', ''), remarks=data.get('remarks', ''),
        source_type=data.get('source_type', ''), source_id=data.get('source_id'),
        status=StockEntry.DRAFT, created_by=user,
    )
    _save_lines(entry, lines)
    return entry


@transaction.atomic
def update_entry(entry, user, data):
    """Edits a draft. The entry type cannot change."""
    entry = StockEntry.objects.select_for_update().get(pk=entry.pk)
    if entry.status != StockEntry.DRAFT:
        raise ServiceError('Only draft entries can be edited.')

    merged = {
        'from_warehouse_id': entry.from_warehouse_id, 'to_warehouse_id': entry.to_warehouse_id,
        **{k: v for k, v in data.items() if k in ('from_warehouse_id', 'to_warehouse_id')},
    }
    source, destination = _resolve_warehouses(entry.organization, user, entry.entry_type, merged)
    entry.from_warehouse, entry.to_warehouse = source, destination
    for field in ('entry_date', 'reason', 'reference', 'remarks'):
        if field in data and data[field] is not None:
            setattr(entry, field, data[field])
    entry.save()

    if 'lines' in data:
        _save_lines(entry, _clean_lines(entry.organization, entry.entry_type, data['lines']))
    return entry


# ---------------------------------------------------------------------------
# Posting
# ---------------------------------------------------------------------------
def _locked_balance(organization, item, warehouse):
    balance, _ = StockBalance.objects.get_or_create(organization=organization, item=item, warehouse=warehouse)
    return StockBalance.objects.select_for_update().get(pk=balance.pk)


def _locked_batch_balance(organization, item, warehouse, batch):
    row, _ = BatchBalance.objects.get_or_create(organization=organization, item=item, warehouse=warehouse, batch=batch)
    return BatchBalance.objects.select_for_update().get(pk=row.pk)


def _batch(organization, item, batch_number, expiry_date, create):
    batch = Batch.objects.filter(organization=organization, item=item, batch_number=batch_number).first()
    if batch is None:
        if not create:
            raise ServiceError(f'Batch "{batch_number}" of {item.name} does not exist.')
        batch = Batch.objects.create(organization=organization, item=item, batch_number=batch_number,
                                     expiry_date=expiry_date)
    elif expiry_date and batch.expiry_date is None:
        batch.expiry_date = expiry_date
        batch.save(update_fields=['expiry_date', 'updated_at'])
    return batch


def _apply(entry, item, warehouse, signed_quantity, unit_cost, movement_type, *, batch_number='',
           expiry_date=None, line=None, reversal_of=None):
    """Changes stock of one item in one warehouse and writes the ledger row."""
    organization = entry.organization
    balance = _locked_balance(organization, item, warehouse)

    if signed_quantity < 0:
        cost = balance.avg_cost
        remaining = balance.quantity + signed_quantity
        if remaining < 0 and not get_module_setting(organization, 'inventory', 'allow_negative_stock', False):
            raise ServiceError(
                f'Not enough stock of {item.name} in {warehouse.name}. Available: {balance.quantity.normalize():f}.')
        balance.quantity = remaining
    else:
        cost = balance.avg_cost if unit_cost is None else unit_cost
        if balance.quantity <= 0:
            balance.avg_cost = cost
        else:
            total = balance.quantity + signed_quantity
            balance.avg_cost = _cost((balance.quantity * balance.avg_cost + signed_quantity * cost) / total)
        balance.quantity += signed_quantity
    balance.save()

    batch = None
    if item.track_batches:
        batch = _batch(organization, item, batch_number, expiry_date, create=signed_quantity > 0)
        batch_balance = _locked_batch_balance(organization, item, warehouse, batch)
        if batch_balance.quantity + signed_quantity < 0:
            raise ServiceError(
                f'Not enough stock in batch "{batch_number}" of {item.name}. '
                f'Available: {batch_balance.quantity.normalize():f}.')
        batch_balance.quantity += signed_quantity
        batch_balance.save()

    return StockMovement.objects.create(
        organization=organization, entry=entry, line=line, item=item, warehouse=warehouse, batch=batch,
        movement_type=movement_type, movement_date=entry.entry_date, quantity=signed_quantity,
        unit_cost=_cost(cost), reversal_of=reversal_of,
    )


@transaction.atomic
def post_entry(entry, user):
    """Posts a draft: stock changes now. Needs access to the warehouses involved."""
    entry = StockEntry.objects.select_for_update().select_related(
        'organization', 'from_warehouse__branch', 'to_warehouse__branch').get(pk=entry.pk)
    if entry.status != StockEntry.DRAFT:
        raise ServiceError('Only draft entries can be posted.')
    for warehouse in (entry.from_warehouse, entry.to_warehouse):
        if warehouse is not None:
            if not warehouse.active:
                raise ServiceError(f'The warehouse "{warehouse.name}" is inactive.')
            if not user_can_access_branch(user, warehouse.branch):
                raise ServiceError(f'You do not have access to the warehouse "{warehouse.name}".', 403)

    lines = list(entry.lines.select_related('item').order_by('item_id', 'id'))
    if not lines:
        raise ServiceError('Add at least one line before posting.')

    for line in lines:
        common = {'batch_number': line.batch_number, 'expiry_date': line.expiry_date, 'line': line}
        if entry.entry_type == StockEntry.INWARD:
            _apply(entry, line.item, entry.to_warehouse, line.quantity, line.unit_cost, StockMovement.INWARD, **common)
        elif entry.entry_type == StockEntry.OUTWARD:
            _apply(entry, line.item, entry.from_warehouse, -line.quantity, None, StockMovement.OUTWARD, **common)
        elif entry.entry_type == StockEntry.TRANSFER:
            out = _apply(entry, line.item, entry.from_warehouse, -line.quantity, None, StockMovement.TRANSFER_OUT, **common)
            _apply(entry, line.item, entry.to_warehouse, line.quantity, out.unit_cost, StockMovement.TRANSFER_IN, **common)
        else:  # adjustment: positive adds (cost 0 means "at the current average"), negative removes
            if line.quantity > 0:
                _apply(entry, line.item, entry.to_warehouse, line.quantity, line.unit_cost or None,
                       StockMovement.ADJUSTMENT, **common)
            else:
                _apply(entry, line.item, entry.to_warehouse, line.quantity, None, StockMovement.ADJUSTMENT, **common)

    entry.status = StockEntry.POSTED
    entry.posted_at = timezone.now()
    entry.posted_by = user
    entry.save()
    return entry


@transaction.atomic
def cancel_entry(entry, user):
    """Cancels a draft, or reverses a posted entry with opposite ledger rows."""
    entry = StockEntry.objects.select_for_update().select_related('organization').get(pk=entry.pk)
    if entry.status == StockEntry.CANCELLED:
        raise ServiceError('This entry is already cancelled.')

    if entry.status == StockEntry.POSTED:
        movements = list(
            entry.movements.select_related('item', 'warehouse', 'batch')
            .filter(reversal_of__isnull=True).order_by('-id'))
        try:
            for movement in movements:
                batch = movement.batch
                _apply(
                    entry, movement.item, movement.warehouse, -movement.quantity,
                    movement.unit_cost if movement.quantity < 0 else None, movement.movement_type,
                    batch_number=batch.batch_number if batch else '', line=movement.line, reversal_of=movement,
                )
        except ServiceError as ex:
            raise ServiceError(f'This entry cannot be cancelled because the stock has already been used. {ex.message}')

    entry.status = StockEntry.CANCELLED
    entry.cancelled_at = timezone.now()
    entry.cancelled_by = user
    entry.save()
    return entry


def create_and_post_entry(organization, user, data):
    """For other modules: a posted entry in one step (for example a goods receipt)."""
    with transaction.atomic():
        entry = create_entry(organization, user, data)
        return post_entry(entry, user)


# ---------------------------------------------------------------------------
# Integrity
# ---------------------------------------------------------------------------
def recompute_balances(organization):
    """Replays the ledger and returns {(item_id, warehouse_id): (quantity, avg_cost)}."""
    state = {}
    for movement in StockMovement.objects.filter(organization=organization).order_by('id'):
        key = (movement.item_id, movement.warehouse_id)
        quantity, avg = state.get(key, (Decimal('0'), Decimal('0')))
        if movement.quantity > 0:
            avg = movement.unit_cost if quantity <= 0 else _cost(
                (quantity * avg + movement.quantity * movement.unit_cost) / (quantity + movement.quantity))
        state[key] = (quantity + movement.quantity, avg)
    return state


def find_balance_differences(organization):
    """Stored balances that do not match the ledger: [(item_id, warehouse_id, stored, replayed)]."""
    replay = recompute_balances(organization)
    stored = {(b.item_id, b.warehouse_id): (b.quantity, b.avg_cost)
              for b in StockBalance.objects.filter(organization=organization)}
    differences = []
    for key in set(replay) | set(stored):
        if stored.get(key, (0, 0)) != replay.get(key, (0, 0)):
            differences.append((key[0], key[1], stored.get(key), replay.get(key)))
    return differences
