from datetime import date, timedelta
from decimal import Decimal

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from AccessControl.models import Role
from AccessControl.services import save_role
from Core import approvals, notifications
from Core.models import ApprovalFlow, AuditEntry, Notification, StoredFile
from HR import services as hr
from HR.models import Employee, LeaveType
from Organization.services import create_organization
from Procurement import services as procurement
from Procurement.models import PurchaseOrder, Vendor
from Sales import services as sales
from Sales.models import Customer
from UserDetail.services import create_member
from utils.exceptions import ServiceError

PASSWORD = 'Str0ng-Pass-123!'
D = Decimal
MODULES = ('sales', 'procurement', 'inventory', 'hr', 'finance')


def make_org(slug, modules=MODULES):
    return create_organization(name=slug.title(), slug=slug, admin_email=f'admin@{slug}.test', admin_password=PASSWORD, module_keys=modules)


class PlatformCase(TestCase):
    def setUp(self):
        cache.clear()
        self.org, self.admin = make_org('acme')
        self.client = APIClient()

    def role(self, name, codes):
        # A new company already has the standard roles, so a test that wants its own "Buyer" replaces the standard one.
        from AccessControl.models import Role
        Role.objects.filter(organization=self.org, name__iexact=name).delete()
        return save_role(self.org, self.admin, {'name': name, 'permissions': [{'code': c} for c in codes]})

    def member(self, email, roles):
        return create_member(self.org, self.admin, {'email': email, 'password': PASSWORD, 'all_branches': True, 'role_ids': [r.pk for r in roles]}).user

    def login(self, email, host='acme.localhost'):
        cache.clear()
        self.client = APIClient()
        reply = self.client.post('/user-api/auth/', {'email': email, 'password': PASSWORD}, format='json', HTTP_HOST=host)
        self.assertEqual(reply.status_code, 200, reply.content)


# ---------------------------------------------------------------------------
class AuditTests(PlatformCase):
    def test_changes_are_recorded_with_old_and_new_values(self):
        customer = Customer.objects.create(organization=self.org, code='C-1', name='Blue Corp', payment_terms_days=30)
        self.assertTrue(AuditEntry.objects.filter(organization=self.org, model_label='Sales.Customer', action='created').exists())
        customer.payment_terms_days = 45
        customer.save()
        entry = AuditEntry.objects.filter(model_label='Sales.Customer', action='updated').first()
        self.assertEqual(entry.changes, {'payment_terms_days': [30, 45]})
        self.assertIn('payment terms days', entry.summary)
        customer.save()                                                # nothing changed, nothing logged
        self.assertEqual(AuditEntry.objects.filter(model_label='Sales.Customer', action='updated').count(), 1)

    def test_status_changes_read_naturally_and_the_actor_is_known(self):
        self.login('admin@acme.test')
        vendor = Vendor.objects.create(organization=self.org, code='V-1', name='Steel Co')
        order = procurement.create_order(self.org, self.admin, {'vendor_id': vendor.pk, 'lines': [{'description': 'Bar', 'quantity': D('1'), 'unit_price': D('5')}]})
        procurement.approve_order(order, self.admin)
        entry = AuditEntry.objects.filter(model_label='Procurement.PurchaseOrder', action='updated').first()
        self.assertEqual(entry.changes['status'], ['draft', 'approved'])
        self.assertIn('status draft to approved', entry.summary)

    def test_actions_through_the_api_name_the_user_and_address(self):
        self.login('admin@acme.test')
        reply = self.client.post('/sales-api/customers/', {'name': 'Via API'}, format='json', REMOTE_ADDR='203.0.113.9')
        self.assertEqual(reply.status_code, 201, reply.content)
        entry = AuditEntry.objects.filter(model_label='Sales.Customer', action='created').first()
        self.assertEqual((entry.user_label, entry.ip_address), ('admin@acme.test', '203.0.113.9'))

    def test_signing_in_and_failed_attempts_are_logged(self):
        self.login('admin@acme.test')
        self.assertTrue(AuditEntry.objects.filter(action='signed_in', user_label='admin@acme.test').exists())
        cache.clear()
        APIClient().post('/user-api/auth/', {'email': 'admin@acme.test', 'password': 'wrong-password'}, format='json', HTTP_HOST='acme.localhost')
        self.assertTrue(AuditEntry.objects.filter(action='sign_in_failed').exists())

    def test_passwords_never_reach_the_log(self):
        self.member('new@acme.test', [])
        for entry in AuditEntry.objects.all():
            self.assertNotIn('password', str(entry.changes).lower())

    def test_only_people_with_permission_see_their_own_organizations_log(self):
        other, other_admin = make_org('globex')
        Customer.objects.create(organization=other, code='C-9', name='Secret customer')
        self.login('admin@acme.test')
        rows = self.client.get('/core-api/audit/').json()['data']['results']
        self.assertTrue(rows)
        self.assertNotIn('Secret customer', str(rows))
        self.member('clerk@acme.test', [self.role('Clerk', ['sales.customer.view'])])
        self.login('clerk@acme.test')
        self.assertEqual(self.client.get('/core-api/audit/').status_code, 403)

    def test_filters_and_facets(self):
        Customer.objects.create(organization=self.org, code='C-1', name='Blue Corp')
        self.login('admin@acme.test')
        data = self.client.get('/core-api/audit/?model=Sales.Customer&action=created').json()['data']
        self.assertEqual(data['count'], 1)
        facets = self.client.get('/core-api/audit/facets/').json()['data']
        self.assertIn('Sales.Customer', [m['value'] for m in facets['models']])


# ---------------------------------------------------------------------------
class NotificationTests(PlatformCase):
    def setUp(self):
        super().setUp()
        self.approver_role = self.role('HR approver', ['hr.leave.view', 'hr.leave.approve'])
        self.approver = self.member('boss@acme.test', [self.approver_role])
        self.staff_user = self.member('staff@acme.test', [self.role('Staff', ['hr.leave.view', 'hr.leave.manage'])])
        self.employee = Employee.objects.create(organization=self.org, code='E-1', first_name='Sam', hire_date=date(2024, 1, 1), user=self.staff_user)
        self.leave_type = LeaveType.objects.create(organization=self.org, name='Annual', annual_days=D('20'))

    def request_leave(self):
        monday = date.today() + timedelta(days=(7 - date.today().weekday()) % 7 or 7)
        return hr.create_leave(self.org, self.staff_user, {'employee_id': self.employee.pk, 'leave_type_id': self.leave_type.pk, 'start_date': monday, 'end_date': monday})

    def test_leave_requests_notify_approvers_and_decisions_notify_the_employee(self):
        leave = self.request_leave()
        self.assertTrue(Notification.objects.filter(user=self.approver, title__contains='Sam asked for leave').exists())
        hr.approve_leave(leave, self.approver, 'Enjoy')
        mine = Notification.objects.filter(user=self.staff_user, title='Your leave was approved')
        self.assertEqual(mine.count(), 1)

    def test_notifications_api_summary_read_and_isolation(self):
        self.request_leave()
        self.login('boss@acme.test')
        summary = self.client.get('/core-api/notifications/summary/').json()['data']
        self.assertEqual(summary['unread'], 1)
        note_id = summary['latest'][0]['id']
        self.assertEqual(self.client.post(f'/core-api/notifications/{note_id}/read/').json()['data']['unread'], 0)
        self.login('staff@acme.test')
        self.assertEqual(self.client.get('/core-api/notifications/summary/').json()['data']['unread'], 0)

    def test_the_same_reminder_is_not_sent_twice(self):
        first = notifications.notify(self.org, [self.approver], 'Hello', dedupe_key='x-1')
        second = notifications.notify(self.org, [self.approver], 'Hello', dedupe_key='x-1')
        self.assertEqual((first, second), (1, 0))

    def test_daily_reminders_find_overdue_invoices(self):
        customer = Customer.objects.create(organization=self.org, code='C-1', name='Late Co', payment_terms_days=0)
        order = sales.confirm_order(sales.create_order(self.org, self.admin, {'customer_id': customer.pk, 'lines': [{'description': 'x', 'quantity': D('1'), 'unit_price': D('10')}]}), self.admin)
        invoice = sales.create_invoice(self.org, self.admin, {'sales_order_id': order.pk, 'invoice_date': date.today() - timedelta(days=10),
                                                              'lines': [{'order_line_id': order.lines.get().pk, 'quantity': D('1')}]})
        sales.issue_invoice(invoice, self.admin)
        self.assertGreaterEqual(notifications.send_reminders(self.org), 1)
        self.assertEqual(notifications.send_reminders(self.org), 0)


# ---------------------------------------------------------------------------
class ApprovalTests(PlatformCase):
    def setUp(self):
        super().setUp()
        self.buyer = self.member('buyer@acme.test', [self.role('Buyer', ['procurement.order.view', 'procurement.order.manage', 'core.workflow.view'])])
        self.finance_role = self.role('Finance manager', ['procurement.order.view', 'procurement.order.approve'])
        self.director_role = self.role('Director', ['procurement.order.view', 'procurement.order.approve'])
        self.finance = self.member('fin@acme.test', [self.finance_role])
        self.director = self.member('dir@acme.test', [self.director_role])
        self.vendor = Vendor.objects.create(organization=self.org, code='V-1', name='Steel Co')
        self.flow = approvals.save_flow(self.org, {'name': 'Big orders', 'doc_type': 'procurement.order', 'min_amount': D('1000'),
                                                   'steps': [{'role_id': self.finance_role.pk}, {'role_id': self.director_role.pk}]})

    def order(self, price='2000'):
        return procurement.create_order(self.org, self.buyer, {'vendor_id': self.vendor.pk, 'lines': [{'description': 'Steel', 'quantity': D('1'), 'unit_price': D(price)}]})

    def test_a_covered_order_cannot_be_approved_directly(self):
        order = self.order()
        with self.assertRaises(ServiceError) as caught:
            procurement.approve_order(order, self.director)
        self.assertIn('Big orders', str(caught.exception))
        small = self.order('500')
        procurement.approve_order(small, self.director)                       # below the threshold: the normal route
        small.refresh_from_db()
        self.assertEqual(small.status, PurchaseOrder.APPROVED)

    def test_two_steps_then_the_order_is_approved_automatically(self):
        order = self.order()
        request = approvals.submit(self.org, self.buyer, 'procurement.order', order.pk)
        self.assertTrue(Notification.objects.filter(user=self.finance, title__contains=order.number).exists())
        self.assertFalse(Notification.objects.filter(user=self.director, title__contains=order.number).exists())
        with self.assertRaises(ServiceError):
            approvals.decide(request, self.director, True)                    # not the director's turn yet
        approvals.decide(request, self.finance, True, 'Looks right')
        self.assertTrue(Notification.objects.filter(user=self.director, title__contains=order.number).exists())
        order.refresh_from_db()
        self.assertEqual(order.status, PurchaseOrder.DRAFT)
        request = approvals.decide(request, self.director, True)
        order.refresh_from_db()
        self.assertEqual((request.status, order.status, order.approved_by_id), ('approved', PurchaseOrder.APPROVED, self.director.pk))
        self.assertTrue(Notification.objects.filter(user=self.buyer, title__contains='was approved').exists())

    def test_rejecting_needs_a_reason_and_leaves_the_order_alone(self):
        order = self.order()
        request = approvals.submit(self.org, self.buyer, 'procurement.order', order.pk)
        with self.assertRaises(ServiceError):
            approvals.decide(request, self.finance, False, '')
        approvals.decide(request, self.finance, False, 'Too expensive')
        request.refresh_from_db()
        order.refresh_from_db()
        self.assertEqual((request.status, order.status), ('rejected', PurchaseOrder.DRAFT))
        with self.assertRaises(ServiceError):
            procurement.approve_order(order, self.director)                   # still needs the workflow
        again = approvals.submit(self.org, self.buyer, 'procurement.order', order.pk)
        self.assertEqual(again.status, 'pending')

    def test_the_requester_cannot_approve_their_own_request(self):
        self.member('both@acme.test', [self.finance_role, self.role('Buyer2', ['procurement.order.manage'])])
        from django.contrib.auth import get_user_model
        both = get_user_model().objects.get(email='both@acme.test')
        order = self.order()
        request = approvals.submit(self.org, both, 'procurement.order', order.pk)
        with self.assertRaises(ServiceError):
            approvals.decide(request, both, True)

    def test_nobody_outside_the_step_can_decide_and_duplicates_are_refused(self):
        order = self.order()
        request = approvals.submit(self.org, self.buyer, 'procurement.order', order.pk)
        with self.assertRaises(ServiceError):
            approvals.decide(request, self.buyer, True)
        with self.assertRaises(ServiceError):
            approvals.submit(self.org, self.buyer, 'procurement.order', order.pk)

    def test_cancelling_a_request(self):
        request = approvals.submit(self.org, self.buyer, 'procurement.order', self.order().pk)
        approvals.cancel(request, self.buyer)
        request.refresh_from_db()
        self.assertEqual(request.status, 'cancelled')
        with self.assertRaises(ServiceError):
            approvals.decide(request, self.finance, True)

    def test_flows_validate_their_steps_and_amounts(self):
        with self.assertRaises(ServiceError):
            approvals.save_flow(self.org, {'name': 'Empty', 'doc_type': 'procurement.order', 'steps': []})
        with self.assertRaises(ServiceError):
            approvals.save_flow(self.org, {'name': 'Both', 'doc_type': 'procurement.order', 'steps': [{'role_id': self.finance_role.pk, 'user_id': self.finance.pk}]})
        with self.assertRaises(ServiceError):
            approvals.save_flow(self.org, {'name': 'Leave amount', 'doc_type': 'hr.leave', 'min_amount': D('5'), 'steps': [{'role_id': self.finance_role.pk}]})
        other, _ = make_org('globex')
        foreign_role = Role.objects.filter(organization=other).first()
        with self.assertRaises(ServiceError):
            approvals.save_flow(self.org, {'name': 'Foreign', 'doc_type': 'procurement.order', 'steps': [{'role_id': foreign_role.pk}]})

    def test_api_flow_inbox_and_document_panel(self):
        self.login('admin@acme.test')
        options = self.client.get('/core-api/workflows/options/').json()['data']
        self.assertIn('procurement.order', [t['key'] for t in options['types']])
        created = self.client.post('/core-api/workflows/', {'name': 'Api flow', 'doc_type': 'sales.order', 'steps': [{'user_id': self.director.pk}]}, format='json')
        self.assertEqual(created.status_code, 201, created.content)
        order = self.order()
        self.login('buyer@acme.test')
        panel = self.client.get(f'/core-api/approvals/for-document/?type=procurement.order&id={order.pk}').json()['data']
        self.assertEqual((panel['applies'], panel['can_submit']), (True, True))
        sent = self.client.post('/core-api/approvals/submit/', {'doc_type': 'procurement.order', 'object_id': order.pk}, format='json')
        self.assertEqual(sent.status_code, 201, sent.content)
        self.assertEqual(self.client.post('/core-api/workflows/', {'name': 'x', 'doc_type': 'sales.order', 'steps': []}, format='json').status_code, 403)
        self.login('fin@acme.test')
        inbox = self.client.get('/core-api/approvals/?scope=mine').json()['data']
        self.assertEqual(inbox['count'], 1)
        self.assertTrue(inbox['results'][0]['can_decide'])
        request_id = inbox['results'][0]['id']
        self.assertEqual(self.client.post(f'/core-api/approvals/{request_id}/decide/', {'approve': True}, format='json').status_code, 200)
        self.login('dir@acme.test')
        self.assertEqual(self.client.post(f'/core-api/approvals/{request_id}/decide/', {'approve': True, 'comment': 'ok'}, format='json').status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, PurchaseOrder.APPROVED)

    def test_other_organizations_cannot_see_requests(self):
        request = approvals.submit(self.org, self.buyer, 'procurement.order', self.order().pk)
        other, other_admin = make_org('globex')
        self.login('admin@globex.test', host='globex.localhost')
        self.assertEqual(self.client.get(f'/core-api/approvals/{request.pk}/').status_code, 404)
        self.assertEqual(self.client.post(f'/core-api/approvals/{request.pk}/decide/', {'approve': True}, format='json').status_code, 404)

    def test_leave_goes_into_a_covering_workflow_by_itself(self):
        hr_role = self.role('Leave approver', ['hr.leave.view', 'hr.leave.approve'])
        approver = self.member('lv@acme.test', [hr_role])
        staff = self.member('emp@acme.test', [self.role('Employee', ['hr.leave.view', 'hr.leave.manage'])])
        employee = Employee.objects.create(organization=self.org, code='E-7', first_name='Eve', hire_date=date(2024, 1, 1), user=staff)
        leave_type = LeaveType.objects.create(organization=self.org, name='Annual', annual_days=D('20'))
        approvals.save_flow(self.org, {'name': 'Leave sign-off', 'doc_type': 'hr.leave', 'steps': [{'role_id': hr_role.pk}]})
        monday = date.today() + timedelta(days=(7 - date.today().weekday()) % 7 or 7)
        leave = hr.create_leave(self.org, staff, {'employee_id': employee.pk, 'leave_type_id': leave_type.pk, 'start_date': monday, 'end_date': monday})
        request = approvals.waiting_for(approver).get()
        with self.assertRaises(ServiceError):
            hr.approve_leave(leave, approver)                                  # the plain route is closed
        approvals.decide(request, approver, True)
        leave.refresh_from_db()
        self.assertEqual(leave.status, 'approved')


# ---------------------------------------------------------------------------
class FileTests(PlatformCase):
    def setUp(self):
        super().setUp()
        self.customer = Customer.objects.create(organization=self.org, code='C-1', name='Blue Corp')
        self.login('admin@acme.test')

    def upload(self, name='contract.pdf', content=b'%PDF-1.4 test', **data):
        return self.client.post('/core-api/files/', {'file': SimpleUploadedFile(name, content, content_type='application/pdf'), **data}, format='multipart')

    def test_library_upload_versions_and_download(self):
        made = self.upload(title='Supply contract', category='Contracts')
        self.assertEqual(made.status_code, 201, made.content)
        file_id = made.json()['data']['id']
        version = self.client.post(f'/core-api/files/{file_id}/versions/', {'file': SimpleUploadedFile('contract-v2.pdf', b'second', content_type='application/pdf'), 'note': 'Signed'}, format='multipart')
        self.assertEqual(version.status_code, 201, version.content)
        detail = self.client.get(f'/core-api/files/{file_id}/').json()['data']
        self.assertEqual((detail['version'], len(detail['versions'])), (2, 2))
        latest = self.client.get(f'/core-api/files/{file_id}/download/')
        self.assertEqual(b''.join(latest.streaming_content), b'second')
        self.assertIn('attachment', latest['Content-Disposition'])
        self.assertEqual(latest['X-Content-Type-Options'], 'nosniff')
        first = self.client.get(f'/core-api/files/{file_id}/download/?version=1')
        self.assertEqual(b''.join(first.streaming_content), b'%PDF-1.4 test')
        self.assertEqual(self.client.get('/core-api/files/categories/').json()['data'], ['Contracts'])

    def test_bad_files_are_refused(self):
        self.assertEqual(self.upload('run.exe', b'MZ').status_code, 400)
        self.assertEqual(self.upload('big.pdf', b'x' * (10 * 1024 * 1024 + 1)).status_code, 400)
        self.assertEqual(self.upload('empty.pdf', b'').status_code, 400)
        self.assertEqual(self.client.post('/core-api/files/', {'title': 'No file'}, format='multipart').status_code, 400)

    def test_attaching_to_a_record_checks_the_record(self):
        made = self.upload(link_type='sales-api/customers', link_id=self.customer.pk, link_url='/sales/customers/1/')
        self.assertEqual(made.status_code, 201, made.content)
        self.assertEqual(made.json()['data']['link_label'], 'C-1 · Blue Corp')
        listed = self.client.get(f'/core-api/files/?link_type=sales-api/customers&link_id={self.customer.pk}').json()['data']
        self.assertEqual(listed['count'], 1)
        self.assertEqual(self.upload(link_type='sales-api/customers', link_id=99999).status_code, 404)
        self.assertEqual(self.upload(link_type='sales-api/nothing', link_id=1).status_code, 404)
        self.assertEqual(self.upload(link_type='../etc', link_id=1).status_code, 404)

    def test_other_organizations_and_roles_cannot_reach_files(self):
        file_id = self.upload().json()['data']['id']
        other, _ = make_org('globex')
        self.login('admin@globex.test', host='globex.localhost')
        self.assertEqual(self.client.get(f'/core-api/files/{file_id}/').status_code, 404)
        self.assertEqual(self.client.get(f'/core-api/files/{file_id}/download/').status_code, 404)
        self.assertEqual(self.client.delete(f'/core-api/files/{file_id}/').status_code, 404)
        self.member('viewer@acme.test', [self.role('Viewer', ['core.document.view'])])
        self.login('viewer@acme.test')
        self.assertEqual(self.client.get(f'/core-api/files/{file_id}/').status_code, 200)
        self.assertEqual(self.upload().status_code, 403)
        self.assertEqual(self.client.delete(f'/core-api/files/{file_id}/').status_code, 400 if False else 403)

    def test_only_the_uploader_or_a_manager_deletes(self):
        file_id = self.upload().json()['data']['id']
        self.member('up@acme.test', [self.role('Uploader', ['core.document.view', 'core.document.upload'])])
        self.login('up@acme.test')
        self.assertEqual(self.client.delete(f'/core-api/files/{file_id}/').status_code, 403)
        mine = self.upload().json()['data']['id']
        self.assertEqual(self.client.delete(f'/core-api/files/{mine}/').status_code, 200)
        self.login('admin@acme.test')
        self.assertEqual(self.client.delete(f'/core-api/files/{file_id}/').status_code, 200)
        self.assertFalse(StoredFile.objects.filter(pk=file_id).exists())

    def test_attachments_of_hidden_records_are_hidden(self):
        mine = self.member('seller@acme.test', [self.role('Seller', ['sales.quotation.view', 'sales.quotation.manage', 'core.document.view', 'core.document.upload'])])
        admin_quote = sales.create_quotation(self.org, self.admin, {'customer_id': self.customer.pk, 'lines': [{'description': 'x', 'quantity': D('1')}]})
        made = self.upload(link_type='sales-api/quotations', link_id=admin_quote.pk)
        self.assertEqual(made.status_code, 201, made.content)
        # Scope own: the seller cannot see the admin's quotation, so cannot see or add its attachments.
        role = Role.objects.get(organization=self.org, name='Seller')
        from AccessControl.models import Permission, RolePermission
        RolePermission.objects.filter(role=role, permission__code='sales.quotation.view').update(scope='own')
        self.login('seller@acme.test')
        self.assertEqual(self.client.get(f'/core-api/files/?link_type=sales-api/quotations&link_id={admin_quote.pk}').status_code, 404)
        self.assertEqual(self.upload(link_type='sales-api/quotations', link_id=admin_quote.pk).status_code, 404)
        self.assertEqual(self.client.get('/core-api/files/').json()['data']['count'], 0)


# ---------------------------------------------------------------------------
class ReportTests(PlatformCase):
    def test_management_summary_follows_modules_and_permissions(self):
        customer = Customer.objects.create(organization=self.org, code='C-1', name='Blue Corp')
        order = sales.confirm_order(sales.create_order(self.org, self.admin, {'customer_id': customer.pk, 'lines': [{'description': 'x', 'quantity': D('2'), 'unit_price': D('50')}]}), self.admin)
        invoice = sales.create_invoice(self.org, self.admin, {'sales_order_id': order.pk, 'lines': [{'order_line_id': order.lines.get().pk, 'quantity': D('2')}]})
        sales.issue_invoice(invoice, self.admin)
        self.login('admin@acme.test')
        data = self.client.get('/core-api/reports/summary/').json()['data']
        self.assertEqual(D(str(data['sections']['sales']['invoiced'])), D('100'))
        self.assertEqual(D(str(data['sections']['finance']['income'])), D('100'))
        self.assertIn('hr', data['sections'])
        self.member('limited@acme.test', [self.role('Limited', ['core.report.view', 'sales.invoice.view'])])
        self.login('limited@acme.test')
        sections = self.client.get('/core-api/reports/summary/').json()['data']['sections']
        self.assertEqual(list(sections), ['sales'])
        self.assertEqual(self.client.get('/core-api/reports/summary/?date_from=2026-02-01&date_to=2026-01-01').status_code, 400)
        self.member('nobody@acme.test', [self.role('Nobody', ['sales.invoice.view'])])
        self.login('nobody@acme.test')
        self.assertEqual(self.client.get('/core-api/reports/summary/').status_code, 403)
