"""Business rules for production. Views only validate the shape of a request and call these functions.

  Work order : draft -> released -> in_progress -> completed        (or cancelled before anything is issued)
               Releasing allows materials to be issued from the source warehouse. Issuing takes the
               stock out; recording output brings finished goods into the target warehouse at the
               cost of the materials that went into them. Completing writes off whatever cost is left
               over (scrap and shortfalls).

Production needs Inventory: the items, warehouses and stock movements are Inventory's.
"""
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.utils import timezone

from AccessControl.services import user_can_access_branch
from Inventory import services as stock
from Inventory.models import Item, StockBalance, Warehouse
from Organization.numbering import next_number
from utils import events
from utils.doc_services import ZERO, inventory_enabled, quantity as _quantity, require_status as _require_status, set_fields as _set_fields
from utils.exceptions import ServiceError

from .models import BillOfMaterials, BomLine, WorkOrder, WorkOrderEvent, WorkOrderLine

Q3 = Decimal('0.001')
Q4 = Decimal('0.0001')


def _require_inventory(organization):
    if not inventory_enabled(organization):
        raise ServiceError('Production needs Inventory to be switched on.')


# ---------------------------------------------------------------------------
# Bills of materials
# ---------------------------------------------------------------------------
def next_bom_code(organization):
    return next_number(organization, 'production.bom', 'BOM', yearly=False)


def _item(organization, item_id, label='Item'):
    item = Item.objects.filter(organization=organization, pk=item_id, active=True).first()
    if item is None:
        raise ServiceError(f'{label} not found.', 404)
    return item


def _clean_bom_lines(organization, finished, lines):
    if not lines:
        raise ServiceError('Add at least one material.')
    cleaned, seen = [], set()
    for number, line in enumerate(lines, 1):
        item = _item(organization, line.get('item_id'), f'Line {number}: material')
        if item.pk == finished.pk:
            raise ServiceError(f'Line {number}: an item cannot be made from itself.')
        if item.pk in seen:
            raise ServiceError(f'Line {number}: {item.name} is listed twice.')
        seen.add(item.pk)
        qty = Decimal(line.get('quantity') or 0).quantize(Q4)
        if qty <= 0:
            raise ServiceError(f'Line {number}: the quantity must be more than zero.')
        scrap = Decimal(line.get('scrap_percent') or 0)
        if not 0 <= scrap <= 100:
            raise ServiceError(f'Line {number}: the scrap allowance must be between 0 and 100.')
        cleaned.append({'item': item, 'quantity': qty, 'scrap_percent': scrap, 'remarks': (line.get('remarks') or '')[:255]})
    return cleaned


@transaction.atomic
def create_bom(organization, user, data):
    _require_inventory(organization)
    finished = _item(organization, data.get('item_id'), 'Finished item')
    name = (data.get('name') or '').strip() or finished.name
    output = _quantity(data.get('output_quantity') or 1)
    if output <= 0:
        raise ServiceError('The quantity it makes must be more than zero.')
    lines = _clean_bom_lines(organization, finished, data.get('lines'))
    bom = BillOfMaterials.objects.create(
        organization=organization, code=next_bom_code(organization), name=name[:200], item=finished, output_quantity=output,
        notes=data.get('notes', ''))
    BomLine.objects.bulk_create([BomLine(bom=bom, **line) for line in lines])
    return bom


@transaction.atomic
def update_bom(bom, user, data):
    bom = BillOfMaterials.objects.select_for_update().get(pk=bom.pk)
    _set_fields(bom, data, ('notes',))
    if data.get('name'):
        bom.name = data['name'].strip()[:200]
    if 'output_quantity' in data:
        output = _quantity(data['output_quantity'])
        if output <= 0:
            raise ServiceError('The quantity it makes must be more than zero.')
        bom.output_quantity = output
    if 'item_id' in data and data['item_id'] != bom.item_id:
        if bom.work_orders.exists():
            raise ServiceError('This bill of materials already has work orders, so what it makes cannot change.')
        bom.item = _item(bom.organization, data['item_id'], 'Finished item')
    if 'lines' in data:
        lines = _clean_bom_lines(bom.organization, bom.item, data['lines'])
        bom.lines.all().delete()
        BomLine.objects.bulk_create([BomLine(bom=bom, **line) for line in lines])
    bom.save()
    return bom


def required_materials(bom, quantity):
    """What `quantity` of the finished item needs, scrap allowance included."""
    factor = Decimal(quantity) / bom.output_quantity
    return [(line.item, (line.quantity * factor * (1 + line.scrap_percent / 100)).quantize(Q3, ROUND_HALF_UP))
            for line in bom.lines.select_related('item')]


# ---------------------------------------------------------------------------
# Work orders
# ---------------------------------------------------------------------------
def _warehouse(organization, user, warehouse_id, label):
    warehouse = Warehouse.objects.filter(organization=organization, pk=warehouse_id, active=True).select_related('branch').first()
    if warehouse is None:
        raise ServiceError(f'{label} not found.', 404)
    if not user_can_access_branch(user, warehouse.branch):
        raise ServiceError(f'You do not have access to {warehouse.name}.', 403)
    return warehouse


def _store_work_order_lines(work_order):
    work_order.lines.all().delete()
    WorkOrderLine.objects.bulk_create([
        WorkOrderLine(work_order=work_order, item=item, required_quantity=qty)
        for item, qty in required_materials(work_order.bom, work_order.quantity)])


def _check_dates(start, due):
    if start and due and due < start:
        raise ServiceError('The due date cannot be before the start.')


@transaction.atomic
def create_work_order(organization, user, data):
    _require_inventory(organization)
    bom = BillOfMaterials.objects.filter(organization=organization, pk=data.get('bom_id'), active=True).select_related('item').first()
    if bom is None:
        raise ServiceError('Bill of materials not found.', 404)
    qty = _quantity(data.get('quantity'))
    if qty <= 0:
        raise ServiceError('Enter how many to make.')
    _check_dates(data.get('planned_start'), data.get('due_date'))
    source = _warehouse(organization, user, data.get('source_warehouse_id'), 'Materials warehouse')
    target = _warehouse(organization, user, data.get('target_warehouse_id') or data.get('source_warehouse_id'), 'Finished goods warehouse')
    work_order = WorkOrder.objects.create(
        organization=organization, number=next_number(organization, 'production.workorder', 'WO'), status=WorkOrder.DRAFT,
        created_by=user, bom=bom, item=bom.item, quantity=qty, planned_start=data.get('planned_start'), due_date=data.get('due_date'),
        source_warehouse=source, target_warehouse=target, reference=data.get('reference', ''), notes=data.get('notes', ''))
    _store_work_order_lines(work_order)
    return work_order


@transaction.atomic
def update_work_order(work_order, user, data):
    work_order = WorkOrder.objects.select_for_update().get(pk=work_order.pk)
    _require_status(work_order, (WorkOrder.DRAFT,), 'edited')
    _set_fields(work_order, data, ('planned_start', 'due_date', 'reference', 'notes'))
    _check_dates(work_order.planned_start, work_order.due_date)
    if 'source_warehouse_id' in data:
        work_order.source_warehouse = _warehouse(work_order.organization, user, data['source_warehouse_id'], 'Materials warehouse')
    if 'target_warehouse_id' in data:
        work_order.target_warehouse = _warehouse(work_order.organization, user, data['target_warehouse_id'], 'Finished goods warehouse')
    recalculate = False
    if 'bom_id' in data and data['bom_id'] != work_order.bom_id:
        bom = BillOfMaterials.objects.filter(organization=work_order.organization, pk=data['bom_id'], active=True).select_related('item').first()
        if bom is None:
            raise ServiceError('Bill of materials not found.', 404)
        work_order.bom, work_order.item, recalculate = bom, bom.item, True
    if 'quantity' in data:
        qty = _quantity(data['quantity'])
        if qty <= 0:
            raise ServiceError('Enter how many to make.')
        recalculate = recalculate or qty != work_order.quantity
        work_order.quantity = qty
    work_order.save()
    if recalculate:
        _store_work_order_lines(work_order)
    return work_order


@transaction.atomic
def release_work_order(work_order, user):
    work_order = WorkOrder.objects.select_for_update().get(pk=work_order.pk)
    _require_status(work_order, (WorkOrder.DRAFT,), 'released')
    _require_inventory(work_order.organization)
    work_order.status = WorkOrder.RELEASED
    work_order.save(update_fields=['status', 'updated_at'])
    return work_order


@transaction.atomic
def cancel_work_order(work_order, user):
    work_order = WorkOrder.objects.select_for_update().get(pk=work_order.pk)
    _require_status(work_order, (WorkOrder.DRAFT, WorkOrder.RELEASED, WorkOrder.IN_PROGRESS), 'cancelled')
    if work_order.events.exists():
        raise ServiceError('Materials have been issued or goods recorded. Complete the work order instead.')
    work_order.status = WorkOrder.CANCELLED
    work_order.save(update_fields=['status', 'updated_at'])
    return work_order


def _entry_cost(entry):
    return sum((abs(m.quantity) * m.unit_cost for m in entry.movements.all()), ZERO)


def _log(work_order, user, kind, summary, *, date, quantity=ZERO, cost=ZERO, entry=None):
    return WorkOrderEvent.objects.create(work_order=work_order, kind=kind, event_date=date, summary=summary[:255],
                                         quantity=quantity, cost=cost, stock_entry=entry, created_by=user)


@transaction.atomic
def issue_materials(work_order, user, data):
    """Takes materials out of the source warehouse. `data['lines']` picks quantities; without it everything outstanding is issued."""
    work_order = WorkOrder.objects.select_for_update().get(pk=work_order.pk)
    _require_status(work_order, WorkOrder.OPEN, 'issued materials')
    _require_inventory(work_order.organization)
    locked = {l.pk: l for l in WorkOrderLine.objects.select_for_update().filter(work_order=work_order).select_related('item')}
    requested = data.get('lines')
    if not requested:
        requested = [{'line_id': l.pk, 'quantity': l.outstanding} for l in locked.values() if l.outstanding > 0]

    entry_lines, applied = [], []
    for number, request in enumerate(requested, 1):
        line = locked.get(request.get('line_id'))
        if line is None:
            raise ServiceError(f'Line {number}: that material is not on this work order.', 404)
        qty = _quantity(request.get('quantity'))
        if qty <= 0:
            continue
        if qty > line.outstanding:
            raise ServiceError(f'{line.item.name}: only {line.outstanding} {line.item.unit} still to issue.')
        batch = (request.get('batch_number') or '').strip()
        entry_lines.append({'item_id': line.item_id, 'quantity': qty, 'batch_number': batch})
        applied.append((line, qty))
    if not entry_lines:
        raise ServiceError('Enter a quantity to issue.')

    day = data.get('entry_date') or timezone.localdate()
    entry = stock.create_and_post_entry(work_order.organization, user, {
        'entry_type': 'outward', 'from_warehouse_id': work_order.source_warehouse_id, 'entry_date': day, 'reason': 'Production issue',
        'reference': work_order.number, 'remarks': f'Materials for {work_order.number}',
        'source_type': 'production.issue', 'source_id': work_order.pk, 'lines': entry_lines})

    costs = {}
    for movement in entry.movements.all():
        costs[movement.item_id] = costs.get(movement.item_id, ZERO) + abs(movement.quantity) * movement.unit_cost
    total = ZERO
    for line, qty in applied:
        line.issued_quantity += qty
        line.issued_cost += costs.get(line.item_id, ZERO) * qty / sum((q for l, q in applied if l.item_id == line.item_id), ZERO)
        line.save(update_fields=['issued_quantity', 'issued_cost'])
    total = sum(costs.values(), ZERO)
    work_order.material_cost += total
    work_order.status = WorkOrder.IN_PROGRESS
    work_order.save()
    _log(work_order, user, WorkOrderEvent.ISSUE, f'Issued {len(applied)} material(s) from {work_order.source_warehouse.name}',
         date=day, cost=total, entry=entry)
    events.emit('production.materials_issued', work_order=work_order, entry=entry, user=user)
    return work_order


def _issued_ratio(work_order):
    """How much of the required materials has gone in, as a fraction (the smallest across materials)."""
    ratios = [min(Decimal(1), l.issued_quantity / l.required_quantity) for l in work_order.lines.all() if l.required_quantity > 0]
    return min(ratios) if ratios else Decimal(1)


@transaction.atomic
def record_output(work_order, user, data):
    work_order = WorkOrder.objects.select_for_update().get(pk=work_order.pk)
    _require_status(work_order, (WorkOrder.IN_PROGRESS,), 'given output')
    qty, scrap = _quantity(data.get('quantity')), _quantity(data.get('scrap'))
    if qty <= 0 and scrap <= 0:
        raise ServiceError('Enter how many were made.')
    if qty < 0 or scrap < 0:
        raise ServiceError('Quantities cannot be negative.')

    ratio = _issued_ratio(work_order)
    possible = (work_order.quantity * ratio).quantize(Q3, ROUND_HALF_UP) - work_order.produced_quantity - work_order.scrapped_quantity
    if qty + scrap > possible:
        raise ServiceError(f'Only {max(possible, ZERO)} more can be accounted for with the materials issued so far.'
                           if ratio < 1 else f'Only {max(possible, ZERO)} of the {work_order.quantity} are left to make.')

    day = data.get('entry_date') or timezone.localdate()
    entry, unit_cost = None, ZERO
    if qty > 0:
        denominator = (work_order.quantity * ratio) - work_order.produced_quantity - work_order.scrapped_quantity
        unit_cost = ((work_order.material_cost - work_order.absorbed_cost) / denominator).quantize(Q4)
        entry = stock.create_and_post_entry(work_order.organization, user, {
            'entry_type': 'inward', 'to_warehouse_id': work_order.target_warehouse_id, 'entry_date': day,
            'reference': work_order.number, 'remarks': f'Finished goods from {work_order.number}',
            'source_type': 'production.output', 'source_id': work_order.pk,
            'lines': [{'item_id': work_order.item_id, 'quantity': qty, 'unit_cost': unit_cost,
                       'batch_number': (data.get('batch_number') or '').strip(), 'expiry_date': data.get('expiry_date')}]})
        work_order.absorbed_cost += (unit_cost * qty).quantize(Q4)
    work_order.produced_quantity += qty
    work_order.scrapped_quantity += scrap
    work_order.save()
    parts = [f'{qty} {work_order.item.unit} made'] if qty else []
    if scrap:
        parts.append(f'{scrap} scrapped')
    _log(work_order, user, WorkOrderEvent.OUTPUT, ', '.join(parts), date=day, quantity=qty, cost=(unit_cost * qty).quantize(Decimal('0.01')), entry=entry)
    if entry is not None:
        events.emit('production.output_recorded', work_order=work_order, entry=entry, user=user)
    return work_order


@transaction.atomic
def complete_work_order(work_order, user):
    work_order = WorkOrder.objects.select_for_update().get(pk=work_order.pk)
    _require_status(work_order, (WorkOrder.IN_PROGRESS,), 'completed')
    if work_order.produced_quantity <= 0:
        raise ServiceError('Record some finished goods before completing the work order.')
    leftover = (work_order.material_cost - work_order.absorbed_cost).quantize(Decimal('0.01'))
    work_order.status, work_order.completed_at = WorkOrder.COMPLETED, timezone.now()
    work_order.save()
    _log(work_order, user, WorkOrderEvent.COMPLETE, 'Completed' + (f', {leftover} of material cost written off' if leftover > 0 else ''),
         date=timezone.localdate(), cost=max(leftover, ZERO))
    if leftover > 0:
        events.emit('production.work_order_completed', work_order=work_order, loss=leftover, user=user)
    return work_order


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------
def material_requirements(organization):
    """What open work orders still need, against what is on hand."""
    needs = {}
    for line in WorkOrderLine.objects.filter(work_order__organization=organization, work_order__status__in=WorkOrder.OPEN).select_related('item', 'work_order'):
        if line.outstanding <= 0:
            continue
        row = needs.setdefault(line.item_id, {'item': line.item, 'needed': ZERO, 'orders': set(), 'earliest_due': None})
        row['needed'] += line.outstanding
        row['orders'].add(line.work_order.number)
        due = line.work_order.due_date
        if due and (row['earliest_due'] is None or due < row['earliest_due']):
            row['earliest_due'] = due
    on_hand = {}
    for balance in StockBalance.objects.filter(organization=organization, item_id__in=needs.keys()):
        on_hand[balance.item_id] = on_hand.get(balance.item_id, ZERO) + balance.quantity
    rows = []
    for item_id, row in needs.items():
        have = on_hand.get(item_id, ZERO)
        rows.append({'item': item_id, 'sku': row['item'].sku, 'name': row['item'].name, 'unit': row['item'].unit,
                     'needed': row['needed'], 'on_hand': have, 'short': max(row['needed'] - have, ZERO),
                     'work_orders': sorted(row['orders']), 'earliest_due': row['earliest_due']})
    rows.sort(key=lambda r: (-r['short'], r['name']))
    return rows
