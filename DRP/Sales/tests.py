from datetime import timedelta
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from AccessControl.services import save_role
from Inventory import services as stock
from Inventory.models import Item, StockBalance, StockEntry, Warehouse
from Organization.models import Branch, TaxRate
from Organization.services import create_organization, set_module_enabled
from Sales import services
from Sales.models import Customer, Delivery, SalesInvoice, SalesOrder
from UserDetail.services import create_member
from utils.exceptions import ServiceError

PASSWORD = 'Str0ng-Pass-123!'
D = Decimal


def make_org(slug, modules=('sales', 'inventory')):
    return create_organization(name=slug.title(), slug=slug, admin_email=f'admin@{slug}.test',
                               admin_password=PASSWORD, module_keys=modules)


class SalesCase(TestCase):
    def setUp(self):
        cache.clear()
        self.org, self.admin = make_org('acme')
        hq = Branch.objects.get(organization=self.org, code='HO')
        self.main = Warehouse.objects.create(organization=self.org, name='Main', code='MAIN', branch=hq)
        self.bolt = Item.objects.create(organization=self.org, sku='BOLT', name='Bolt', unit='pcs', sale_price=D('3'))
        self.resin = Item.objects.create(organization=self.org, sku='RESIN', name='Resin', unit='kg', track_batches=True)
        self.vat = TaxRate.objects.create(organization=self.org, name='VAT 10', rate=D('10'))
        self.customer = Customer.objects.create(organization=self.org, code='C-1', name='Blue Corp', payment_terms_days=30)
        self.add_stock(self.bolt, D('100'))

    def add_stock(self, item, quantity, batch=''):
        stock.create_and_post_entry(self.org, self.admin, {
            'entry_type': 'inward', 'to_warehouse_id': self.main.pk,
            'lines': [{'item_id': item.pk, 'quantity': quantity, 'unit_cost': D('1'), 'batch_number': batch}]})

    def order(self, lines=None, **extra):
        lines = lines or [{'item_id': self.bolt.pk, 'quantity': D('40'), 'unit_price': D('5')}]
        return services.create_order(self.org, self.admin, {
            'customer_id': self.customer.pk, 'warehouse_id': self.main.pk, 'lines': lines, **extra})

    def confirmed_order(self, lines=None, **extra):
        return services.confirm_order(self.order(lines, **extra), self.admin)

    def deliver(self, order, quantities, post=True, **extra):
        lines = [{'order_line_id': line.pk, 'quantity': q} for line, q in zip(order.lines.all(), quantities) if q]
        delivery = services.create_delivery(self.org, self.admin, {'sales_order_id': order.pk, 'lines': lines, **extra})
        return services.post_delivery(delivery, self.admin) if post else delivery

    def invoice(self, order, quantities, issue=True):
        lines = [{'order_line_id': line.pk, 'quantity': q} for line, q in zip(order.lines.all(), quantities) if q]
        invoice = services.create_invoice(self.org, self.admin, {'sales_order_id': order.pk, 'lines': lines})
        return services.issue_invoice(invoice, self.admin) if issue else invoice

    def stock_of(self, item):
        balance = StockBalance.objects.filter(item=item, warehouse=self.main).first()
        return balance.quantity if balance else D('0')


class QuotationAndOrderTests(SalesCase):
    def test_order_totals_and_defaults(self):
        order = self.order([{'item_id': self.bolt.pk, 'quantity': D('10'), 'unit_price': D('5'),
                             'discount_percent': D('10'), 'tax_rate_id': self.vat.pk}])
        self.assertEqual((order.subtotal, order.tax_total, order.total), (D('45.00'), D('4.50'), D('49.50')))
        self.assertEqual(order.payment_terms_days, 30)
        self.assertTrue(order.number.startswith('SO-') and order.number.endswith('-00001'))

    def test_quotation_flow_to_order(self):
        quotation = services.create_quotation(self.org, self.admin, {
            'customer_id': self.customer.pk, 'reference': 'RFQ-9', 'valid_until': timezone.localdate() + timedelta(days=10),
            'lines': [{'item_id': self.bolt.pk, 'quantity': D('50'), 'unit_price': D('2.5'), 'tax_rate_id': self.vat.pk}]})
        with self.assertRaises(ServiceError):
            services.decide_quotation(quotation, self.admin, True)       # not sent yet
        services.send_quotation(quotation, self.admin)
        with self.assertRaises(ServiceError):
            services.update_quotation(quotation, self.admin, {'reference': 'x'})   # sent quotations are locked
        services.decide_quotation(quotation, self.admin, True)
        order = services.order_from_quotation(quotation, self.admin)
        quotation.refresh_from_db()
        self.assertEqual(quotation.status, 'ordered')
        self.assertEqual((order.total, order.reference, order.quotation_id), (D('137.50'), 'RFQ-9', quotation.pk))

    def test_expired_quotation_cannot_be_accepted(self):
        quotation = services.create_quotation(self.org, self.admin, {
            'customer_id': self.customer.pk, 'valid_until': timezone.localdate() - timedelta(days=1),
            'lines': [{'description': 'Service', 'quantity': D('1'), 'unit_price': D('10')}]})
        services.send_quotation(quotation, self.admin)
        with self.assertRaises(ServiceError):
            services.decide_quotation(quotation, self.admin, True)

    def test_only_drafts_are_editable_and_customers_must_belong_to_the_organization(self):
        order = self.order()
        services.update_order(order, self.admin, {'reference': 'PO-1'})
        services.confirm_order(order, self.admin)
        with self.assertRaises(ServiceError):
            services.update_order(order, self.admin, {'reference': 'again'})
        other, _ = make_org('globex')
        foreign = Customer.objects.create(organization=other, code='C-9', name='Other')
        with self.assertRaises(ServiceError):
            services.create_order(self.org, self.admin, {'customer_id': foreign.pk, 'lines': [{'description': 'x', 'quantity': D('1')}]})

    def test_inactive_customers_cannot_be_sold_to(self):
        self.customer.active = False
        self.customer.save()
        with self.assertRaises(ServiceError):
            self.order()


class DeliveryTests(SalesCase):
    def test_delivery_takes_stock_out_and_tracks_the_order(self):
        order = self.confirmed_order()
        delivery = self.deliver(order, [D('25')])
        self.assertEqual(self.stock_of(self.bolt), D('75'))
        self.assertEqual(delivery.stock_entry.source_type, 'sales.delivery')
        order.refresh_from_db()
        self.assertEqual(order.status, SalesOrder.PARTIAL)
        self.deliver(order, [D('15')])
        order.refresh_from_db()
        self.assertEqual(order.status, SalesOrder.DELIVERED)
        self.assertEqual(self.stock_of(self.bolt), D('60'))

    def test_cannot_deliver_before_confirmation_or_more_than_ordered(self):
        draft = self.order()
        with self.assertRaises(ServiceError):
            self.deliver(draft, [D('1')])
        order = self.confirmed_order()
        with self.assertRaises(ServiceError):
            self.deliver(order, [D('41')])
        self.assertEqual(self.stock_of(self.bolt), D('100'))

    def test_two_drafts_cannot_together_over_deliver(self):
        order = self.confirmed_order()
        first = self.deliver(order, [D('30')], post=False)
        second = self.deliver(order, [D('30')], post=False)
        services.post_delivery(first, self.admin)
        with self.assertRaises(ServiceError):
            services.post_delivery(second, self.admin)
        self.assertEqual(self.stock_of(self.bolt), D('70'))

    def test_not_enough_stock_blocks_the_delivery(self):
        order = self.confirmed_order([{'item_id': self.bolt.pk, 'quantity': D('150'), 'unit_price': D('5')}])
        with self.assertRaises(ServiceError):
            self.deliver(order, [D('150')])
        order.refresh_from_db()
        self.assertEqual(order.status, SalesOrder.CONFIRMED)
        self.assertEqual(order.lines.get().delivered_quantity, D('0'))
        self.assertEqual(self.stock_of(self.bolt), D('100'))

    def test_batch_items_need_a_batch(self):
        self.add_stock(self.resin, D('20'), batch='B-1')
        order = self.confirmed_order([{'item_id': self.resin.pk, 'quantity': D('5'), 'unit_price': D('8')}])
        with self.assertRaises(ServiceError):
            self.deliver(order, [D('5')])
        line = order.lines.get()
        delivery = services.create_delivery(self.org, self.admin, {
            'sales_order_id': order.pk, 'lines': [{'order_line_id': line.pk, 'quantity': D('5'), 'batch_number': 'B-1'}]})
        services.post_delivery(delivery, self.admin)
        self.assertEqual(self.stock_of(self.resin), D('15'))

    def test_cancelling_a_delivery_puts_the_stock_back(self):
        order = self.confirmed_order()
        delivery = self.deliver(order, [D('40')])
        services.cancel_delivery(delivery, self.admin)
        order.refresh_from_db()
        self.assertEqual(order.status, SalesOrder.CONFIRMED)
        self.assertEqual(order.lines.get().delivered_quantity, D('0'))
        self.assertEqual(self.stock_of(self.bolt), D('100'))

    def test_warehouse_is_required_to_take_stock_out(self):
        order = self.confirmed_order(warehouse_id=None)
        delivery = services.create_delivery(self.org, self.admin, {
            'sales_order_id': order.pk, 'lines': [{'order_line_id': order.lines.get().pk, 'quantity': D('5')}]})
        with self.assertRaises(ServiceError):
            services.post_delivery(delivery, self.admin)
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, Delivery.DRAFT)

    def test_orders_with_deliveries_cannot_be_cancelled(self):
        order = self.confirmed_order()
        self.deliver(order, [D('10')])
        with self.assertRaises(ServiceError):
            services.cancel_order(order, self.admin)
        services.close_order(order, self.admin)
        order.refresh_from_db()
        self.assertEqual(order.status, SalesOrder.CLOSED)


class InvoiceTests(SalesCase):
    def test_invoice_from_an_order_copies_prices_and_sets_the_due_date(self):
        order = self.confirmed_order([{'item_id': self.bolt.pk, 'quantity': D('40'), 'unit_price': D('5'),
                                       'discount_percent': D('10'), 'tax_rate_id': self.vat.pk}])
        invoice = self.invoice(order, [D('10')])
        self.assertEqual((invoice.subtotal, invoice.tax_total, invoice.total), (D('45.00'), D('4.50'), D('49.50')))
        self.assertEqual(invoice.due_date, invoice.invoice_date + timedelta(days=30))
        self.assertEqual(invoice.status, SalesInvoice.ISSUED)
        self.assertEqual(order.lines.get().invoiced_quantity, D('10'))

    def test_cannot_invoice_more_than_the_order_even_across_drafts(self):
        order = self.confirmed_order()
        first = self.invoice(order, [D('30')], issue=False)
        second = self.invoice(order, [D('30')], issue=False)
        services.issue_invoice(first, self.admin)
        with self.assertRaises(ServiceError):
            services.issue_invoice(second, self.admin)
        self.assertEqual(order.lines.get().invoiced_quantity, D('30'))

    def test_draft_orders_cannot_be_invoiced_and_customers_must_match(self):
        draft = self.order()
        with self.assertRaises(ServiceError):
            services.create_invoice(self.org, self.admin, {
                'sales_order_id': draft.pk, 'lines': [{'order_line_id': draft.lines.get().pk, 'quantity': D('1')}]})

    def test_direct_invoice_without_an_order(self):
        invoice = services.create_invoice(self.org, self.admin, {
            'customer_id': self.customer.pk,
            'lines': [{'description': 'Consulting', 'unit': 'hr', 'quantity': D('3'), 'unit_price': D('100'), 'tax_rate_id': self.vat.pk}]})
        services.issue_invoice(invoice, self.admin)
        invoice.refresh_from_db()
        self.assertEqual((invoice.total, invoice.status), (D('330.00'), SalesInvoice.ISSUED))
        self.assertIsNone(invoice.sales_order_id)

    def test_payments_move_the_invoice_through_partial_to_paid(self):
        invoice = self.invoice(self.confirmed_order(), [D('40')])      # 200.00
        services.record_payment(invoice, self.admin, {'amount': D('50')})
        invoice.refresh_from_db()
        self.assertEqual((invoice.status, invoice.paid_amount, invoice.balance), (SalesInvoice.PARTIAL, D('50.00'), D('150.00')))
        with self.assertRaises(ServiceError):
            services.record_payment(invoice, self.admin, {'amount': D('150.01')})
        with self.assertRaises(ServiceError):
            services.record_payment(invoice, self.admin, {'amount': D('0')})
        payment = services.record_payment(invoice, self.admin, {'amount': D('150')})
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, SalesInvoice.PAID)
        with self.assertRaises(ServiceError):
            services.record_payment(invoice, self.admin, {'amount': D('1')})   # nothing owed any more

        services.remove_payment(invoice, self.admin, payment.pk)
        invoice.refresh_from_db()
        self.assertEqual((invoice.status, invoice.paid_amount), (SalesInvoice.PARTIAL, D('50.00')))

    def test_cancelling_an_invoice_frees_the_quantity_but_not_when_paid(self):
        order = self.confirmed_order()
        invoice = self.invoice(order, [D('40')])
        services.record_payment(invoice, self.admin, {'amount': D('10')})
        with self.assertRaises(ServiceError):
            services.cancel_invoice(invoice, self.admin)
        services.remove_payment(invoice, self.admin, invoice.payments.get().pk)
        services.cancel_invoice(invoice, self.admin)
        self.assertEqual(order.lines.get().invoiced_quantity, D('0'))
        again = self.invoice(order, [D('40')])
        self.assertEqual(again.status, SalesInvoice.ISSUED)

    def test_orders_with_invoices_cannot_be_cancelled(self):
        order = self.confirmed_order()
        self.invoice(order, [D('5')])
        with self.assertRaises(ServiceError):
            services.cancel_order(order, self.admin)


class WithoutInventoryTests(TestCase):
    def setUp(self):
        cache.clear()
        self.org, self.admin = make_org('solo', modules=('sales',))
        self.customer = Customer.objects.create(organization=self.org, code='C-1', name='Walk-in')

    def test_sales_works_alone_with_described_lines(self):
        order = services.create_order(self.org, self.admin, {
            'customer_id': self.customer.pk, 'lines': [{'description': 'Setup fee', 'quantity': D('1'), 'unit_price': D('250')}]})
        services.confirm_order(order, self.admin)
        delivery = services.create_delivery(self.org, self.admin, {
            'sales_order_id': order.pk, 'lines': [{'order_line_id': order.lines.get().pk, 'quantity': D('1')}]})
        services.post_delivery(delivery, self.admin)
        order.refresh_from_db()
        self.assertEqual(order.status, SalesOrder.DELIVERED)
        self.assertIsNone(delivery.stock_entry_id)
        self.assertFalse(StockEntry.objects.exists())

    def test_stock_items_are_refused_when_inventory_is_off(self):
        item = Item.objects.create(organization=self.org, sku='A', name='A')
        with self.assertRaises(ServiceError):
            services.create_order(self.org, self.admin, {'customer_id': self.customer.pk, 'lines': [
                {'item_id': item.pk, 'quantity': D('1')}]})


class ApiTests(SalesCase):
    def setUp(self):
        super().setUp()
        self.other, self.other_admin = make_org('globex')
        self.other_customer = Customer.objects.create(organization=self.other, code='C-1', name='Other customer')
        self.client = APIClient()

    def login(self, email, host='acme.localhost'):
        cache.clear()
        response = self.client.post('/user-api/auth/', {'email': email, 'password': PASSWORD}, format='json', HTTP_HOST=host)
        self.assertEqual(response.status_code, 200, response.content)

    def member(self, email, permissions):
        role = save_role(self.org, self.admin, {'name': f'Role {email}', 'permissions': permissions})
        create_member(self.org, self.admin, {'email': email, 'password': PASSWORD, 'all_branches': True, 'role_ids': [role.pk]})

    def test_customer_api_codes_isolation_and_contacts(self):
        self.login('admin@acme.test')
        created = self.client.post('/sales-api/customers/', {'name': 'New Customer'}, format='json')
        self.assertEqual(created.status_code, 201, created.content)
        customer_id = created.json()['data']['id']
        self.assertEqual(created.json()['data']['code'], 'C-00001')
        self.assertEqual(self.client.get(f'/sales-api/customers/{self.other_customer.pk}/').status_code, 404)
        names = [c['name'] for c in self.client.get('/sales-api/customers/').json()['data']['results']]
        self.assertNotIn('Other customer', names)

        self.client.post(f'/sales-api/customers/{customer_id}/contacts/', {'name': 'Ann', 'is_primary': True}, format='json')
        self.client.post(f'/sales-api/customers/{customer_id}/contacts/', {'name': 'Bob', 'is_primary': True}, format='json')
        contacts = self.client.get(f'/sales-api/customers/{customer_id}/contacts/').json()['data']
        self.assertEqual([c['name'] for c in contacts if c['is_primary']], ['Bob'])

    def test_sale_to_payment_through_the_api(self):
        self.login('admin@acme.test')
        order = self.client.post('/sales-api/orders/', {
            'customer_id': self.customer.pk, 'warehouse_id': self.main.pk,
            'lines': [{'item_id': self.bolt.pk, 'quantity': '10', 'unit_price': '4', 'tax_rate_id': self.vat.pk}]}, format='json')
        self.assertEqual(order.status_code, 201, order.content)
        order = order.json()['data']
        self.assertEqual(order['total'], '44.00')
        self.assertEqual(self.client.post(f"/sales-api/orders/{order['id']}/confirm/").status_code, 200)
        line_id = order['lines'][0]['id']

        delivery = self.client.post('/sales-api/deliveries/', {
            'sales_order_id': order['id'], 'lines': [{'order_line_id': line_id, 'quantity': '6'}]}, format='json')
        self.assertEqual(delivery.status_code, 201, delivery.content)
        self.assertEqual(delivery.json()['data']['warehouse'], self.main.pk)
        posted = self.client.post(f"/sales-api/deliveries/{delivery.json()['data']['id']}/post/")
        self.assertEqual(posted.status_code, 200, posted.content)
        self.assertEqual(self.stock_of(self.bolt), D('94'))

        invoice = self.client.post('/sales-api/invoices/', {
            'sales_order_id': order['id'], 'lines': [{'order_line_id': line_id, 'quantity': '10'}]}, format='json')
        self.assertEqual(invoice.status_code, 201, invoice.content)
        invoice_id = invoice.json()['data']['id']
        self.assertEqual(self.client.post(f'/sales-api/invoices/{invoice_id}/issue/').status_code, 200)
        paid = self.client.post(f'/sales-api/invoices/{invoice_id}/payments/', {'amount': '20', 'method': 'cash'}, format='json')
        self.assertEqual(paid.status_code, 201, paid.content)
        detail = self.client.get(f'/sales-api/invoices/{invoice_id}/').json()['data']
        self.assertEqual((detail['status'], detail['balance'], len(detail['payments'])), ('partially_paid', '24.00', 1))

        pending = self.client.get('/sales-api/reports/pending-deliveries/').json()['data']['results']
        self.assertEqual(D(pending[0]['pending']), D('4'))
        receivables = self.client.get('/sales-api/reports/receivables/').json()['data']['results']
        self.assertEqual((receivables[0]['number'], D(str(receivables[0]['balance']))), (detail['number'], D('24')))
        by_customer = self.client.get('/sales-api/reports/by-customer/').json()['data']['results']
        self.assertEqual((by_customer[0]['customer_name'], D(str(by_customer[0]['total'])), D(str(by_customer[0]['balance']))), ('Blue Corp', D('44'), D('24')))
        customer = self.client.get(f'/sales-api/customers/{self.customer.pk}/').json()['data']
        self.assertEqual(D(str(customer['outstanding'])), D('24'))

    def test_overdue_filter(self):
        invoice = self.invoice(self.confirmed_order(), [D('10')])
        SalesInvoice.objects.filter(pk=invoice.pk).update(due_date=timezone.localdate() - timedelta(days=5))
        self.login('admin@acme.test')
        listed = self.client.get('/sales-api/invoices/?overdue=true').json()['data']
        self.assertEqual(listed['count'], 1)
        self.assertTrue(listed['results'][0]['is_overdue'])
        receivable = self.client.get('/sales-api/reports/receivables/').json()['data']['results'][0]
        self.assertEqual(receivable['days_overdue'], 5)

    def test_each_step_needs_its_own_permission(self):
        self.member('seller@acme.test', [
            {'code': 'sales.order.view'}, {'code': 'sales.order.manage'}, {'code': 'sales.customer.view'}])
        self.login('seller@acme.test')
        created = self.client.post('/sales-api/orders/', {
            'customer_id': self.customer.pk, 'lines': [{'description': 'Pens', 'quantity': '1'}]}, format='json')
        self.assertEqual(created.status_code, 201, created.content)
        order_id = created.json()['data']['id']
        self.assertEqual(self.client.post(f'/sales-api/orders/{order_id}/confirm/').status_code, 403)
        self.assertEqual(self.client.get('/sales-api/invoices/').status_code, 403)
        self.assertEqual(self.client.get('/sales-api/reports/receivables/').status_code, 403)

    def test_users_with_own_scope_only_see_their_documents(self):
        self.member('ann@acme.test', [{'code': 'sales.quotation.view', 'scope': 'own'}, {'code': 'sales.quotation.manage', 'scope': 'own'}])
        services.create_quotation(self.org, self.admin, {'customer_id': self.customer.pk, 'lines': [{'description': 'x', 'quantity': D('1')}]})
        self.login('ann@acme.test')
        mine = self.client.post('/sales-api/quotations/', {
            'customer_id': self.customer.pk, 'lines': [{'description': 'y', 'quantity': '2'}]}, format='json')
        self.assertEqual(mine.status_code, 201, mine.content)
        self.assertEqual(self.client.get('/sales-api/quotations/').json()['data']['count'], 1)
        admin_quote = self.org.sales_salesquotation_set.get(created_by=self.admin)
        self.assertEqual(self.client.get(f'/sales-api/quotations/{admin_quote.pk}/').status_code, 404)

    def test_documents_of_other_organizations_are_invisible(self):
        foreign = services.create_order(self.other, self.other_admin, {
            'customer_id': self.other_customer.pk, 'lines': [{'description': 'x', 'quantity': D('1')}]})
        self.login('admin@acme.test')
        self.assertEqual(self.client.get(f'/sales-api/orders/{foreign.pk}/').status_code, 404)
        self.assertEqual(self.client.post(f'/sales-api/orders/{foreign.pk}/confirm/').status_code, 404)
        reply = self.client.post('/sales-api/deliveries/', {
            'sales_order_id': foreign.pk, 'lines': [{'order_line_id': foreign.lines.get().pk, 'quantity': '1'}]}, format='json')
        self.assertEqual(reply.status_code, 404)

    def test_module_switched_off_blocks_the_api(self):
        set_module_enabled(self.org, 'sales', False)
        self.login('admin@acme.test')
        self.assertEqual(self.client.get('/sales-api/customers/').status_code, 403)
        set_module_enabled(self.org, 'sales', True)
        self.assertEqual(self.client.get('/sales-api/customers/').status_code, 200)

    def test_item_selling_price_is_exposed(self):
        self.login('admin@acme.test')
        items = self.client.get('/inventory-api/items/?search=BOLT').json()['data']['results']
        self.assertEqual(D(items[0]['sale_price']), D('3'))
        bad = self.client.put(f'/inventory-api/items/{self.bolt.pk}/', {'sale_price': '-1'}, format='json')
        self.assertEqual(bad.status_code, 400)


class ReturnTests(SalesCase):
    def delivered(self, quantity='40'):
        order = self.confirmed_order()
        return order, self.deliver(order, [D(quantity)])

    def sales_return(self, delivery, quantity, post=True):
        line = delivery.lines.get()
        record = services.create_return(self.org, self.admin, {
            'delivery_id': delivery.pk, 'reason': 'Damaged', 'lines': [{'delivery_line_id': line.pk, 'quantity': D(quantity)}]})
        return services.post_return(record, self.admin) if post else record

    def test_return_puts_stock_back_and_reopens_the_order(self):
        order, delivery = self.delivered()
        self.assertEqual(self.stock_of(self.bolt), D('60'))
        record = self.sales_return(delivery, '15')
        self.assertEqual(self.stock_of(self.bolt), D('75'))
        self.assertEqual(record.stock_entry.source_type, 'sales.return')
        order.refresh_from_db()
        self.assertEqual(order.status, SalesOrder.PARTIAL)
        line = order.lines.get()
        self.assertEqual(line.delivered_quantity, D('25'))
        self.assertEqual(delivery.lines.get().returned_quantity, D('15'))

    def test_returned_stock_keeps_the_cost_it_left_with(self):
        _, delivery = self.delivered('10')
        self.sales_return(delivery, '10')
        balance = StockBalance.objects.get(item=self.bolt, warehouse=self.main)
        self.assertEqual((balance.quantity, balance.avg_cost), (D('100'), D('1.0000')))

    def test_cannot_return_more_than_delivered_even_across_drafts(self):
        _, delivery = self.delivered('10')
        first = self.sales_return(delivery, '6', post=False)
        second = self.sales_return(delivery, '6', post=False)
        services.post_return(first, self.admin)
        with self.assertRaises(ServiceError):
            services.post_return(second, self.admin)
        with self.assertRaises(ServiceError):
            self.sales_return(delivery, '0', post=False)

    def test_only_posted_deliveries_can_be_returned(self):
        order = self.confirmed_order()
        draft = self.deliver(order, [D('5')], post=False)
        with self.assertRaises(ServiceError):
            services.create_return(self.org, self.admin, {
                'delivery_id': draft.pk, 'lines': [{'delivery_line_id': draft.lines.get().pk, 'quantity': D('1')}]})

    def test_cancelling_a_return_takes_the_stock_out_again(self):
        order, delivery = self.delivered()
        record = self.sales_return(delivery, '40')
        order.refresh_from_db()
        self.assertEqual(order.status, SalesOrder.CONFIRMED)
        services.cancel_return(record, self.admin)
        order.refresh_from_db()
        self.assertEqual(order.status, SalesOrder.DELIVERED)
        self.assertEqual(self.stock_of(self.bolt), D('60'))
        self.assertEqual(delivery.lines.get().returned_quantity, D('0'))

    def test_a_delivery_with_returns_cannot_be_cancelled(self):
        _, delivery = self.delivered()
        record = self.sales_return(delivery, '5')
        with self.assertRaises(ServiceError):
            services.cancel_delivery(delivery, self.admin)
        services.cancel_return(record, self.admin)
        services.cancel_delivery(delivery, self.admin)
        self.assertEqual(self.stock_of(self.bolt), D('100'))


class CreditNoteTests(SalesCase):
    def issued_invoice(self, quantity='40'):
        order = self.confirmed_order([{'item_id': self.bolt.pk, 'quantity': D('40'), 'unit_price': D('5'), 'tax_rate_id': self.vat.pk}])
        return order, self.invoice(order, [D(quantity)])           # 40 x 5 + 10% = 220.00

    def credit(self, invoice, quantity, issue=True, **extra):
        line = invoice.lines.get()
        note = services.create_credit_note(self.org, self.admin, {
            'invoice_id': invoice.pk, 'reason': 'Returned', 'lines': [{'invoice_line_id': line.pk, 'quantity': D(quantity)}], **extra})
        return services.issue_credit_note(note, self.admin) if issue else note

    def test_credit_note_lowers_what_is_owed(self):
        _, invoice = self.issued_invoice()
        note = self.credit(invoice, '10')                           # 10 x 5 + 10% = 55.00
        self.assertEqual((note.subtotal, note.tax_total, note.total, note.status), (D('50.00'), D('5.00'), D('55.00'), 'issued'))
        invoice.refresh_from_db()
        self.assertEqual((invoice.credited_amount, invoice.balance, invoice.status), (D('55.00'), D('165.00'), SalesInvoice.ISSUED))
        self.assertEqual(invoice.lines.get().credited_quantity, D('10'))

    def test_credit_is_capped_by_the_invoice_even_across_drafts(self):
        _, invoice = self.issued_invoice()
        first = self.credit(invoice, '30', issue=False)
        second = self.credit(invoice, '30', issue=False)
        services.issue_credit_note(first, self.admin)
        with self.assertRaises(ServiceError):
            services.issue_credit_note(second, self.admin)
        invoice.refresh_from_db()
        self.assertEqual(invoice.credited_amount, D('165.00'))

    def test_a_fully_credited_invoice_is_closed_out(self):
        _, invoice = self.issued_invoice()
        self.credit(invoice, '40')
        invoice.refresh_from_db()
        self.assertEqual((invoice.status, invoice.balance), (SalesInvoice.CREDITED, D('0.00')))
        with self.assertRaises(ServiceError):
            services.record_payment(invoice, self.admin, {'amount': D('1')})
        with self.assertRaises(ServiceError):
            self.credit(invoice, '1')

    def test_credit_after_payment_leaves_a_refund_due(self):
        _, invoice = self.issued_invoice()
        services.record_payment(invoice, self.admin, {'amount': D('220')})
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, SalesInvoice.PAID)
        self.credit(invoice, '10')
        invoice.refresh_from_db()
        self.assertEqual((invoice.status, invoice.balance), (SalesInvoice.PAID, D('-55.00')))

        with self.assertRaises(ServiceError):
            services.record_refund(invoice, self.admin, {'amount': D('55.01')})
        refund = services.record_refund(invoice, self.admin, {'amount': D('55')})
        invoice.refresh_from_db()
        self.assertEqual((refund.amount, invoice.paid_amount, invoice.balance, invoice.status), (D('-55.00'), D('165.00'), D('0.00'), SalesInvoice.PAID))
        with self.assertRaises(ServiceError):
            services.record_refund(invoice, self.admin, {'amount': D('1')})

    def test_partial_payment_then_credit_can_settle_the_invoice(self):
        _, invoice = self.issued_invoice()
        services.record_payment(invoice, self.admin, {'amount': D('165')})
        self.credit(invoice, '10')                                   # owed 220 - 55 = 165, already paid
        invoice.refresh_from_db()
        self.assertEqual((invoice.status, invoice.balance), (SalesInvoice.PAID, D('0.00')))

    def test_cancelling_a_credit_note_restores_the_invoice(self):
        _, invoice = self.issued_invoice()
        note = self.credit(invoice, '40')
        services.cancel_credit_note(note, self.admin)
        invoice.refresh_from_db()
        self.assertEqual((invoice.status, invoice.credited_amount, invoice.balance), (SalesInvoice.ISSUED, D('0.00'), D('220.00')))
        self.assertEqual(invoice.lines.get().credited_quantity, D('0'))

    def test_invoices_with_credit_notes_cannot_be_cancelled(self):
        _, invoice = self.issued_invoice()
        note = self.credit(invoice, '5')
        with self.assertRaises(ServiceError):
            services.cancel_invoice(invoice, self.admin)
        services.cancel_credit_note(note, self.admin)
        services.cancel_invoice(invoice, self.admin)

    def test_free_form_adjustment_and_draft_invoices(self):
        _, invoice = self.issued_invoice()
        note = services.create_credit_note(self.org, self.admin, {
            'invoice_id': invoice.pk, 'reason': 'Goodwill',
            'lines': [{'description': 'Price adjustment', 'quantity': D('1'), 'unit_price': D('20')}]})
        services.issue_credit_note(note, self.admin)
        invoice.refresh_from_db()
        self.assertEqual(invoice.credited_amount, D('20.00'))
        draft = self.invoice(self.confirmed_order(), [D('5')], issue=False)
        with self.assertRaises(ServiceError):
            services.create_credit_note(self.org, self.admin, {
                'invoice_id': draft.pk, 'lines': [{'description': 'x', 'quantity': D('1'), 'unit_price': D('1')}]})

    def test_credit_note_can_reference_a_sales_return(self):
        order = self.confirmed_order()
        delivery = self.deliver(order, [D('40')])
        invoice = self.invoice(order, [D('40')])
        record = services.post_return(services.create_return(self.org, self.admin, {
            'delivery_id': delivery.pk, 'lines': [{'delivery_line_id': delivery.lines.get().pk, 'quantity': D('4')}]}), self.admin)
        note = self.credit(invoice, '4', sales_return_id=record.pk)
        self.assertEqual(note.sales_return_id, record.pk)


class ReturnApiTests(SalesCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        cache.clear()
        self.client.post('/user-api/auth/', {'email': 'admin@acme.test', 'password': PASSWORD}, format='json', HTTP_HOST='acme.localhost')

    def test_return_and_credit_through_the_api(self):
        order = self.confirmed_order()
        delivery = self.deliver(order, [D('20')])
        reply = self.client.post('/sales-api/returns/', {
            'delivery_id': delivery.pk, 'reason': 'Wrong size',
            'lines': [{'delivery_line_id': delivery.lines.get().pk, 'quantity': '5'}]}, format='json')
        self.assertEqual(reply.status_code, 201, reply.content)
        record_id = reply.json()['data']['id']
        self.assertEqual(self.client.post(f'/sales-api/returns/{record_id}/post/').status_code, 200)
        detail = self.client.get(f'/sales-api/returns/{record_id}/').json()['data']
        self.assertEqual((detail['status'], detail['order_number'], detail['lines'][0]['description']), ('posted', order.number, 'Bolt'))
        self.assertEqual(self.stock_of(self.bolt), D('85'))

        invoice = self.invoice(order, [D('20')])
        reply = self.client.post('/sales-api/credit-notes/', {
            'invoice_id': invoice.pk, 'sales_return_id': record_id,
            'lines': [{'invoice_line_id': invoice.lines.get().pk, 'quantity': '5'}]}, format='json')
        self.assertEqual(reply.status_code, 201, reply.content)
        note_id = reply.json()['data']['id']
        self.assertEqual(reply.json()['data']['total'], '25.00')
        self.assertEqual(self.client.post(f'/sales-api/credit-notes/{note_id}/issue/').status_code, 200)
        shown = self.client.get(f'/sales-api/invoices/{invoice.pk}/').json()['data']
        self.assertEqual((shown['credited_amount'], shown['balance']), ('25.00', '75.00'))
        self.assertEqual(self.client.get(f'/sales-api/credit-notes/?invoice={invoice.pk}').json()['data']['count'], 1)

    def test_refund_endpoint_and_flags(self):
        order = self.confirmed_order()
        invoice = self.invoice(order, [D('10')])                      # 50.00
        services.record_payment(invoice, self.admin, {'amount': D('50')})
        note = services.create_credit_note(self.org, self.admin, {
            'invoice_id': invoice.pk, 'lines': [{'invoice_line_id': invoice.lines.get().pk, 'quantity': D('2')}]})
        services.issue_credit_note(note, self.admin)
        shown = self.client.get(f'/sales-api/invoices/{invoice.pk}/').json()['data']
        self.assertEqual(shown['refund_due'], '10.00')
        refund = self.client.post(f'/sales-api/invoices/{invoice.pk}/refunds/', {'amount': '10', 'method': 'cash'}, format='json')
        self.assertEqual(refund.status_code, 201, refund.content)
        self.assertTrue(refund.json()['data']['is_refund'])
        again = self.client.get(f'/sales-api/invoices/{invoice.pk}/').json()['data']
        self.assertIsNone(again['refund_due'])

    def test_returns_and_credit_notes_need_their_own_permissions(self):
        role = save_role(self.org, self.admin, {'name': 'Clerk', 'permissions': [{'code': 'sales.return.view'}, {'code': 'sales.return.manage'}]})
        create_member(self.org, self.admin, {'email': 'clerk@acme.test', 'password': PASSWORD, 'all_branches': True, 'role_ids': [role.pk]})
        cache.clear()
        clerk = APIClient()
        clerk.post('/user-api/auth/', {'email': 'clerk@acme.test', 'password': PASSWORD}, format='json', HTTP_HOST='acme.localhost')
        self.assertEqual(clerk.get('/sales-api/returns/').status_code, 200)
        self.assertEqual(clerk.get('/sales-api/credit-notes/').status_code, 403)
        delivery = self.deliver(self.confirmed_order(), [D('5')])
        created = clerk.post('/sales-api/returns/', {
            'delivery_id': delivery.pk, 'lines': [{'delivery_line_id': delivery.lines.get().pk, 'quantity': '1'}]}, format='json')
        self.assertEqual(created.status_code, 201, created.content)
        self.assertEqual(clerk.post(f"/sales-api/returns/{created.json()['data']['id']}/post/").status_code, 403)


class DashboardTests(SalesCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        cache.clear()
        self.client.post('/user-api/auth/', {'email': 'admin@acme.test', 'password': PASSWORD}, format='json', HTTP_HOST='acme.localhost')

    def data(self):
        reply = self.client.get('/dashboard-data/')
        self.assertEqual(reply.status_code, 200, reply.content)
        return reply.json()['data']

    def test_figures_follow_the_documents(self):
        order = self.confirmed_order()                                 # 40 x 5 = 200 + 0 tax
        invoice = self.invoice(order, [D('40')])
        services.record_payment(invoice, self.admin, {'amount': D('50')})
        note = services.create_credit_note(self.org, self.admin, {
            'invoice_id': invoice.pk, 'lines': [{'invoice_line_id': invoice.lines.get().pk, 'quantity': D('10')}]})
        services.issue_credit_note(note, self.admin)                   # credit 50.00

        sales = self.data()['sections']['sales']
        self.assertEqual(D(str(sales['invoiced']['value'])), D('150'))          # net of the credit note
        self.assertEqual(D(str(sales['collected']['value'])), D('50'))
        self.assertEqual(D(str(sales['receivables']['value'])), D('100'))       # 200 - 50 credited - 50 paid
        self.assertEqual(len(sales['monthly']), 6)
        self.assertEqual(sales['top_customers'][0]['name'], 'Blue Corp')

    def test_overdue_invoices_and_low_stock_need_attention(self):
        invoice = self.invoice(self.confirmed_order(), [D('10')])
        SalesInvoice.objects.filter(pk=invoice.pk).update(due_date=timezone.localdate() - timedelta(days=3))
        Item.objects.filter(pk=self.bolt.pk).update(reorder_level=D('500'))
        data = self.data()
        texts = [row['text'] for row in data['attention']]
        self.assertTrue(any('overdue invoice' in t for t in texts), texts)
        self.assertTrue(any('reorder level' in t for t in texts), texts)
        self.assertEqual(data['attention'][0]['level'], 'danger')
        inventory = data['sections']['inventory']
        self.assertEqual(D(str(inventory['stock_value'])), D('100'))
        self.assertEqual(inventory['low_items'][0]['sku'], 'BOLT')

    def test_modules_that_are_off_have_no_section(self):
        set_module_enabled(self.org, 'sales', False)
        data = self.data()
        self.assertNotIn('sales', data['sections'])
        self.assertIn('inventory', data['sections'])

    def test_people_who_see_only_their_own_records_get_no_company_totals(self):
        role = save_role(self.org, self.admin, {'name': 'Seller', 'permissions': [
            {'code': 'sales.invoice.view', 'scope': 'own'}, {'code': 'sales.order.view', 'scope': 'own'}]})
        create_member(self.org, self.admin, {'email': 'seller@acme.test', 'password': PASSWORD, 'all_branches': True, 'role_ids': [role.pk]})
        self.invoice(self.confirmed_order(), [D('10')])
        cache.clear()
        seller = APIClient()
        seller.post('/user-api/auth/', {'email': 'seller@acme.test', 'password': PASSWORD}, format='json', HTTP_HOST='acme.localhost')
        data = seller.get('/dashboard-data/').json()['data']
        self.assertEqual(data['attention'], [])
        for section in data['sections'].values():
            self.assertIsNone(section)

    def test_signed_out_visitors_are_refused(self):
        self.assertEqual(APIClient().get('/dashboard-data/').status_code, 401)
