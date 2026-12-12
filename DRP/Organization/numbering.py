"""Document numbers such as "PO-2026-00001".

Every kind of document has a built-in format. A company can change it (prefix, suffix, separator, year,
width, restart each year) and give a branch its own format. Counters are kept per kind, per year
(when numbers restart) and per branch that has its own format, and are locked while a number is taken,
so two people saving at once never get the same number."""
from dataclasses import dataclass

from django.db import transaction
from django.utils import timezone

from utils import request_context
from utils.exceptions import ServiceError

from .models import Branch, DocumentSequence, NumberingRule


@dataclass(frozen=True)
class Numbered:
    key: str
    label: str
    module: str
    prefix: str
    yearly: bool = True


NUMBERED = {n.key: n for n in [
    Numbered('core.task', 'Task', 'core', 'TSK', False),
    Numbered('procurement.request', 'Purchase request', 'procurement', 'PR'),
    Numbered('procurement.quotation', 'Vendor quotation', 'procurement', 'VQ'),
    Numbered('procurement.order', 'Purchase order', 'procurement', 'PO'),
    Numbered('procurement.receipt', 'Goods receipt (GRN)', 'procurement', 'GRN'),
    Numbered('procurement.return', 'Purchase return', 'procurement', 'PRT'),
    Numbered('procurement.vendor', 'Vendor code', 'procurement', 'V', False),
    Numbered('sales.quotation', 'Sales quotation', 'sales', 'QT'),
    Numbered('sales.order', 'Sales order', 'sales', 'SO'),
    Numbered('sales.delivery', 'Delivery challan', 'sales', 'DC'),
    Numbered('sales.invoice', 'Sales invoice', 'sales', 'INV'),
    Numbered('sales.return', 'Sales return', 'sales', 'SRT'),
    Numbered('sales.creditnote', 'Credit note', 'sales', 'CN'),
    Numbered('sales.customer', 'Customer code', 'sales', 'C', False),
    Numbered('inventory.inward', 'Stock inward', 'inventory', 'IN'),
    Numbered('inventory.outward', 'Stock outward', 'inventory', 'OUT'),
    Numbered('inventory.transfer', 'Warehouse transfer', 'inventory', 'TRF'),
    Numbered('inventory.adjustment', 'Stock adjustment', 'inventory', 'ADJ'),
    Numbered('production.workorder', 'Work order (production card)', 'production', 'WO'),
    Numbered('production.bom', 'Bill of materials', 'production', 'BOM', False),
    Numbered('finance.journal', 'Journal entry', 'finance', 'JV'),
    Numbered('finance.bill', 'Bill', 'finance', 'BILL'),
    Numbered('hr.employee', 'Employee code', 'hr', 'E', False),
    Numbered('hr.leave', 'Leave request', 'hr', 'LV'),
    Numbered('hr.payroll', 'Payroll run', 'hr', 'PAY'),
    Numbered('hr.asset', 'Asset tag', 'hr', 'AST', False),
]}


def format_number(number, *, prefix, suffix, separator, include_year, width, year):
    parts = [p for p in (prefix, str(year) if include_year else '') if p]
    return separator.join(parts + [f'{number:0{width}d}']) + suffix


def _current_branch_id(organization):
    """The branch of the person acting, when they work in exactly one branch. Otherwise the company-wide format applies."""
    request = request_context.current_request.get()
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated:
        return None
    from AccessControl.services import get_membership
    membership = get_membership(user)
    if membership is None or membership.organization_id != organization.pk or membership.all_branches:
        return None
    ids = list(membership.branches.values_list('pk', flat=True)[:2])
    return ids[0] if len(ids) == 1 else None


def _rule_for(organization, doc_type, branch_id):
    rules = {r.branch_id: r for r in NumberingRule.objects.filter(organization=organization, doc_type=doc_type)}
    return rules.get(branch_id) if branch_id in rules else rules.get(None)


def next_number(organization, doc_type, prefix, on_date=None, width=5, yearly=True):
    """The next number for this kind of document. `prefix`, `width` and `yearly` are the built-in
    format, used when the company has not set its own."""
    date = on_date or timezone.localdate()
    branch_id = _current_branch_id(organization)
    rule = _rule_for(organization, doc_type, branch_id)
    if rule is None:
        style = dict(prefix=prefix, suffix='', separator='-', include_year=yearly, width=width)
        restart = yearly
        counter_branch = None
    else:
        style = dict(prefix=rule.prefix, suffix=rule.suffix, separator=rule.separator, include_year=rule.include_year, width=rule.width)
        restart = rule.restart_yearly
        counter_branch = rule.branch_id
    key_year = date.year if restart else 0

    with transaction.atomic():
        sequence, _ = DocumentSequence.objects.get_or_create(organization=organization, doc_type=doc_type, year=key_year, branch_id=counter_branch)
        sequence = DocumentSequence.objects.select_for_update().get(pk=sequence.pk)
        sequence.last_number += 1
        sequence.save(update_fields=['last_number', 'updated_at'])
    return format_number(sequence.last_number, year=date.year, **style)


# ---------------------------------------------------------------------------
# Managing the rules
# ---------------------------------------------------------------------------
def built_in(doc_type):
    item = NUMBERED[doc_type]
    return dict(prefix=item.prefix, suffix='', separator='-', include_year=item.yearly, restart_yearly=item.yearly, width=5)


def effective_style(organization, doc_type, branch_id=None):
    """The format in force for this kind of document and branch (the company-wide rule when the branch has none)."""
    rule = _rule_for(organization, doc_type, branch_id)
    if rule is None:
        return built_in(doc_type), None
    return dict(prefix=rule.prefix, suffix=rule.suffix, separator=rule.separator, include_year=rule.include_year,
                restart_yearly=rule.restart_yearly, width=rule.width), rule


def counter_value(organization, doc_type, style, branch_id, on_date=None):
    date = on_date or timezone.localdate()
    year = date.year if style['restart_yearly'] else 0
    row = DocumentSequence.objects.filter(organization=organization, doc_type=doc_type, year=year, branch_id=branch_id).first()
    return row.last_number if row else 0


def example(style, number, on_date=None):
    date = on_date or timezone.localdate()
    return format_number(number, prefix=style['prefix'], suffix=style['suffix'], separator=style['separator'],
                         include_year=style['include_year'], width=style['width'], year=date.year)


def _signature(style):
    """What makes two formats produce the same text for the same number."""
    return (style['prefix'], style['suffix'], style['separator'], style['include_year'], style['width'])


@transaction.atomic
def save_rule(organization, data, rule=None):
    doc_type = rule.doc_type if rule else data.get('doc_type')
    if doc_type not in NUMBERED:
        raise ServiceError('Choose what kind of document this is for.')
    branch = None
    branch_id = rule.branch_id if rule else data.get('branch_id')
    if branch_id:
        branch = Branch.objects.filter(organization=organization, pk=branch_id, active=True).first()
        if branch is None:
            raise ServiceError('Branch not found.', 404)
    if rule is None:
        rule = NumberingRule.objects.filter(organization=organization, doc_type=doc_type, branch=branch).first() or \
            NumberingRule(organization=organization, doc_type=doc_type, branch=branch, **built_in_fields(doc_type))

    was_yearly = rule.restart_yearly if rule.pk else (built_in(doc_type)['restart_yearly'] if rule.branch_id is None else None)
    for field, limit in (('prefix', 12), ('suffix', 12), ('separator', 2)):
        if field in data:
            value = (data[field] or '').strip() if field != 'separator' else (data[field] or '')
            if len(value) > limit:
                raise ServiceError(f'The {field} can be up to {limit} characters.')
            if not all(c.isalnum() or c in '-_/.#' for c in value):
                raise ServiceError(f'The {field} can only use letters, numbers and - _ / . #')
            setattr(rule, field, value)
    for field in ('include_year', 'restart_yearly'):
        if field in data:
            setattr(rule, field, bool(data[field]))
    if 'width' in data:
        width = data['width']
        if not isinstance(width, int) or not 1 <= width <= 10:
            raise ServiceError('The number of digits must be between 1 and 10.')
        rule.width = width
    if rule.restart_yearly and not rule.include_year:
        raise ServiceError('Numbers that start again every year must show the year, or two years would repeat the same numbers.')
    if not (rule.prefix or rule.suffix or rule.include_year):
        raise ServiceError('Add a prefix, a suffix or the year, so numbers do not look like plain counts.')

    mine = _signature(dict(prefix=rule.prefix, suffix=rule.suffix, separator=rule.separator, include_year=rule.include_year, width=rule.width))
    clash = 'Another branch, or the company-wide format, looks exactly like this. Give it its own prefix or suffix so numbers never repeat.'
    for other in NumberingRule.objects.filter(organization=organization, doc_type=doc_type).exclude(pk=rule.pk):
        if _signature(dict(prefix=other.prefix, suffix=other.suffix, separator=other.separator, include_year=other.include_year, width=other.width)) == mine:
            raise ServiceError(clash)
    if rule.branch_id is not None and not NumberingRule.objects.filter(organization=organization, doc_type=doc_type, branch__isnull=True).exists() \
            and _signature(built_in(doc_type)) == mine:
        raise ServiceError(clash)
    rule.save()
    if was_yearly is not None and was_yearly != rule.restart_yearly:
        _carry_counter(organization, doc_type, rule.branch_id, was_yearly, rule.restart_yearly)

    if data.get('next_number') not in (None, ''):
        wanted = data['next_number']
        if not isinstance(wanted, int) or wanted < 1:
            raise ServiceError('The next number must be a whole number of 1 or more.')
        year = timezone.localdate().year if rule.restart_yearly else 0
        sequence, _ = DocumentSequence.objects.get_or_create(organization=organization, doc_type=doc_type, year=year, branch=rule.branch)
        sequence = DocumentSequence.objects.select_for_update().get(pk=sequence.pk)
        if wanted - 1 < sequence.last_number:
            raise ServiceError(f'Numbers up to {sequence.last_number} are already used. Choose {sequence.last_number + 1} or higher.')
        sequence.last_number = wanted - 1
        sequence.save(update_fields=['last_number', 'updated_at'])
    return rule


def _carry_counter(organization, doc_type, branch_id, was_yearly, is_yearly):
    """Switching between "restart every year" and "never restart" changes which counter is used. The new one carries on
    from the old one, so a number that was already issued is never issued again."""
    year = timezone.localdate().year
    old = DocumentSequence.objects.filter(organization=organization, doc_type=doc_type, year=year if was_yearly else 0, branch_id=branch_id).first()
    if old is None:
        return
    new, _ = DocumentSequence.objects.get_or_create(organization=organization, doc_type=doc_type, year=year if is_yearly else 0, branch_id=branch_id)
    if new.last_number < old.last_number:
        new.last_number = old.last_number
        new.save(update_fields=['last_number', 'updated_at'])


def built_in_fields(doc_type):
    base = built_in(doc_type)
    return dict(prefix=base['prefix'], suffix='', separator='-', include_year=base['include_year'], restart_yearly=base['restart_yearly'], width=5)


def reset_rule(rule):
    """Back to the company-wide format (branch rule) or the built-in format (company-wide rule). Counters keep their place."""
    rule.delete()
