"""The kinds of document an approval workflow can protect, and how to carry out the action once approved.

Each target names the document model, the statuses it can be sent from, and the module function that
performs the action (approve the order, post the bill...). To protect another kind of document, add a
Target here and call utils.approvals.gate() at the top of the action.
"""
from dataclasses import dataclass
from typing import Callable, Optional

from django.apps import apps


@dataclass(frozen=True)
class Target:
    key: str
    label: str
    module: str
    model: str                      # 'App.Model'
    action: str                     # what approval allows: 'approve', 'confirm', 'post'...
    statuses: tuple                 # statuses a document can be sent for approval from
    view_permission: str
    manage_permission: str
    url: str                        # {id} is replaced
    execute: Callable               # (document, user, note) -> document
    reject: Optional[Callable] = None
    amount_attr: Optional[str] = None
    auto_submit: bool = False       # send it for approval as soon as it exists (leave requests)

    def model_class(self):
        return apps.get_model(self.model)

    def amount_of(self, document):
        return getattr(document, self.amount_attr) if self.amount_attr else None

    def url_of(self, document):
        return self.url.format(id=document.pk)


def _procurement():
    from Procurement import services
    return services


def _sales():
    from Sales import services
    return services


def _finance():
    from Finance import services
    return services


def _hr():
    from HR import services
    return services


TARGETS = {t.key: t for t in [
    Target('procurement.request', 'Purchase request', 'procurement', 'Procurement.PurchaseRequest', 'approve', ('submitted',),
           'procurement.request.view', 'procurement.request.manage', '/procurement/requests/{id}/',
           execute=lambda d, u, note: _procurement().decide_request(d, u, True, note),
           reject=lambda d, u, note: _procurement().decide_request(d, u, False, note)),
    Target('procurement.order', 'Purchase order', 'procurement', 'Procurement.PurchaseOrder', 'approve', ('draft',),
           'procurement.order.view', 'procurement.order.manage', '/procurement/orders/{id}/',
           execute=lambda d, u, note: _procurement().approve_order(d, u), amount_attr='total'),
    Target('sales.order', 'Sales order', 'sales', 'Sales.SalesOrder', 'confirm', ('draft',),
           'sales.order.view', 'sales.order.manage', '/sales/orders/{id}/',
           execute=lambda d, u, note: _sales().confirm_order(d, u), amount_attr='total'),
    Target('finance.bill', 'Bill', 'finance', 'Finance.Bill', 'post', ('draft',),
           'finance.bill.view', 'finance.bill.manage', '/finance/bills/{id}/',
           execute=lambda d, u, note: _finance().post_bill(d, u), amount_attr='total'),
    Target('hr.leave', 'Leave request', 'hr', 'HR.LeaveRequest', 'approve', ('pending',),
           'hr.leave.view', 'hr.leave.manage', '/hr/leave/',
           execute=lambda d, u, note: _hr().approve_leave(d, u, note),
           reject=lambda d, u, note: _hr().reject_leave(d, u, note), auto_submit=True),
    Target('hr.payroll', 'Payroll run', 'hr', 'HR.PayrollRun', 'approve', ('draft',),
           'hr.payroll.view', 'hr.payroll.manage', '/hr/payroll/{id}/',
           execute=lambda d, u, note: _hr().approve_payroll(d, u), amount_attr='total_net'),
]}


def get_target(key):
    return TARGETS.get(key)
