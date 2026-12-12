"""How the other modules' documents reach the books.

Sales, Procurement, HR and Production announce what happened (see utils.events); the handlers
here turn it into journal entries when Finance is switched on for the organization. Each entry
carries the document it came from, so cancelling the document reverses its entry.

  Sales invoice issued      Dr Accounts receivable            Cr Sales revenue, Sales tax payable
  Customer payment          Dr Cash or Bank                   Cr Accounts receivable
  Credit note issued        Dr Sales returns, Sales tax       Cr Accounts receivable
  Delivery posted           Dr Cost of goods sold             Cr Inventory            (at stock cost)
  Sales return posted       Dr Inventory                      Cr Cost of goods sold
  Goods receipt posted      Dr Inventory                      Cr Goods received not invoiced
  Purchase return posted    Dr Goods received not invoiced    Cr Inventory
  Payroll approved          Dr Salaries and wages             Cr Salaries payable, Payroll deductions
  Payroll paid              Dr Salaries payable               Cr Cash or Bank
  Materials issued to work  Dr Work in progress               Cr Inventory
  Finished goods received   Dr Inventory                      Cr Work in progress
"""
from AccessControl.services import get_enabled_module_keys
from utils import events

from . import services as books

ZERO = 0


def _active(organization):
    return 'finance' in get_enabled_module_keys(organization)


def _entry_value(stock_entry):
    """What the stock moved by a stock entry was worth, at the cost recorded on its movements."""
    if stock_entry is None:
        return ZERO
    return sum((abs(m.quantity) * m.unit_cost for m in stock_entry.movements.all()), ZERO)


def _post(organization, user, source_type, source_id, date, memo, lines):
    """Posts once per source document, skipping zero-value entries."""
    if not _active(organization) or books.has_entry(organization, source_type, source_id):
        return
    lines = [l for l in lines if l.get('debit') or l.get('credit')]
    if not lines:
        return
    books.post_journal(organization, user, date=date, memo=memo, lines=lines, source_type=source_type, source_id=source_id)


def _void(organization, user, source_type, source_id):
    if _active(organization):
        books.void_source(organization, user, source_type, source_id)


# ---- Sales ---------------------------------------------------------------------
@events.on('sales.invoice_issued')
def invoice_issued(invoice, user):
    _post(invoice.organization, user, 'sales.invoice', invoice.pk, invoice.invoice_date,
          f'Invoice {invoice.number} to {invoice.customer.name}',
          [{'account': books.RECEIVABLE, 'debit': invoice.total},
           {'account': books.REVENUE, 'credit': invoice.subtotal},
           {'account': books.SALES_TAX, 'credit': invoice.tax_total}])


@events.on('sales.invoice_cancelled')
def invoice_cancelled(invoice, user):
    _void(invoice.organization, user, 'sales.invoice', invoice.pk)


@events.on('sales.payment_recorded')
def payment_recorded(payment, user):
    invoice = payment.invoice
    if not _active(invoice.organization):
        return
    cash = books.payment_account(invoice.organization, payment.method)
    refund = payment.amount < 0
    amount = abs(payment.amount)
    _post(invoice.organization, user, 'sales.payment', payment.pk, payment.payment_date,
          f"{'Refund' if refund else 'Payment'} on {invoice.number} ({invoice.customer.name})",
          [{'account': books.RECEIVABLE if refund else cash, 'debit': amount},
           {'account': cash if refund else books.RECEIVABLE, 'credit': amount}])


@events.on('sales.payment_removed')
def payment_removed(payment_id, invoice, user):
    _void(invoice.organization, user, 'sales.payment', payment_id)


@events.on('sales.credit_note_issued')
def credit_note_issued(credit_note, user):
    _post(credit_note.organization, user, 'sales.creditnote', credit_note.pk, credit_note.credit_date,
          f'Credit note {credit_note.number} to {credit_note.customer.name}',
          [{'account': books.RETURNS, 'debit': credit_note.subtotal},
           {'account': books.SALES_TAX, 'debit': credit_note.tax_total},
           {'account': books.RECEIVABLE, 'credit': credit_note.total}])


@events.on('sales.credit_note_cancelled')
def credit_note_cancelled(credit_note, user):
    _void(credit_note.organization, user, 'sales.creditnote', credit_note.pk)


@events.on('sales.delivery_posted')
def delivery_posted(delivery, user):
    value = _entry_value(delivery.stock_entry)
    _post(delivery.organization, user, 'sales.delivery', delivery.pk, delivery.delivery_date,
          f'Cost of delivery {delivery.number}',
          [{'account': books.COGS, 'debit': value}, {'account': books.INVENTORY, 'credit': value}])


@events.on('sales.delivery_cancelled')
def delivery_cancelled(delivery, user):
    _void(delivery.organization, user, 'sales.delivery', delivery.pk)


@events.on('sales.return_posted')
def sales_return_posted(sales_return, user):
    value = _entry_value(sales_return.stock_entry)
    _post(sales_return.organization, user, 'sales.return', sales_return.pk, sales_return.return_date,
          f'Goods back from customer, {sales_return.number}',
          [{'account': books.INVENTORY, 'debit': value}, {'account': books.COGS, 'credit': value}])


@events.on('sales.return_cancelled')
def sales_return_cancelled(sales_return, user):
    _void(sales_return.organization, user, 'sales.return', sales_return.pk)


# ---- Procurement ------------------------------------------------------------------
@events.on('procurement.receipt_posted')
def receipt_posted(receipt, user):
    value = _entry_value(receipt.stock_entry)
    _post(receipt.organization, user, 'procurement.receipt', receipt.pk, receipt.receipt_date,
          f'Goods receipt {receipt.number} from {receipt.vendor.name}',
          [{'account': books.INVENTORY, 'debit': value}, {'account': books.GRNI, 'credit': value}])


@events.on('procurement.receipt_cancelled')
def receipt_cancelled(receipt, user):
    _void(receipt.organization, user, 'procurement.receipt', receipt.pk)


@events.on('procurement.return_posted')
def purchase_return_posted(purchase_return, user):
    value = _entry_value(purchase_return.stock_entry)
    _post(purchase_return.organization, user, 'procurement.return', purchase_return.pk, purchase_return.return_date,
          f'Goods returned to vendor, {purchase_return.number}',
          [{'account': books.GRNI, 'debit': value}, {'account': books.INVENTORY, 'credit': value}])


@events.on('procurement.return_cancelled')
def purchase_return_cancelled(purchase_return, user):
    _void(purchase_return.organization, user, 'procurement.return', purchase_return.pk)


# ---- HR -----------------------------------------------------------------------------
@events.on('hr.payroll_approved')
def payroll_approved(run, user):
    withheld = sum((line.other_deductions for line in run.lines.all()), ZERO)
    _post(run.organization, user, 'hr.payroll', run.pk, run.pay_date or run.period_end, f'Payroll {run.number}',
          [{'account': books.SALARIES, 'debit': run.total_net + withheld},
           {'account': books.SALARIES_PAYABLE, 'credit': run.total_net},
           {'account': books.DEDUCTIONS_PAYABLE, 'credit': withheld}])


@events.on('hr.payroll_cancelled')
def payroll_cancelled(run, user):
    _void(run.organization, user, 'hr.payroll', run.pk)
    _void(run.organization, user, 'hr.payrollpay', run.pk)


@events.on('hr.payroll_paid')
def payroll_paid(run, user, payment_date, method):
    if not _active(run.organization):
        return
    cash = books.payment_account(run.organization, method)
    _post(run.organization, user, 'hr.payrollpay', run.pk, payment_date, f'Salaries paid, {run.number}',
          [{'account': books.SALARIES_PAYABLE, 'debit': run.total_net}, {'account': cash, 'credit': run.total_net}])


# ---- Production ------------------------------------------------------------------------
@events.on('production.materials_issued')
def materials_issued(work_order, entry, user):
    value = _entry_value(entry)
    _post(work_order.organization, user, 'production.issue', entry.pk, entry.entry_date,
          f'Materials issued to {work_order.number}',
          [{'account': books.WIP, 'debit': value}, {'account': books.INVENTORY, 'credit': value}])


@events.on('production.output_recorded')
def output_recorded(work_order, entry, user):
    value = _entry_value(entry)
    _post(work_order.organization, user, 'production.output', entry.pk, entry.entry_date,
          f'Finished goods from {work_order.number}',
          [{'account': books.INVENTORY, 'debit': value}, {'account': books.WIP, 'credit': value}])


# ---- Switching Finance on late ------------------------------------------------------------
def backfill(organization):
    """Posts the documents that already exist when Finance is switched on for an organization that was
    using the other modules first. Safe to repeat: every document is posted once."""
    enabled = get_enabled_module_keys(organization)
    if 'finance' not in enabled:
        return
    if 'sales' in enabled:
        from Sales.models import CreditNote, Delivery, InvoicePayment, SalesInvoice, SalesReturn
        for invoice in SalesInvoice.objects.filter(
                organization=organization, status__in=(SalesInvoice.ISSUED, SalesInvoice.PARTIAL, SalesInvoice.PAID, SalesInvoice.CREDITED)
        ).select_related('customer').order_by('id'):
            invoice_issued(invoice, invoice.issued_by or invoice.created_by)
        for payment in InvoicePayment.objects.filter(invoice__organization=organization).select_related('invoice__customer').order_by('id'):
            payment_recorded(payment, payment.created_by)
        for note in CreditNote.objects.filter(organization=organization, status=CreditNote.ISSUED).select_related('customer').order_by('id'):
            credit_note_issued(note, note.issued_by or note.created_by)
        for delivery in Delivery.objects.filter(organization=organization, status=Delivery.POSTED).select_related('stock_entry').order_by('id'):
            delivery_posted(delivery, delivery.posted_by or delivery.created_by)
        for record in SalesReturn.objects.filter(organization=organization, status=SalesReturn.POSTED).select_related('stock_entry').order_by('id'):
            sales_return_posted(record, record.posted_by or record.created_by)
    if 'procurement' in enabled:
        from Procurement.models import GoodsReceipt, PurchaseReturn
        for receipt in GoodsReceipt.objects.filter(organization=organization, status=GoodsReceipt.POSTED).select_related('vendor', 'stock_entry').order_by('id'):
            receipt_posted(receipt, receipt.posted_by or receipt.created_by)
        for record in PurchaseReturn.objects.filter(organization=organization, status=PurchaseReturn.POSTED).select_related('stock_entry').order_by('id'):
            purchase_return_posted(record, record.posted_by or record.created_by)


@events.on('production.work_order_completed')
def work_order_completed(work_order, loss, user):
    """Material cost that did not end up in finished goods (scrap, shortfalls) is written off."""
    _post(work_order.organization, user, 'production.loss', work_order.pk, work_order.completed_at.date(),
          f'Production loss on {work_order.number}',
          [{'account': books.COGS, 'debit': loss}, {'account': books.WIP, 'credit': loss}])
