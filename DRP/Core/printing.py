"""Printed documents: quotations, invoices, delivery challans, purchase orders and production cards.

Each kind of document is turned into one plain structure (title, parties, facts, a table, totals, signatures).
A layout only decides how that structure looks, so every layout works for every document, and the same
HTML gives the on-screen print view and the PDF."""
import base64
import mimetypes
from datetime import date
from decimal import Decimal

from django.conf import settings
from django.template.loader import render_to_string

from AccessControl.services import apply_scope, get_enabled_module_keys
from utils.exceptions import ServiceError

from .files import resolve_link

CURRENCY_SYMBOLS = {'USD': '$', 'EUR': '€', 'GBP': '£', 'INR': '₹', 'JPY': '¥', 'AUD': 'A$', 'CAD': 'C$', 'AED': 'AED ', 'CHF': 'CHF '}
ZERO = Decimal('0')


# ---------------------------------------------------------------------------
# Formatting that follows the organization's settings
# ---------------------------------------------------------------------------
class Formatter:
    def __init__(self, org_settings):
        self.currency = org_settings.currency
        self.number_format = org_settings.number_format
        self.date_format = org_settings.date_format

    def _group(self, text):
        whole, _, fraction = text.partition('.')
        sign = '-' if whole.startswith('-') else ''
        whole = whole.lstrip('-')
        if self.number_format == 'indian' and len(whole) > 3:
            head, tail = whole[:-3], whole[-3:]
            parts = []
            while len(head) > 2:
                parts.insert(0, head[-2:])
                head = head[:-2]
            whole = ','.join(([head] if head else []) + parts + [tail])
        else:
            whole = f'{int(whole):,}'
        if self.number_format == 'european':
            whole, mark = whole.replace(',', '.'), ','
        else:
            mark = '.'
        return sign + whole + (mark + fraction if fraction else '')

    def money(self, value):
        value = Decimal(value or 0)
        symbol = CURRENCY_SYMBOLS.get(self.currency, self.currency + ' ')
        text = self._group(f'{abs(value):.2f}')
        return ('-' if value < 0 else '') + symbol + text

    def quantity(self, value):
        value = Decimal(value or 0)
        text = f'{value:.3f}'.rstrip('0').rstrip('.')
        return self._group(text or '0')

    def percent(self, value):
        value = Decimal(value or 0)
        return f'{value.normalize():f}%' if value else ''

    def date(self, value):
        if not value:
            return ''
        if self.date_format == 'DD/MM/YYYY':
            return value.strftime('%d/%m/%Y')
        if self.date_format == 'MM/DD/YYYY':
            return value.strftime('%m/%d/%Y')
        return value.isoformat()


def _lines(*parts):
    return [p for p in parts if p]


def _party(label, record, address=None):
    if record is None:
        return None
    return {'label': label, 'name': record.name,
            'lines': _lines(*(address if address is not None else [record.address]), record.email, record.phone,
                            f'Tax no. {record.tax_number}' if record.tax_number else '')}


def _item_name(line):
    if line.item_id:
        return f'{line.description or line.item.name}' + (f' ({line.item.sku})' if line.item.sku else '')
    return line.description


# ---------------------------------------------------------------------------
# One builder per kind of document: returns the plain structure
# ---------------------------------------------------------------------------
def _priced(doc, fmt, title, facts, parties, extra_totals=()):
    rows = []
    has_discount = any(l.discount_percent for l in doc.lines.all())
    has_tax = any(l.tax_percent for l in doc.lines.all())
    columns = [{'label': 'Description'}, {'label': 'Qty', 'right': True}, {'label': 'Unit'}, {'label': 'Unit price', 'right': True}]
    if has_discount:
        columns.append({'label': 'Disc.', 'right': True})
    if has_tax:
        columns.append({'label': 'Tax', 'right': True})
    columns.append({'label': 'Amount', 'right': True})
    for line in doc.lines.select_related('item'):
        row = [_item_name(line) + (f'\n{line.remarks}' if line.remarks else ''), fmt.quantity(line.quantity), line.unit or '', fmt.money(line.unit_price)]
        if has_discount:
            row.append(fmt.percent(line.discount_percent))
        if has_tax:
            row.append(fmt.percent(line.tax_percent))
        row.append(fmt.money(line.line_net if has_tax else line.line_total))
        rows.append(row)
    totals = [('Subtotal', fmt.money(doc.subtotal), False)]
    if has_tax or doc.tax_total:
        totals.append(('Tax', fmt.money(doc.tax_total), False))
    totals.append(('Total', fmt.money(doc.total), True))
    totals.extend(extra_totals)
    return {'title': title, 'number': doc.number, 'status': doc.get_status_display(), 'facts': facts, 'parties': [p for p in parties if p],
            'columns': columns, 'rows': rows, 'totals': totals, 'notes': doc.notes, 'signatures': []}


def build_quotation(doc, fmt):
    return _priced(doc, fmt, 'Quotation', [('Date', fmt.date(doc.quotation_date)), ('Valid until', fmt.date(doc.valid_until)), ('Reference', doc.reference)],
                   [_party('Quotation for', doc.customer)])


def build_sales_order(doc, fmt):
    facts = [('Order date', fmt.date(doc.order_date)), ('Delivery by', fmt.date(doc.delivery_date)), ('Reference', doc.reference),
             ('Payment terms', f'{doc.payment_terms_days} days' if doc.payment_terms_days else '')]
    return _priced(doc, fmt, 'Sales order', facts,
                   [_party('Customer', doc.customer), _party('Ship to', doc.customer, [doc.customer.shipping_address or doc.customer.address])])


def build_invoice(doc, fmt):
    facts = [('Invoice date', fmt.date(doc.invoice_date)), ('Due date', fmt.date(doc.due_date)), ('Reference', doc.reference),
             ('Order', doc.sales_order.number if doc.sales_order_id else '')]
    extra = []
    if doc.paid_amount:
        extra.append(('Paid', fmt.money(doc.paid_amount), False))
    if doc.credited_amount:
        extra.append(('Credited', fmt.money(doc.credited_amount), False))
    if extra:
        extra.append(('Balance due', fmt.money(doc.balance), True))
    return _priced(doc, fmt, 'Invoice', facts, [_party('Bill to', doc.customer)], extra)


def build_credit_note(doc, fmt):
    facts = [('Date', fmt.date(doc.credit_date)), ('Against invoice', doc.invoice.number if doc.invoice_id else ''), ('Reason', doc.reason)]
    return _priced(doc, fmt, 'Credit note', facts, [_party('Customer', doc.customer)])


def build_purchase_order(doc, fmt):
    facts = [('Order date', fmt.date(doc.order_date)), ('Expected by', fmt.date(doc.expected_date)), ('Reference', doc.reference),
             ('Payment terms', f'{doc.payment_terms_days} days' if doc.payment_terms_days else '')]
    parties = [_party('Vendor', doc.vendor)]
    if doc.delivery_warehouse_id:
        parties.append({'label': 'Deliver to', 'name': doc.delivery_warehouse.name, 'lines': _lines(doc.delivery_warehouse.address)})
    result = _priced(doc, fmt, 'Purchase order', facts, parties)
    result['signatures'] = ['Authorised by']
    return result


def build_delivery(doc, fmt):
    rows = [[_item_name(l), fmt.quantity(l.quantity), l.unit or '', l.batch_number or '', l.remarks or ''] for l in doc.lines.select_related('item')]
    facts = [('Delivery date', fmt.date(doc.delivery_date)), ('Order', doc.sales_order.number if doc.sales_order_id else ''),
             ('Transport', doc.transport), ('From', doc.warehouse.name if doc.warehouse_id else '')]
    return {'title': 'Delivery challan', 'number': doc.number, 'status': doc.get_status_display(), 'facts': facts,
            'parties': [_party('Deliver to', doc.customer, [doc.customer.shipping_address or doc.customer.address])],
            'columns': [{'label': 'Item'}, {'label': 'Qty', 'right': True}, {'label': 'Unit'}, {'label': 'Batch'}, {'label': 'Remarks'}],
            'rows': rows, 'totals': [], 'notes': doc.notes, 'signatures': ['Prepared by', 'Driver', 'Received by (name, signature, date)']}


def build_work_order(doc, fmt):
    facts = [('Product', f'{doc.item.name} ({doc.item.sku})'), ('Quantity to make', f'{fmt.quantity(doc.quantity)} {doc.item.unit}'),
             ('Made so far', fmt.quantity(doc.produced_quantity)), ('Scrapped', fmt.quantity(doc.scrapped_quantity) if doc.scrapped_quantity else ''),
             ('Planned start', fmt.date(doc.planned_start)), ('Due date', fmt.date(doc.due_date)),
             ('Issue materials from', doc.source_warehouse.name if doc.source_warehouse_id else ''),
             ('Finished goods to', doc.target_warehouse.name if doc.target_warehouse_id else ''), ('Reference', doc.reference),
             ('Bill of materials', str(doc.bom) if doc.bom_id else '')]
    rows = [[l.item.name, l.item.sku, fmt.quantity(l.required_quantity), fmt.quantity(l.issued_quantity), l.item.unit, ''] for l in doc.lines.select_related('item')]
    return {'title': 'Production card', 'number': doc.number, 'status': doc.get_status_display(), 'facts': facts, 'parties': [],
            'columns': [{'label': 'Material'}, {'label': 'SKU'}, {'label': 'Needed', 'right': True}, {'label': 'Issued', 'right': True}, {'label': 'Unit'}, {'label': 'Checked'}],
            'rows': rows, 'totals': [], 'notes': doc.notes, 'signatures': ['Planned by', 'Supervisor', 'Quality check']}


TYPES = {
    'sales.quotation': ('sales-api/quotations', build_quotation),
    'sales.order': ('sales-api/orders', build_sales_order),
    'sales.invoice': ('sales-api/invoices', build_invoice),
    'sales.creditnote': ('sales-api/credit-notes', build_credit_note),
    'sales.delivery': ('sales-api/deliveries', build_delivery),
    'procurement.order': ('procurement-api/orders', build_purchase_order),
    'production.workorder': ('production-api/work-orders', build_work_order),
}


# ---------------------------------------------------------------------------
# Finding the document, then rendering it
# ---------------------------------------------------------------------------
def get_document(user, organization, doc_type, pk):
    """The document, if the user may see it. Anything else is a plain "not found"."""
    entry = TYPES.get(doc_type)
    target = resolve_link(entry[0]) if entry else None
    if target is None or doc_type.split('.')[0] not in get_enabled_module_keys(organization):
        raise ServiceError('This kind of document cannot be printed.', 404)
    model, permission, owner = target
    document = apply_scope(user, model.objects.filter(organization=organization, pk=pk), permission, owner_field=owner,
                           branch_field=None, department_field=None).first()
    if document is None:
        raise ServiceError('Document not found.', 404)
    return document


def _logo_data(org_settings):
    """The logo as a data URI, so the PDF never has to fetch anything over the network."""
    if not org_settings.logo:
        return ''
    try:
        with org_settings.logo.open('rb') as handle:
            content = handle.read()
    except OSError:
        return ''
    kind = mimetypes.guess_type(org_settings.logo.name)[0] or 'image/png'
    return f'data:{kind};base64,{base64.b64encode(content).decode()}'


def layout_choices():
    return [item for item in settings.DRP_TEMPLATES]


def render_document(user, organization, doc_type, pk, *, layout=None, show_logo=None, pdf=False, query=''):
    document = get_document(user, organization, doc_type, pk)
    org_settings = organization.settings
    fmt = Formatter(org_settings)
    keys = [item['key'] for item in layout_choices()]
    layout = layout if layout in keys else (org_settings.print_layout if org_settings.print_layout in keys else keys[0])
    show_logo = org_settings.print_show_logo if show_logo is None else show_logo
    logo = _logo_data(org_settings) if show_logo else ''
    structure = TYPES[doc_type][1](document, fmt)
    structure['rows'] = [[{'text': cell, 'right': bool(column.get('right'))} for cell, column in zip(row, structure['columns'])] for row in structure['rows']]
    company = {
        'name': org_settings.organization.legal_name or organization.name, 'logo': logo,
        'lines': _lines(org_settings.address, ', '.join(p for p in (org_settings.city, org_settings.state, org_settings.postal_code) if p), org_settings.country),
        'contact': _lines(organization.email, organization.contact_number, org_settings.website),
        'tax_id': org_settings.tax_id,
    }
    context = {
        'doc': structure, 'company': company, 'layout': layout, 'layouts': layout_choices(), 'show_logo': bool(show_logo), 'has_logo': bool(org_settings.logo),
        'primary': org_settings.brand_primary, 'accent': org_settings.brand_accent, 'footer': org_settings.print_footer, 'pdf': pdf,
        'doc_type': doc_type, 'doc_id': document.pk, 'printed_on': fmt.date(date.today()),
        'css_template': f'print/layouts/{layout}.html',
    }
    return render_to_string('print/document.html', context), structure


def to_pdf(html):
    from weasyprint import HTML
    return HTML(string=html, base_url=None).write_pdf()
