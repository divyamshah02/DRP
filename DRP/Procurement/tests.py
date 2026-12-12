from datetime import date, timedelta
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from AccessControl.services import save_role
from Inventory.models import Item, StockBalance, StockEntry, Warehouse
from Organization.models import Branch, TaxRate
from Organization.services import create_organization, set_module_enabled
from Procurement import services
from Procurement.models import GoodsReceipt, PurchaseOrder, PurchaseRequest, Vendor
from UserDetail.services import create_member
from utils.exceptions import ServiceError

PASSWORD = 'Str0ng-Pass-123!'
D = Decimal


def make_org(slug, modules=('procurement', 'inventory')):
    return create_organization(name=slug.title(), slug=slug, admin_email=f'admin@{slug}.test',
                               admin_password=PASSWORD, module_keys=modules)


class ProcurementCase(TestCase):
    def setUp(self):
        cache.clear()
        self.org, self.admin = make_org('acme')
        hq = Branch.objects.get(organization=self.org, code='HO')
        self.main = Warehouse.objects.create(organization=self.org, name='Main', code='MAIN', branch=hq)
        self.bolt = Item.objects.create(organization=self.org, sku='BOLT', name='Bolt', unit='pcs')
        self.resin = Item.objects.create(organization=self.org, sku='RESIN', name='Resin', unit='kg', track_batches=True)
        self.vat = TaxRate.objects.create(organization=self.org, name='VAT 10', rate=D('10'))
        self.vendor = Vendor.objects.create(organization=self.org, code='V-1', name='Steel Co', payment_terms_days=30)

    def order(self, lines=None, **extra):
        lines = lines or [{'item_id': self.bolt.pk, 'quantity': D('100'), 'unit_price': D('2')}]
        return services.create_order(self.org, self.admin, {'vendor_id': self.vendor.pk, 'lines': lines, **extra})

    def approved_order(self, lines=None, **extra):
        return services.approve_order(self.order(lines, **extra), self.admin)

    def receive(self, order, quantities, post=True, **header):
        lines = [{'order_line_id': line.pk, 'quantity': q} for line, q in zip(order.lines.all(), quantities) if q]
        receipt = services.create_receipt(self.org, self.admin, {
            'purchase_order_id': order.pk, 'warehouse_id': self.main.pk, 'lines': lines, **header})
        return services.post_receipt(receipt, self.admin) if post else receipt

    def stock(self, item):
        balance = StockBalance.objects.filter(item=item, warehouse=self.main).first()
        return balance.quantity if balance else D('0')


class OrderTests(ProcurementCase):
    def test_totals_use_discount_and_tax(self):
        order = self.order([{'item_id': self.bolt.pk, 'quantity': D('10'), 'unit_price': D('5'),
                             'discount_percent': D('10'), 'tax_rate_id': self.vat.pk}])
        line = order.lines.get()
        self.assertEqual(line.line_net, D('45.00'))
        self.assertEqual(line.line_tax, D('4.50'))
        self.assertEqual((order.subtotal, order.tax_total, order.total), (D('45.00'), D('4.50'), D('49.50')))
        self.assertEqual(order.payment_terms_days, 30)
        self.assertTrue(order.number.startswith('PO-') and order.number.endswith('-00001'))

    def test_changing_a_tax_rate_later_does_not_change_the_order(self):
        order = self.order([{'item_id': self.bolt.pk, 'quantity': D('1'), 'unit_price': D('100'), 'tax_rate_id': self.vat.pk}])
        self.vat.rate = D('25')
        self.vat.save()
        self.assertEqual(order.lines.get().tax_percent, D('10'))

    def test_only_drafts_can_be_edited_and_approval_is_once(self):
        order = self.order()
        services.update_order(order, self.admin, {'reference': 'Q-77'})
        services.approve_order(order, self.admin)
        with self.assertRaises(ServiceError):
            services.update_order(order, self.admin, {'reference': 'changed'})
        with self.assertRaises(ServiceError):
            services.approve_order(order, self.admin)

    def test_lines_need_a_quantity_and_an_item_or_description(self):
        for bad in ({'quantity': D('0'), 'item_id': self.bolt.pk}, {'quantity': D('1')}):
            with self.assertRaises(ServiceError):
                self.order([bad])

    def test_vendor_and_items_must_belong_to_the_organization(self):
        other, _ = make_org('globex')
        foreign_vendor = Vendor.objects.create(organization=other, code='V-9', name='Other')
        foreign_item = Item.objects.create(organization=other, sku='X', name='X')
        with self.assertRaises(ServiceError):
            services.create_order(self.org, self.admin, {'vendor_id': foreign_vendor.pk, 'lines': [
                {'description': 'x', 'quantity': D('1')}]})
        with self.assertRaises(ServiceError):
            self.order([{'item_id': foreign_item.pk, 'quantity': D('1')}])


class RequestFlowTests(ProcurementCase):
    def test_request_to_order(self):
        request = services.create_request(self.org, self.admin, {
            'lines': [{'item_id': self.bolt.pk, 'quantity': D('20')}], 'required_by': date.today() + timedelta(days=7)})
        self.assertEqual(request.status, PurchaseRequest.DRAFT)
        with self.assertRaises(ServiceError):
            services.order_from_request(request, self.admin, self.vendor.pk)  # not approved yet

        services.submit_request(request, self.admin)
        services.decide_request(request, self.admin, True, 'ok')
        order = services.order_from_request(request, self.admin, self.vendor.pk)
        request.refresh_from_db()
        self.assertEqual(request.status, PurchaseRequest.ORDERED)
        self.assertEqual(order.request_id, request.pk)
        self.assertEqual(order.lines.get().quantity, D('20'))
        self.assertEqual(order.expected_date, request.required_by)

    def test_rejected_request_cannot_be_ordered(self):
        request = services.create_request(self.org, self.admin, {'lines': [{'description': 'Pens', 'quantity': D('5')}]})
        services.submit_request(request, self.admin)
        services.decide_request(request, self.admin, False, 'no budget')
        with self.assertRaises(ServiceError):
            services.order_from_request(request, self.admin, self.vendor.pk)

    def test_quotation_to_order_keeps_prices(self):
        quotation = services.create_quotation(self.org, self.admin, {
            'vendor_id': self.vendor.pk, 'reference': 'SC-9',
            'lines': [{'item_id': self.bolt.pk, 'quantity': D('50'), 'unit_price': D('1.5'), 'tax_rate_id': self.vat.pk}]})
        with self.assertRaises(ServiceError):
            services.order_from_quotation(quotation, self.admin)
        services.decide_quotation(quotation, self.admin, True)
        order = services.order_from_quotation(quotation, self.admin)
        self.assertEqual(order.total, D('82.50'))
        self.assertEqual(order.reference, 'SC-9')


class ReceivingTests(ProcurementCase):
    def test_receipt_adds_stock_at_net_cost_and_updates_the_order(self):
        order = self.approved_order([{'item_id': self.bolt.pk, 'quantity': D('100'), 'unit_price': D('2'), 'discount_percent': D('10')}])
        receipt = self.receive(order, [D('40')])
        self.assertEqual(self.stock(self.bolt), D('40'))
        self.assertEqual(StockBalance.objects.get(item=self.bolt).avg_cost, D('1.8'))
        self.assertEqual(receipt.stock_entry.source_type, 'procurement.grn')
        order.refresh_from_db()
        self.assertEqual(order.status, PurchaseOrder.PARTIAL)

        self.receive(order, [D('60')])
        order.refresh_from_db()
        self.assertEqual(order.status, PurchaseOrder.RECEIVED)
        self.assertEqual(self.stock(self.bolt), D('100'))

    def test_cannot_receive_more_than_ordered_or_before_approval(self):
        draft = self.order()
        with self.assertRaises(ServiceError):
            self.receive(draft, [D('1')])
        order = self.approved_order()
        self.receive(order, [D('90')])
        with self.assertRaises(ServiceError):
            self.receive(order, [D('11')])
        self.assertEqual(self.stock(self.bolt), D('90'))

    def test_two_drafts_cannot_together_over_receive(self):
        order = self.approved_order()
        first = self.receive(order, [D('60')], post=False)
        second = self.receive(order, [D('60')], post=False)
        services.post_receipt(first, self.admin)
        with self.assertRaises(ServiceError):
            services.post_receipt(second, self.admin)
        self.assertEqual(self.stock(self.bolt), D('60'))

    def test_batch_tracked_items_need_a_batch(self):
        order = self.approved_order([{'item_id': self.resin.pk, 'quantity': D('10'), 'unit_price': D('8')}])
        with self.assertRaises(ServiceError):
            self.receive(order, [D('10')])
        self.assertEqual(self.stock(self.resin), D('0'))
        line = order.lines.get()
        receipt = services.create_receipt(self.org, self.admin, {
            'purchase_order_id': order.pk, 'warehouse_id': self.main.pk,
            'lines': [{'order_line_id': line.pk, 'quantity': D('10'), 'batch_number': 'B-1'}]})
        services.post_receipt(receipt, self.admin)
        self.assertEqual(self.stock(self.resin), D('10'))

    def test_warehouse_is_required_to_add_stock(self):
        order = self.approved_order()
        receipt = services.create_receipt(self.org, self.admin, {
            'purchase_order_id': order.pk, 'lines': [{'order_line_id': order.lines.get().pk, 'quantity': D('5')}]})
        with self.assertRaises(ServiceError):
            services.post_receipt(receipt, self.admin)
        receipt.refresh_from_db()
        self.assertEqual(receipt.status, GoodsReceipt.DRAFT)

    def test_cancelling_a_receipt_reverses_stock_and_order_status(self):
        order = self.approved_order()
        receipt = self.receive(order, [D('100')])
        order.refresh_from_db()
        self.assertEqual(order.status, PurchaseOrder.RECEIVED)
        services.cancel_receipt(receipt, self.admin)
        order.refresh_from_db()
        self.assertEqual(order.status, PurchaseOrder.APPROVED)
        self.assertEqual(order.lines.get().received_quantity, D('0'))
        self.assertEqual(self.stock(self.bolt), D('0'))

    def test_cancelling_is_blocked_when_the_stock_was_used(self):
        from Inventory.services import create_and_post_entry
        order = self.approved_order()
        receipt = self.receive(order, [D('100')])
        create_and_post_entry(self.org, self.admin, {
            'entry_type': 'outward', 'from_warehouse_id': self.main.pk, 'lines': [{'item_id': self.bolt.pk, 'quantity': D('80')}]})
        with self.assertRaises(ServiceError):
            services.cancel_receipt(receipt, self.admin)
        receipt.refresh_from_db()
        self.assertEqual(receipt.status, GoodsReceipt.POSTED)
        self.assertEqual(order.lines.get().received_quantity, D('100'))

    def test_order_with_received_goods_cannot_be_cancelled(self):
        order = self.approved_order()
        self.receive(order, [D('10')])
        with self.assertRaises(ServiceError):
            services.cancel_order(order, self.admin)
        services.close_order(order, self.admin)
        order.refresh_from_db()
        self.assertEqual(order.status, PurchaseOrder.CLOSED)


class ReturnTests(ProcurementCase):
    def setUp(self):
        super().setUp()
        self.po = self.approved_order()
        self.receipt = self.receive(self.po, [D('100')])

    def make_return(self, quantity, post=True):
        line = self.receipt.lines.get()
        purchase_return = services.create_return(self.org, self.admin, {
            'receipt_id': self.receipt.pk, 'reason': 'Damaged', 'lines': [{'receipt_line_id': line.pk, 'quantity': quantity}]})
        return services.post_return(purchase_return, self.admin) if post else purchase_return

    def test_return_reduces_stock_and_reopens_the_order(self):
        self.make_return(D('30'))
        self.assertEqual(self.stock(self.bolt), D('70'))
        self.po.refresh_from_db()
        self.assertEqual(self.po.status, PurchaseOrder.PARTIAL)
        self.assertEqual(self.receipt.lines.get().returned_quantity, D('30'))

    def test_cannot_return_more_than_received(self):
        self.make_return(D('60'))
        with self.assertRaises(ServiceError):
            self.make_return(D('50'))
        self.assertEqual(self.stock(self.bolt), D('40'))

    def test_cancelling_a_return_puts_everything_back(self):
        purchase_return = self.make_return(D('30'))
        services.cancel_return(purchase_return, self.admin)
        self.assertEqual(self.stock(self.bolt), D('100'))
        self.assertEqual(self.receipt.lines.get().returned_quantity, D('0'))
        self.po.refresh_from_db()
        self.assertEqual(self.po.status, PurchaseOrder.RECEIVED)

    def test_a_receipt_with_returns_cannot_be_cancelled(self):
        self.make_return(D('10'))
        with self.assertRaises(ServiceError):
            services.cancel_receipt(self.receipt, self.admin)


class WithoutInventoryTests(TestCase):
    def setUp(self):
        cache.clear()
        self.org, self.admin = make_org('solo', modules=('procurement',))
        self.vendor = Vendor.objects.create(organization=self.org, code='V-1', name='Paper Co')

    def test_procurement_works_alone_with_described_lines(self):
        order = services.create_order(self.org, self.admin, {
            'vendor_id': self.vendor.pk, 'lines': [{'description': 'A4 paper', 'unit': 'ream', 'quantity': D('10'), 'unit_price': D('4')}]})
        services.approve_order(order, self.admin)
        receipt = services.create_receipt(self.org, self.admin, {
            'purchase_order_id': order.pk, 'lines': [{'order_line_id': order.lines.get().pk, 'quantity': D('10')}]})
        services.post_receipt(receipt, self.admin)
        order.refresh_from_db()
        self.assertEqual(order.status, PurchaseOrder.RECEIVED)
        self.assertIsNone(receipt.stock_entry_id)
        self.assertFalse(StockEntry.objects.exists())

    def test_stock_items_and_warehouses_are_refused_when_inventory_is_off(self):
        item = Item.objects.create(organization=self.org, sku='A', name='A')
        with self.assertRaises(ServiceError):
            services.create_order(self.org, self.admin, {'vendor_id': self.vendor.pk, 'lines': [
                {'item_id': item.pk, 'quantity': D('1')}]})


class ApiTests(ProcurementCase):
    def setUp(self):
        super().setUp()
        self.other, self.other_admin = make_org('globex')
        self.other_vendor = Vendor.objects.create(organization=self.other, code='V-1', name='Other vendor')
        self.client = APIClient()

    def login(self, email, host='acme.localhost'):
        cache.clear()
        response = self.client.post('/user-api/auth/', {'email': email, 'password': PASSWORD}, format='json', HTTP_HOST=host)
        self.assertEqual(response.status_code, 200, response.content)

    def member(self, email, permissions, **extra):
        role = save_role(self.org, self.admin, {'name': f'Role {email}', 'permissions': permissions})
        create_member(self.org, self.admin, {'email': email, 'password': PASSWORD, 'all_branches': True,
                                            'role_ids': [role.pk], **extra})

    def test_vendor_api_numbers_codes_isolates_tenants_and_manages_contacts(self):
        self.login('admin@acme.test')
        created = self.client.post('/procurement-api/vendors/', {'name': 'New Vendor'}, format='json')
        self.assertEqual(created.status_code, 201, created.content)
        vendor_id = created.json()['data']['id']
        self.assertEqual(created.json()['data']['code'], 'V-00001')

        self.assertEqual(self.client.get(f'/procurement-api/vendors/{self.other_vendor.pk}/').status_code, 404)
        names = [v['name'] for v in self.client.get('/procurement-api/vendors/').json()['data']['results']]
        self.assertNotIn('Other vendor', names)

        first = self.client.post(f'/procurement-api/vendors/{vendor_id}/contacts/', {'name': 'Ann', 'is_primary': True}, format='json')
        second = self.client.post(f'/procurement-api/vendors/{vendor_id}/contacts/', {'name': 'Bob', 'is_primary': True}, format='json')
        self.assertEqual((first.status_code, second.status_code), (201, 201))
        contacts = self.client.get(f'/procurement-api/vendors/{vendor_id}/contacts/').json()['data']
        self.assertEqual([c['name'] for c in contacts if c['is_primary']], ['Bob'])
        self.assertEqual(self.client.delete(
            f"/procurement-api/vendors/{vendor_id}/contacts/{contacts[0]['id']}/").status_code, 200)

    def test_order_flow_through_the_api(self):
        self.login('admin@acme.test')
        response = self.client.post('/procurement-api/orders/', {
            'vendor_id': self.vendor.pk, 'delivery_warehouse_id': self.main.pk,
            'lines': [{'item_id': self.bolt.pk, 'quantity': '10', 'unit_price': '3', 'tax_rate_id': self.vat.pk}]}, format='json')
        self.assertEqual(response.status_code, 201, response.content)
        order = response.json()['data']
        self.assertEqual(order['total'], '33.00')

        self.assertEqual(self.client.post(f"/procurement-api/orders/{order['id']}/approve/").status_code, 200)
        line_id = order['lines'][0]['id']
        receipt = self.client.post('/procurement-api/receipts/', {
            'purchase_order_id': order['id'], 'lines': [{'order_line_id': line_id, 'quantity': '4'}]}, format='json')
        self.assertEqual(receipt.status_code, 201, receipt.content)
        self.assertEqual(receipt.json()['data']['warehouse'], self.main.pk)  # defaults to the order's warehouse
        posted = self.client.post(f"/procurement-api/receipts/{receipt.json()['data']['id']}/post/")
        self.assertEqual(posted.status_code, 200, posted.content)
        self.assertEqual(self.stock(self.bolt), D('4'))

        pending = self.client.get('/procurement-api/reports/pending-deliveries/').json()['data']['results']
        self.assertEqual(D(pending[0]['pending']), D('6'))
        by_vendor = self.client.get('/procurement-api/reports/by-vendor/').json()['data']['results']
        self.assertEqual((by_vendor[0]['vendor_name'], D(str(by_vendor[0]['total']))), ('Steel Co', D('33')))

    def test_approval_needs_its_own_permission(self):
        self.member('buyer@acme.test', [
            {'code': 'procurement.order.view'}, {'code': 'procurement.order.manage'}, {'code': 'procurement.vendor.view'}])
        self.login('buyer@acme.test')
        created = self.client.post('/procurement-api/orders/', {
            'vendor_id': self.vendor.pk, 'lines': [{'description': 'Pens', 'quantity': '1'}]}, format='json')
        self.assertEqual(created.status_code, 201, created.content)
        order_id = created.json()['data']['id']
        self.assertEqual(self.client.post(f'/procurement-api/orders/{order_id}/approve/').status_code, 403)
        self.assertEqual(self.client.get('/procurement-api/receipts/').status_code, 403)

    def test_users_with_own_scope_only_see_their_requests(self):
        self.member('ann@acme.test', [{'code': 'procurement.request.view', 'scope': 'own'},
                                      {'code': 'procurement.request.manage', 'scope': 'own'}])
        services.create_request(self.org, self.admin, {'lines': [{'description': 'Admin item', 'quantity': D('1')}]})
        self.login('ann@acme.test')
        mine = self.client.post('/procurement-api/requests/', {'lines': [{'description': 'My item', 'quantity': '2'}]}, format='json')
        self.assertEqual(mine.status_code, 201, mine.content)
        listed = self.client.get('/procurement-api/requests/').json()['data']
        self.assertEqual(listed['count'], 1)
        admin_request = PurchaseRequest.objects.get(created_by=self.admin)
        self.assertEqual(self.client.get(f'/procurement-api/requests/{admin_request.pk}/').status_code, 404)
        self.assertEqual(self.client.put(f'/procurement-api/requests/{admin_request.pk}/', {'purpose': 'x'}, format='json').status_code, 404)

    def test_documents_of_other_organizations_are_invisible(self):
        foreign = services.create_order(self.other, self.other_admin, {
            'vendor_id': self.other_vendor.pk, 'lines': [{'description': 'x', 'quantity': D('1')}]})
        self.login('admin@acme.test')
        self.assertEqual(self.client.get(f'/procurement-api/orders/{foreign.pk}/').status_code, 404)
        self.assertEqual(self.client.post(f'/procurement-api/orders/{foreign.pk}/approve/').status_code, 404)
        response = self.client.post('/procurement-api/receipts/', {
            'purchase_order_id': foreign.pk, 'lines': [{'order_line_id': foreign.lines.get().pk, 'quantity': '1'}]}, format='json')
        self.assertEqual(response.status_code, 404)

    def test_module_switched_off_blocks_the_api(self):
        set_module_enabled(self.org, 'procurement', False)
        self.login('admin@acme.test')
        self.assertEqual(self.client.get('/procurement-api/vendors/').status_code, 403)
        set_module_enabled(self.org, 'procurement', True)
        self.assertEqual(self.client.get('/procurement-api/vendors/').status_code, 200)

    def test_tax_rate_api(self):
        self.login('admin@acme.test')
        bad = self.client.post('/org-api/tax-rates/', {'name': 'Bad', 'rate': '120'}, format='json')
        self.assertEqual(bad.status_code, 400)
        clash = self.client.post('/org-api/tax-rates/', {'name': 'vat 10', 'rate': '10'}, format='json')
        self.assertEqual(clash.status_code, 400)
        ok = self.client.post('/org-api/tax-rates/', {'name': 'GST 5', 'rate': '5'}, format='json')
        self.assertEqual(ok.status_code, 201, ok.content)
