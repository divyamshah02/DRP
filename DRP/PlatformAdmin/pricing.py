"""The price list shown in the price calculator and edited by platform administrators.

The first time it is read, the list is filled from the product catalogue so a new install works at once.
"""
from decimal import Decimal as D

from django.db import transaction

from utils.exceptions import ServiceError

from .models import PriceBundle, PriceItem, PricingSettings

DEFAULT_ITEMS = [
    # key, name, price, is_core, requires, description
    ('core', 'Core ERP Platform', 7499, True, '', 'Company setup, branding, authentication, unlimited users, roles and permissions, dashboard, module activation, notifications and activity logs.'),
    ('procurement', 'Procurement Management', 17999, False, '', 'Vendors, purchase requests, quotations, purchase orders, goods receipts and returns.'),
    ('inventory', 'Inventory Management', 21999, False, '', 'Items, warehouses, stock movements, transfers, adjustments and reorder levels.'),
    ('sales', 'Sales Management', 17999, False, '', 'Customers, quotations, orders, delivery challans, invoices and returns.'),
    ('production', 'Production Management', 34999, False, 'inventory', 'Bills of materials, work orders, material issue, output and wastage.'),
    ('hr', 'HR & Workforce Management', 14999, False, '', 'Employees, attendance, leave, holidays and payroll.'),
    ('finance', 'Finance & Accounts', 24999, False, '', 'Chart of accounts, journals, bills, payments, receivables, payables and reports.'),
]
ALL_MODULES = ['core', 'procurement', 'inventory', 'sales', 'production', 'hr', 'finance']
DEFAULT_BUNDLES = [
    ('Business Essentials', 'Start here', 61999, ['core', 'procurement', 'inventory', 'sales'], False),
    ('Manufacturing Operations', 'Popular', 94999, ['core', 'procurement', 'inventory', 'sales', 'production'], True),
    ('Complete Business ERP', 'Full suite', 128999, ALL_MODULES, False),
]


def ensure_defaults():
    """Fills an empty price list from the catalogue. Never touches prices that already exist."""
    with transaction.atomic():
        if not PriceItem.objects.exists():
            for order, (key, name, price, is_core, requires, description) in enumerate(DEFAULT_ITEMS, 1):
                PriceItem.objects.create(key=key, name=name, price=D(price), is_core=is_core, requires=requires, description=description, sort_order=order * 10)
        if not PriceBundle.objects.exists():
            for order, (name, tag, price, includes, highlight) in enumerate(DEFAULT_BUNDLES, 1):
                PriceBundle.objects.create(name=name, tag=tag, price=D(price), includes=list(includes), highlight=highlight, sort_order=order * 10)
        settings, _ = PricingSettings.objects.get_or_create(pk=1)
    return settings


def _number(value):
    return float(value) if value is not None else 0.0


def catalogue():
    """The whole price list as plain data for the pages."""
    settings = ensure_defaults()
    items = PriceItem.objects.all()
    prices = {item.key: item.price for item in items}
    return {
        'settings': {
            'gst_percent': _number(settings.gst_percent), 'amc_percent': _number(settings.amc_percent), 'amc_minimum': _number(settings.amc_minimum),
            'amc_included_months': settings.amc_included_months, 'shared_hosting_monthly': _number(settings.shared_hosting_monthly),
            'private_hosting_monthly': _number(settings.private_hosting_monthly), 'trial_days': settings.trial_days, 'currency_symbol': settings.currency_symbol,
        },
        'items': [{'key': i.key, 'name': i.name, 'description': i.description, 'price': _number(i.price), 'is_core': i.is_core, 'requires': i.required_keys()} for i in items],
        'bundles': [{
            'id': b.pk, 'name': b.name, 'tag': b.tag, 'price': _number(b.price), 'includes': list(b.includes), 'highlight': b.highlight,
            'separate_price': _number(sum((prices.get(k, D(0)) for k in b.includes), D(0))),
        } for b in PriceBundle.objects.all()],
    }


@transaction.atomic
def save_catalogue(data):
    """Applies an edited price list. `data` has already passed the serializer; this checks the rules that span fields."""
    ensure_defaults()
    items = {i.key: i for i in PriceItem.objects.select_for_update()}
    for row in data['items']:
        item = items.get(row['key'])
        if item is None:
            raise ServiceError(f'Unknown price item "{row["key"]}".')
        item.price = row['price']
        item.description = row.get('description', item.description)
        item.save(update_fields=['price', 'description', 'updated_at'])

    names = set()
    kept = []
    for position, row in enumerate(data['bundles'], 1):
        includes = list(dict.fromkeys(row['includes']))
        unknown = [k for k in includes if k not in items]
        if unknown:
            raise ServiceError(f'{row["name"]}: unknown module "{unknown[0]}".')
        if 'core' not in includes:
            raise ServiceError(f'{row["name"]}: every bundle must include the Core ERP Platform.')
        for key in includes:
            missing = [r for r in items[key].required_keys() if r not in includes]
            if missing:
                raise ServiceError(f'{row["name"]}: {items[key].name} needs {items[missing[0]].name} in the same bundle.')
        if row['name'].strip().lower() in names:
            raise ServiceError(f'Two bundles are called "{row["name"]}".')
        names.add(row['name'].strip().lower())
        values = {'name': row['name'].strip(), 'tag': row.get('tag', '').strip(), 'price': row['price'], 'includes': includes,
                  'highlight': bool(row.get('highlight')), 'sort_order': position * 10}
        bundle = PriceBundle.objects.filter(pk=row.get('id')).first() if row.get('id') else None
        if bundle is None:
            bundle = PriceBundle(**values)
        else:
            for field, value in values.items():
                setattr(bundle, field, value)
        bundle.save()
        kept.append(bundle.pk)
    PriceBundle.objects.exclude(pk__in=kept).delete()

    settings = PricingSettings.objects.select_for_update().get(pk=1)
    for field, value in data['settings'].items():
        setattr(settings, field, value)
    settings.save()
    return catalogue()
