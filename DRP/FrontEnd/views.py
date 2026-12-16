from django.conf import settings
from django.http import HttpResponse, HttpResponseNotFound
from django.utils.html import escape
from django.shortcuts import render, redirect
from rest_framework import viewsets

from AccessControl.services import get_access_denial, require_organization
from utils.decorators import check_authentication, check_platform_page, check_page_authentication, handle_exceptions


class AppViewSet(viewsets.ViewSet):
    """Entry point: signed-in users go to the dashboard, everyone else to the login page."""

    @handle_exceptions
    @check_page_authentication()
    def list(self, request):
        return redirect('dashboard-list')


class LoginViewSet(viewsets.ViewSet):

    @handle_exceptions
    def list(self, request):
        user = request.user
        if user.is_authenticated and not get_access_denial(request, user):
            return redirect('dashboard-list')
        return render(request, 'login.html')


class DashboardViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication()
    def list(self, request):
        from AccessControl.services import is_platform_admin
        if is_platform_admin(request.user):
            return render(request, 'platform/dashboard.html')
        return render(request, 'dashboard.html')


class UsersPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('core.user.view')
    def list(self, request):
        return render(request, 'users.html')


class BranchesPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('core.branch.view')
    def list(self, request):
        return render(request, 'branches.html')


class DepartmentsPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('core.department.view')
    def list(self, request):
        return render(request, 'departments.html')


class DesignSystemViewSet(viewsets.ViewSet):
    """Living reference of every template, component and brand token (development only)."""

    @handle_exceptions
    def list(self, request):
        if not settings.DEBUG:
            return HttpResponseNotFound()
        return render(request, 'design_system.html')


# ---------------------------------------------------------------------------
# Inventory pages
# ---------------------------------------------------------------------------
def _table_page(request, title, subtitle, table_id, script, init):
    """One shape for every "heading + table" page: a card the page script fills."""
    return render(request, 'table_page.html', {
        'page': {'title': title, 'subtitle': subtitle, 'table_id': table_id, 'script': script, 'init': init},
    })


class InvStockPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('inventory.stock.view')
    def list(self, request):
        return _table_page(request, 'Stock', 'What you have, where it is and what it is worth.',
                           'stock-table', 'js/inventory/stock.js', 'StockPageInit')


class InvLedgerPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('inventory.stock.view')
    def list(self, request):
        return _table_page(request, 'Stock ledger', 'Every stock movement, newest first.',
                           'ledger-table', 'js/inventory/ledger.js', 'LedgerPageInit')


class InvItemsPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('inventory.item.view')
    def list(self, request):
        return _table_page(request, 'Items', 'Everything you stock, with its unit and reorder level.',
                           'items-table', 'js/inventory/items.js', 'ItemsPageInit')


class InvCategoriesPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('inventory.category.view')
    def list(self, request):
        return _table_page(request, 'Item categories', 'Groups that make items easier to find and report on.',
                           'categories-table', 'js/inventory/categories.js', 'CategoriesPageInit')


class InvWarehousesPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('inventory.warehouse.view')
    def list(self, request):
        return _table_page(request, 'Warehouses', 'The places where stock is kept.',
                           'warehouses-table', 'js/inventory/warehouses.js', 'WarehousesPageInit')


class InvEntriesPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('inventory.entry.view')
    def list(self, request):
        return _table_page(request, 'Stock entries', 'Receipts, issues, transfers and adjustments.',
                           'entries-table', 'js/inventory/entries.js', 'EntriesPageInit')

    @handle_exceptions
    @check_page_authentication('inventory.entry.view')
    def retrieve(self, request, pk):
        if not str(pk).isdigit():
            return HttpResponseNotFound()
        return render(request, 'inventory/entry_detail.html', {'entry_id': int(pk)})


class InvEntryFormPageViewSet(viewsets.ViewSet):
    """New entry (?type=inward|outward|transfer|adjustment) or edit a draft (?id=)."""

    @handle_exceptions
    @check_page_authentication('inventory.entry.manage')
    def list(self, request):
        entry_id = request.GET.get('id', '')
        entry_type = request.GET.get('type', '')
        if entry_id and not entry_id.isdigit():
            return HttpResponseNotFound()
        if not entry_id and entry_type not in ('inward', 'outward', 'transfer', 'adjustment'):
            return redirect('inv-entries-list')
        return render(request, 'inventory/entry_form.html', {
            'entry_id': int(entry_id) if entry_id else 0, 'entry_type': entry_type,
        })


# ---------------------------------------------------------------------------
# Business documents: list + detail page and a form page per document type
# ---------------------------------------------------------------------------
def document_pages(*, view, manage, title, subtitle, table_id, script, list_init, detail_init, form_init,
                   back_url, back_label):
    """Builds the three page viewsets every document type needs: the list and the detail page
    (/<kind>/ and /<kind>/<id>/), and the create/edit form (/<kind>-form/?id=)."""

    def page(extra=None):
        return {'script': script, 'back_url': back_url, 'back_label': back_label, **(extra or {})}

    class DocumentPages(viewsets.ViewSet):
        @handle_exceptions
        @check_page_authentication(view)
        def list(self, request):
            return _table_page(request, title, subtitle, table_id, script, list_init)

        @handle_exceptions
        @check_page_authentication(view)
        def retrieve(self, request, pk):
            if not str(pk).isdigit():
                return HttpResponseNotFound()
            return render(request, 'document_detail.html', {'page': page({'init': detail_init, 'id': int(pk)})})

    class DocumentForm(viewsets.ViewSet):
        @handle_exceptions
        @check_page_authentication(manage)
        def list(self, request):
            document_id = request.GET.get('id', '')
            if document_id and not document_id.isdigit():
                return HttpResponseNotFound()
            return render(request, 'document_form.html', {
                'page': page({'init': form_init, 'id': int(document_id) if document_id else 0})})

    return DocumentPages, DocumentForm


ProcRequestPages, ProcRequestForm = document_pages(
    view='procurement.request.view', manage='procurement.request.manage', title='Purchase requests',
    subtitle='What the business needs to buy, before it is ordered.', table_id='requests-table',
    script='js/procurement/requests.js', list_init='RequestsListInit', detail_init='RequestDetailInit',
    form_init='RequestFormInit', back_url='/procurement/requests/', back_label='Purchase requests')

ProcQuotationPages, ProcQuotationForm = document_pages(
    view='procurement.quotation.view', manage='procurement.quotation.manage', title='Vendor quotations',
    subtitle='Prices offered by vendors, to compare and accept.', table_id='quotations-table',
    script='js/procurement/quotations.js', list_init='QuotationsListInit', detail_init='QuotationDetailInit',
    form_init='QuotationFormInit', back_url='/procurement/quotations/', back_label='Vendor quotations')

ProcOrderPages, ProcOrderForm = document_pages(
    view='procurement.order.view', manage='procurement.order.manage', title='Purchase orders',
    subtitle='Orders placed with vendors and how much has arrived.', table_id='orders-table',
    script='js/procurement/orders.js', list_init='OrdersListInit', detail_init='OrderDetailInit',
    form_init='OrderFormInit', back_url='/procurement/orders/', back_label='Purchase orders')

ProcReceiptPages, ProcReceiptForm = document_pages(
    view='procurement.receipt.view', manage='procurement.receipt.manage', title='Goods receipts',
    subtitle='Material that has arrived against purchase orders.', table_id='receipts-table',
    script='js/procurement/receipts.js', list_init='ReceiptsListInit', detail_init='ReceiptDetailInit',
    form_init='ReceiptFormInit', back_url='/procurement/receipts/', back_label='Goods receipts')

ProcReturnPages, ProcReturnForm = document_pages(
    view='procurement.return.view', manage='procurement.return.manage', title='Purchase returns',
    subtitle='Goods sent back to vendors.', table_id='returns-table',
    script='js/procurement/returns.js', list_init='ReturnsListInit', detail_init='ReturnDetailInit',
    form_init='ReturnFormInit', back_url='/procurement/returns/', back_label='Purchase returns')


class ProcVendorPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('procurement.vendor.view')
    def list(self, request):
        return _table_page(request, 'Vendors', 'The companies you buy from.', 'vendors-table',
                           'js/procurement/vendors.js', 'VendorsListInit')

    @handle_exceptions
    @check_page_authentication('procurement.vendor.view')
    def retrieve(self, request, pk):
        if not str(pk).isdigit():
            return HttpResponseNotFound()
        return render(request, 'procurement/vendor_detail.html', {'vendor_id': int(pk)})


class ProcReportByVendorPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('procurement.report.view')
    def list(self, request):
        return _table_page(request, 'Purchases by vendor', 'What has been ordered from each vendor.',
                           'report-table', 'js/procurement/reports.js', 'ByVendorReportInit')


class ProcReportPendingPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('procurement.report.view')
    def list(self, request):
        return _table_page(request, 'Pending deliveries', 'Ordered goods that have not fully arrived.',
                           'report-table', 'js/procurement/reports.js', 'PendingReportInit')


class TaxRatesPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('core.tax.view')
    def list(self, request):
        return _table_page(request, 'Tax rates', 'Named rates that purchase and sales lines can use.',
                           'tax-table', 'js/org/tax_rates.js', 'TaxRatesInit')


# ---------------------------------------------------------------------------
# Roles
# ---------------------------------------------------------------------------
class RolesPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('core.role.view')
    def list(self, request):
        return _table_page(request, 'Roles', 'What each group of people is allowed to do.', 'roles-table',
                           'js/administration/roles.js', 'RolesListInit')


class RoleFormPageViewSet(viewsets.ViewSet):
    """Create a role, or open one (?id=). ?copy=<id> starts a new role from an existing one."""

    @handle_exceptions
    @check_page_authentication('core.role.view')
    def list(self, request):
        role_id, copy_id = request.GET.get('id', ''), request.GET.get('copy', '')
        if (role_id and not role_id.isdigit()) or (copy_id and not copy_id.isdigit()):
            return HttpResponseNotFound()
        return render(request, 'administration/role_form.html', {
            'role_id': int(role_id) if role_id else 0, 'copy_id': int(copy_id) if copy_id else 0})


# ---------------------------------------------------------------------------
# Platform console (DRP platform administrators only)
# ---------------------------------------------------------------------------
class PlatformOrganizationsPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_platform_page
    def list(self, request):
        return _table_page(request, 'Organizations', 'The customers on this platform.', 'orgs-table',
                           'js/platform/organizations.js', 'OrganizationsListInit')

    @handle_exceptions
    @check_platform_page
    def retrieve(self, request, pk):
        if not str(pk).isdigit():
            return HttpResponseNotFound()
        return render(request, 'platform/organization_detail.html', {'organization_id': int(pk)})


class PlatformOrganizationFormPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_platform_page
    def list(self, request):
        return render(request, 'platform/organization_form.html')


# ---------------------------------------------------------------------------
# Sales
# ---------------------------------------------------------------------------
class SalesCustomerPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('sales.customer.view')
    def list(self, request):
        return _table_page(request, 'Customers', 'The people and companies you sell to.', 'customers-table',
                           'js/sales/customers.js', 'CustomersListInit')

    @handle_exceptions
    @check_page_authentication('sales.customer.view')
    def retrieve(self, request, pk):
        if not str(pk).isdigit():
            return HttpResponseNotFound()
        return render(request, 'sales/customer_detail.html', {'customer_id': int(pk)})


SalesQuotationPages, SalesQuotationForm = document_pages(
    view='sales.quotation.view', manage='sales.quotation.manage', title='Sales quotations',
    subtitle='Offers made to customers, from draft to accepted.', table_id='quotations-table',
    script='js/sales/quotations.js', list_init='QuotationsListInit', detail_init='QuotationDetailInit',
    form_init='QuotationFormInit', back_url='/sales/quotations/', back_label='Sales quotations')

SalesOrderPages, SalesOrderForm = document_pages(
    view='sales.order.view', manage='sales.order.manage', title='Sales orders',
    subtitle='What customers have ordered and how much has gone out.', table_id='orders-table',
    script='js/sales/orders.js', list_init='OrdersListInit', detail_init='OrderDetailInit',
    form_init='OrderFormInit', back_url='/sales/orders/', back_label='Sales orders')

SalesDeliveryPages, SalesDeliveryForm = document_pages(
    view='sales.delivery.view', manage='sales.delivery.manage', title='Deliveries',
    subtitle='Goods sent to customers against their orders.', table_id='deliveries-table',
    script='js/sales/deliveries.js', list_init='DeliveriesListInit', detail_init='DeliveryDetailInit',
    form_init='DeliveryFormInit', back_url='/sales/deliveries/', back_label='Deliveries')

SalesInvoicePages, SalesInvoiceForm = document_pages(
    view='sales.invoice.view', manage='sales.invoice.manage', title='Invoices',
    subtitle='What customers have been billed and what they have paid.', table_id='invoices-table',
    script='js/sales/invoices.js', list_init='InvoicesListInit', detail_init='InvoiceDetailInit',
    form_init='InvoiceFormInit', back_url='/sales/invoices/', back_label='Invoices')


SalesReturnPages, SalesReturnForm = document_pages(
    view='sales.return.view', manage='sales.return.manage', title='Sales returns',
    subtitle='Goods customers have sent back.', table_id='returns-table',
    script='js/sales/returns.js', list_init='ReturnsListInit', detail_init='ReturnDetailInit',
    form_init='ReturnFormInit', back_url='/sales/returns/', back_label='Sales returns')

SalesCreditNotePages, SalesCreditNoteForm = document_pages(
    view='sales.creditnote.view', manage='sales.creditnote.manage', title='Credit notes',
    subtitle='Reductions to what customers owe on their invoices.', table_id='credit-notes-table',
    script='js/sales/credit_notes.js', list_init='CreditNotesListInit', detail_init='CreditNoteDetailInit',
    form_init='CreditNoteFormInit', back_url='/sales/credit-notes/', back_label='Credit notes')


class SalesReportByCustomerPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('sales.report.view')
    def list(self, request):
        return _table_page(request, 'Sales by customer', 'What has been invoiced to each customer.',
                           'report-table', 'js/sales/reports.js', 'ByCustomerReportInit')


class SalesReportReceivablesPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('sales.report.view')
    def list(self, request):
        return _table_page(request, 'Receivables', 'Invoices customers still owe money on.',
                           'report-table', 'js/sales/reports.js', 'ReceivablesReportInit')


class SalesReportPendingPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('sales.report.view')
    def list(self, request):
        return _table_page(request, 'Pending deliveries', 'Ordered goods that have not gone out yet.',
                           'report-table', 'js/sales/reports.js', 'PendingDeliveriesReportInit')


class DashboardDataViewSet(viewsets.ViewSet):
    """The figures the dashboard shows, limited to what the signed-in user may see."""

    @handle_exceptions
    @check_authentication()
    def list(self, request):
        from AccessControl.services import require_organization
        from utils.responses import api_response
        from .dashboard import build_dashboard
        return api_response(data=build_dashboard(request.user, require_organization(request.user)))


# ---------------------------------------------------------------------------
# Finance
# ---------------------------------------------------------------------------
class FinAccountsPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('finance.account.view')
    def list(self, request):
        return _table_page(request, 'Chart of accounts', 'Every account the books use, with its balance.',
                           'accounts-table', 'js/finance/accounts.js', 'AccountsListInit')


FinJournalPages, FinJournalForm = document_pages(
    view='finance.journal.view', manage='finance.journal.manage', title='Journal entries',
    subtitle='Every posting to the books, made by hand or by the other modules.', table_id='journals-table',
    script='js/finance/journals.js', list_init='JournalsListInit', detail_init='JournalDetailInit',
    form_init='JournalFormInit', back_url='/finance/journals/', back_label='Journal entries')

FinBillPages, FinBillForm = document_pages(
    view='finance.bill.view', manage='finance.bill.manage', title='Bills and expenses',
    subtitle='What the business owes suppliers, and what it has paid.', table_id='bills-table',
    script='js/finance/bills.js', list_init='BillsListInit', detail_init='BillDetailInit',
    form_init='BillFormInit', back_url='/finance/bills/', back_label='Bills and expenses')


def _finance_report(title, subtitle, init):
    class Page(viewsets.ViewSet):
        @handle_exceptions
        @check_page_authentication('finance.report.view')
        def list(self, request):
            return render(request, 'finance/report.html', {'page': {'title': title, 'subtitle': subtitle, 'init': init}})
    return Page


FinTrialBalancePage = _finance_report('Trial balance', 'Every account with a balance on a date. Debits equal credits.', 'TrialBalanceInit')
FinIncomePage = _finance_report('Profit and loss', 'Income and expenses over a period.', 'IncomeStatementInit')
FinBalanceSheetPage = _finance_report('Balance sheet', 'What the business owns and owes on a date.', 'BalanceSheetInit')
FinLedgerPage = _finance_report('General ledger', 'Every line posted to one account, with a running balance.', 'LedgerInit')


# ---------------------------------------------------------------------------
# HR
# ---------------------------------------------------------------------------
class HrEmployeesPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('hr.employee.view')
    def list(self, request):
        return _table_page(request, 'Employees', 'Everyone who works for the organization.', 'employees-table',
                           'js/hr/employees.js', 'EmployeesListInit')

    @handle_exceptions
    @check_page_authentication('hr.employee.view')
    def retrieve(self, request, pk):
        if not str(pk).isdigit():
            return HttpResponseNotFound()
        return render(request, 'hr/employee_detail.html', {'employee_id': int(pk)})


class HrAttendancePageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('hr.attendance.view')
    def list(self, request):
        return render(request, 'hr/attendance.html')


class HrAttendanceSummaryPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('hr.attendance.view')
    def list(self, request):
        return render(request, 'report_page.html', {'page': {
            'title': 'Attendance summary', 'subtitle': 'Days present, absent and on leave for each person in a month.',
            'script': 'js/hr/attendance.js', 'init': 'AttendanceSummaryInit'}})


class HrLeavePageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('hr.leave.view')
    def list(self, request):
        return _table_page(request, 'Leave requests', 'Time off that has been asked for, approved or turned down.',
                           'leave-table', 'js/hr/leave.js', 'LeaveListInit')


class HrLeaveTypesPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('hr.setup.view')
    def list(self, request):
        return _table_page(request, 'Leave types', 'The kinds of leave people can take and how many days a year.',
                           'leave-types-table', 'js/hr/setup.js', 'LeaveTypesInit')


class HrHolidaysPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('hr.setup.view')
    def list(self, request):
        return _table_page(request, 'Holidays', 'Days nobody is expected to work. They are left out of leave and payroll.',
                           'holidays-table', 'js/hr/setup.js', 'HolidaysInit')


HrPayrollPages, _HrPayrollForm = document_pages(
    view='hr.payroll.view', manage='hr.payroll.manage', title='Payroll',
    subtitle='Monthly pay for everyone, from salary and attendance.', table_id='payroll-table',
    script='js/hr/payroll.js', list_init='PayrollListInit', detail_init='PayrollDetailInit',
    form_init='PayrollListInit', back_url='/hr/payroll/', back_label='Payroll')


# ---------------------------------------------------------------------------
# Production
# ---------------------------------------------------------------------------
ProdBomPages, ProdBomForm = document_pages(
    view='production.bom.view', manage='production.bom.manage', title='Bills of materials',
    subtitle='What goes into each finished item.', table_id='boms-table',
    script='js/production/boms.js', list_init='BomsListInit', detail_init='BomDetailInit',
    form_init='BomFormInit', back_url='/production/boms/', back_label='Bills of materials')

ProdWorkOrderPages, _ProdWorkOrderForm = document_pages(
    view='production.workorder.view', manage='production.workorder.manage', title='Work orders',
    subtitle='What is being made, with its materials and output.', table_id='work-orders-table',
    script='js/production/work_orders.js', list_init='WorkOrdersListInit', detail_init='WorkOrderDetailInit',
    form_init='WorkOrdersListInit', back_url='/production/work-orders/', back_label='Work orders')


class ProdMaterialsReportPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('production.report.view')
    def list(self, request):
        return render(request, 'report_page.html', {'page': {
            'title': 'Material requirements', 'subtitle': 'What open work orders still need against what is on hand.',
            'script': 'js/production/reports.js', 'init': 'MaterialRequirementsInit'}})


# ---------------------------------------------------------------------------
# Company settings and the rest of HR
# ---------------------------------------------------------------------------
class SettingsPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('core.settings.view')
    def list(self, request):
        return render(request, 'settings.html')


HrAssetPages, _HrAssetForm = document_pages(
    view='hr.asset.view', manage='hr.asset.manage', title='Assets',
    subtitle='Laptops, phones and everything else you lend out, and who has them.', table_id='assets-table',
    script='js/hr/assets.js', list_init='AssetsListInit', detail_init='AssetDetailInit',
    form_init='AssetsListInit', back_url='/hr/assets/', back_label='Assets')


class HrAssetLogPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('hr.asset.view')
    def list(self, request):
        return _table_page(request, 'Asset log', 'Every time an asset was added, assigned, returned, repaired or lost.',
                           'asset-log-table', 'js/hr/assets.js', 'AssetLogInit')


class HrPayComponentsPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('hr.setup.view')
    def list(self, request):
        return _table_page(request, 'Pay components', 'Allowances, taxes and other deductions, each as a fixed amount or a percentage.',
                           'components-table', 'js/hr/setup.js', 'PayComponentsInit')


class HrIdentityTypesPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('hr.setup.view')
    def list(self, request):
        return _table_page(request, 'Identity document types', 'The kinds of identity documents your company records. All are optional.',
                           'identity-types-table', 'js/hr/setup.js', 'IdentityTypesInit')


class HrAssetCategoriesPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('hr.setup.view')
    def list(self, request):
        return _table_page(request, 'Asset categories', 'Groups for assets, such as laptops, phones and vehicles.',
                           'asset-categories-table', 'js/hr/setup.js', 'AssetCategoriesInit')


# ---------------------------------------------------------------------------
# Platform-wide features: notifications, approvals, audit log, documents and reports
# ---------------------------------------------------------------------------
def _simple_page(permission, title, subtitle, table_id, script, init):
    class Page(viewsets.ViewSet):
        @handle_exceptions
        @check_page_authentication(permission)
        def list(self, request):
            return _table_page(request, title, subtitle, table_id, script, init)
    return Page


NotificationsPageViewSet = _simple_page(None, 'Notifications', 'Everything that needed your attention.', 'notifications-table',
                                        'js/platform/notifications.js', 'NotificationsInit')
ApprovalsPageViewSet = _simple_page(None, 'Approvals', 'Documents waiting for your sign-off, and the ones you sent.', 'approvals-table',
                                    'js/platform/approvals.js', 'ApprovalsInit')
WorkflowsPageViewSet = _simple_page('core.workflow.view', 'Approval workflows', 'Which documents need sign-off, and who gives it.', 'workflows-table',
                                    'js/platform/workflows.js', 'WorkflowsInit')
NumberingPageViewSet = _simple_page('core.settings.view', 'Document numbering', 'How the numbers of orders, invoices and other documents look. Each branch can have its own.', 'numbering-table',
                                    'js/org/numbering.js', 'NumberingInit')
AuditPageViewSet = _simple_page('core.audit.view', 'Audit log', 'Who changed what, and when. Entries cannot be edited or removed.', 'audit-table',
                                'js/platform/audit.js', 'AuditInit')
DocumentsPageViewSet = _simple_page('core.document.view', 'Documents', 'Your company library, and every file attached to a record.', 'documents-table',
                                    'js/platform/documents.js', 'DocumentsInit')


class PrintPageViewSet(viewsets.ViewSet):
    """The print view of a document: the chosen layout on screen, with Print and Download PDF."""

    @handle_exceptions
    @check_page_authentication()
    def retrieve(self, request, doc_type, pk):
        from Core import printing
        from utils.exceptions import ServiceError
        logo = request.GET.get('logo')
        try:
            html, _ = printing.render_document(request.user, require_organization(request.user), doc_type, pk,
                                               layout=request.GET.get('layout'), show_logo=None if logo is None else logo == '1')
        except ServiceError as error:
            return HttpResponse(f'<p style="font:16px system-ui;padding:2rem">{escape(str(error))}</p>', status=error.status_code)
        response = HttpResponse(html)
        response['Cache-Control'] = 'private, no-store'
        return response


class TasksPageViewSet(viewsets.ViewSet):
    """The task list, and one task."""

    @handle_exceptions
    @check_page_authentication('core.task.view')
    def list(self, request):
        return _table_page(request, 'Tasks', 'What you have been asked to do, and what you have asked others to do.', 'tasks-table',
                           'js/platform/tasks.js', 'TasksInit')

    @handle_exceptions
    @check_page_authentication('core.task.view')
    def retrieve(self, request, pk):
        return render(request, 'platform_features/task_detail.html', {'task_id': int(pk)})


class ImportPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('core.import.use')
    def list(self, request):
        return render(request, 'platform_features/import.html')


class ReportsHubPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication()
    def list(self, request):
        return render(request, 'platform_features/report_hub.html')


class ReportSummaryPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_page_authentication('core.report.view')
    def list(self, request):
        return render(request, 'platform_features/summary.html')


# ---------------------------------------------------------------------------
# Product guide and the price list (platform console)
# ---------------------------------------------------------------------------
class GuidePageViewSet(viewsets.ViewSet):
    """The interactive product guide: step by step flows for every module the organization has."""

    @handle_exceptions
    @check_page_authentication()
    def list(self, request):
        return render(request, 'guide.html')


class PlatformPricingCalculatorPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_platform_page
    def list(self, request):
        return render(request, 'platform/pricing_calculator.html')


class PlatformPricingEditorPageViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_platform_page
    def list(self, request):
        return render(request, 'platform/pricing_editor.html')
