from datetime import timedelta
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from AccessControl.services import save_role
from Finance import services as books
from Inventory import services as stock
from Inventory.models import Item, StockBalance, Warehouse
from Organization.models import Branch
from Organization.services import create_organization, set_module_enabled
from Production import services
from Production.models import WorkOrder
from UserDetail.services import create_member
from utils.exceptions import ServiceError

PASSWORD = 'Str0ng-Pass-123!'
D = Decimal


class ProductionCase(TestCase):
    def setUp(self):
        cache.clear()
        self.org, self.admin = create_organization(name='Acme', slug='acme', admin_email='admin@acme.test', admin_password=PASSWORD,
                                                   module_keys=['inventory', 'production', 'finance'])
        hq = Branch.objects.get(organization=self.org, code='HO')
        self.stores = Warehouse.objects.create(organization=self.org, name='Stores', code='ST', branch=hq)
        self.floor = Warehouse.objects.create(organization=self.org, name='Finished goods', code='FG', branch=hq)
        self.steel = Item.objects.create(organization=self.org, sku='STEEL', name='Steel sheet', unit='kg')
        self.paint = Item.objects.create(organization=self.org, sku='PAINT', name='Paint', unit='l', track_batches=True)
        self.widget = Item.objects.create(organization=self.org, sku='WIDGET', name='Widget', unit='pcs')
        self.receive(self.steel, '100', '2')
        self.receive(self.paint, '10', '5', batch='P-1')
        self.bom = services.create_bom(self.org, self.admin, {
            'name': 'Widget', 'item_id': self.widget.pk, 'output_quantity': D('1'),
            'lines': [{'item_id': self.steel.pk, 'quantity': D('2'), 'scrap_percent': D('10')},
                      {'item_id': self.paint.pk, 'quantity': D('0.1')}]})

    def receive(self, item, quantity, cost, batch=''):
        stock.create_and_post_entry(self.org, self.admin, {
            'entry_type': 'inward', 'to_warehouse_id': self.stores.pk,
            'lines': [{'item_id': item.pk, 'quantity': D(quantity), 'unit_cost': D(cost), 'batch_number': batch}]})

    def on_hand(self, item, warehouse):
        balance = StockBalance.objects.filter(item=item, warehouse=warehouse).first()
        return balance.quantity if balance else D('0')

    def order(self, quantity='10', **extra):
        return services.create_work_order(self.org, self.admin, {
            'bom_id': self.bom.pk, 'quantity': D(quantity), 'source_warehouse_id': self.stores.pk,
            'target_warehouse_id': self.floor.pk, **extra})

    def running(self, quantity='10'):
        work_order = services.release_work_order(self.order(quantity), self.admin)
        paint = work_order.lines.get(item=self.paint)
        return services.issue_materials(work_order, self.admin, {'lines': [
            {'line_id': l.pk, 'quantity': l.outstanding, 'batch_number': 'P-1' if l.item_id == self.paint.pk else ''}
            for l in work_order.lines.all()]})


class BomTests(ProductionCase):
    def test_materials_scale_with_quantity_and_scrap(self):
        wanted = {item.sku: qty for item, qty in services.required_materials(self.bom, D('10'))}
        self.assertEqual(wanted, {'STEEL': D('22.000'), 'PAINT': D('1.000')})
        half = BillOfMaterialsHelper.bom_for_batch(self)
        self.assertEqual({i.sku: q for i, q in services.required_materials(half, D('5'))}, {'STEEL': D('5.500'), 'PAINT': D('0.250')})

    def test_bad_recipes_are_refused(self):
        with self.assertRaises(ServiceError):
            services.create_bom(self.org, self.admin, {'item_id': self.widget.pk, 'lines': [{'item_id': self.widget.pk, 'quantity': D('1')}]})
        with self.assertRaises(ServiceError):
            services.create_bom(self.org, self.admin, {'item_id': self.widget.pk, 'lines': [
                {'item_id': self.steel.pk, 'quantity': D('1')}, {'item_id': self.steel.pk, 'quantity': D('2')}]})
        with self.assertRaises(ServiceError):
            services.create_bom(self.org, self.admin, {'item_id': self.widget.pk, 'lines': []})
        with self.assertRaises(ServiceError):
            services.create_bom(self.org, self.admin, {'item_id': self.widget.pk, 'lines': [{'item_id': self.steel.pk, 'quantity': D('0')}]})

    def test_what_a_bom_makes_is_locked_once_it_has_work_orders(self):
        self.order()
        with self.assertRaises(ServiceError):
            services.update_bom(self.bom, self.admin, {'item_id': self.steel.pk})
        services.update_bom(self.bom, self.admin, {'notes': 'Revised'})

    def test_production_needs_inventory(self):
        other, user = create_organization(name='NoInv', slug='noinv', admin_email='a@noinv.test', admin_password=PASSWORD, module_keys=[])
        with self.assertRaises(ServiceError):
            set_module_enabled(other, 'production', True)


class BillOfMaterialsHelper:
    @staticmethod
    def bom_for_batch(case):
        return services.create_bom(case.org, case.admin, {
            'name': 'Widget x2', 'item_id': case.widget.pk, 'output_quantity': D('2'),
            'lines': [{'item_id': case.steel.pk, 'quantity': D('2'), 'scrap_percent': D('10')}, {'item_id': case.paint.pk, 'quantity': D('0.1')}]})


class WorkOrderTests(ProductionCase):
    def test_lines_follow_the_recipe_and_can_be_recalculated_while_draft(self):
        work_order = self.order('10')
        self.assertEqual({l.item.sku: l.required_quantity for l in work_order.lines.all()}, {'STEEL': D('22.000'), 'PAINT': D('1.000')})
        services.update_work_order(work_order, self.admin, {'quantity': D('20')})
        self.assertEqual(work_order.lines.get(item=self.steel).required_quantity, D('44.000'))
        services.release_work_order(work_order, self.admin)
        with self.assertRaises(ServiceError):
            services.update_work_order(work_order, self.admin, {'quantity': D('5')})

    def test_issuing_takes_stock_out_and_records_cost(self):
        work_order = self.running('10')
        self.assertEqual((work_order.status, work_order.material_cost), (WorkOrder.IN_PROGRESS, D('49.0000')))       # 22 kg x 2 + 1 l x 5
        self.assertEqual((self.on_hand(self.steel, self.stores), self.on_hand(self.paint, self.stores)), (D('78'), D('9')))
        with self.assertRaises(ServiceError):
            services.issue_materials(work_order, self.admin, {})                                                       # nothing left to issue

    def test_partial_issues_and_over_issue(self):
        work_order = services.release_work_order(self.order('10'), self.admin)
        steel = work_order.lines.get(item=self.steel)
        services.issue_materials(work_order, self.admin, {'lines': [{'line_id': steel.pk, 'quantity': D('10')}]})
        with self.assertRaises(ServiceError):
            services.issue_materials(work_order, self.admin, {'lines': [{'line_id': steel.pk, 'quantity': D('12.001')}]})
        services.issue_materials(work_order, self.admin, {'lines': [{'line_id': steel.pk, 'quantity': D('12')}]})
        steel.refresh_from_db()
        self.assertEqual(steel.issued_quantity, D('22.000'))

    def test_batch_items_need_a_batch_and_unreleased_orders_cannot_issue(self):
        draft = self.order()
        with self.assertRaises(ServiceError):
            services.issue_materials(draft, self.admin, {})
        released = services.release_work_order(draft, self.admin)
        with self.assertRaises(ServiceError):
            services.issue_materials(released, self.admin, {})                                                         # paint has no batch

    def test_output_is_costed_from_the_materials_issued(self):
        work_order = self.running('10')
        services.record_output(work_order, self.admin, {'quantity': D('6')})
        work_order.refresh_from_db()
        self.assertEqual(self.on_hand(self.widget, self.floor), D('6'))
        balance = StockBalance.objects.get(item=self.widget, warehouse=self.floor)
        self.assertEqual(balance.avg_cost, D('4.9000'))                                                                # 49 / 10
        services.record_output(work_order, self.admin, {'quantity': D('4')})
        work_order.refresh_from_db()
        self.assertEqual((work_order.produced_quantity, work_order.absorbed_cost), (D('10.000'), D('49.0000')))
        with self.assertRaises(ServiceError):
            services.record_output(work_order, self.admin, {'quantity': D('1')})                                       # all 10 are made

    def test_output_is_limited_by_the_materials_issued(self):
        work_order = services.release_work_order(self.order('10'), self.admin)
        for line in work_order.lines.all():
            half = line.required_quantity / 2
            services.issue_materials(work_order, self.admin, {'lines': [
                {'line_id': line.pk, 'quantity': half, 'batch_number': 'P-1' if line.item_id == self.paint.pk else ''}]})
        with self.assertRaises(ServiceError):
            services.record_output(work_order, self.admin, {'quantity': D('6')})
        services.record_output(work_order, self.admin, {'quantity': D('5')})
        self.assertEqual(StockBalance.objects.get(item=self.widget, warehouse=self.floor).avg_cost, D('4.9000'))

    def test_scrap_is_written_off_on_completion_and_the_books_balance(self):
        work_order = self.running('10')
        services.record_output(work_order, self.admin, {'quantity': D('8'), 'scrap': D('2')})
        self.assertEqual(books.account_balance(self.org, '1210'), D('49') - D('39.2'))                                  # WIP keeps the scrap cost
        with self.assertRaises(ServiceError):
            services.complete_work_order(self.order('1'), self.admin)
        services.complete_work_order(work_order, self.admin)
        work_order.refresh_from_db()
        self.assertEqual(work_order.status, WorkOrder.COMPLETED)
        self.assertEqual((books.account_balance(self.org, '1210'), books.account_balance(self.org, '5000')), (D('0'), D('9.8')))
        trial = books.trial_balance(self.org)
        self.assertEqual(trial['total_debit'], trial['total_credit'])

    def test_completion_needs_output(self):
        with self.assertRaises(ServiceError):
            services.complete_work_order(self.running('2'), self.admin)

    def test_cancelling_only_before_anything_happens(self):
        draft = self.order()
        services.cancel_work_order(draft, self.admin)
        started = self.running('2')
        with self.assertRaises(ServiceError):
            services.cancel_work_order(started, self.admin)

    def test_inventory_values_flow_to_the_books(self):
        work_order = self.running('10')
        self.assertEqual((books.account_balance(self.org, '1210'), books.account_balance(self.org, '1200')), (D('49'), D('-49')))
        services.record_output(work_order, self.admin, {'quantity': D('10')})
        self.assertEqual((books.account_balance(self.org, '1210'), books.account_balance(self.org, '1200')), (D('0'), D('0')))

    def test_warehouses_must_belong_to_the_organization(self):
        other, other_admin = create_organization(name='Globex', slug='globex', admin_email='a@globex.test', admin_password=PASSWORD,
                                                 module_keys=['inventory', 'production'])
        foreign = Warehouse.objects.create(organization=other, name='Foreign', code='X')
        with self.assertRaises(ServiceError):
            services.create_work_order(self.org, self.admin, {'bom_id': self.bom.pk, 'quantity': D('1'), 'source_warehouse_id': foreign.pk})


class ReportAndApiTests(ProductionCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.login('admin@acme.test')

    def login(self, email, client=None):
        cache.clear()
        reply = (client or self.client).post('/user-api/auth/', {'email': email, 'password': PASSWORD}, format='json', HTTP_HOST='acme.localhost')
        self.assertEqual(reply.status_code, 200, reply.content)

    def test_material_requirements_show_shortages(self):
        services.release_work_order(self.order('60'), self.admin)                                                         # needs 132 kg of steel, 100 on hand
        rows = {r['sku']: r for r in services.material_requirements(self.org)}
        self.assertEqual((rows['STEEL']['needed'], rows['STEEL']['short']), (D('132.000'), D('32.000')))
        self.assertEqual(rows['PAINT']['short'], D('0'))
        reply = self.client.get('/production-api/reports/material-requirements/?short=true').json()['data']['results']
        self.assertEqual([r['sku'] for r in reply], ['STEEL'])

    def test_work_order_flow_through_the_api(self):
        bom = self.client.post('/production-api/boms/', {'name': 'Gadget', 'item_id': self.widget.pk, 'output_quantity': '1',
                                                         'lines': [{'item_id': self.steel.pk, 'quantity': '1.5'}]}, format='json')
        self.assertEqual(bom.status_code, 201, bom.content)
        self.assertEqual(bom.json()['data']['code'], 'BOM-00002')
        created = self.client.post('/production-api/work-orders/', {'bom_id': bom.json()['data']['id'], 'quantity': '4',
                                                                    'source_warehouse_id': self.stores.pk, 'target_warehouse_id': self.floor.pk}, format='json')
        self.assertEqual(created.status_code, 201, created.content)
        order_id = created.json()['data']['id']
        self.assertEqual(self.client.post(f'/production-api/work-orders/{order_id}/release/').status_code, 200)
        issued = self.client.post(f'/production-api/work-orders/{order_id}/issue/', {}, format='json')
        self.assertEqual(issued.status_code, 200, issued.content)
        self.assertEqual(issued.json()['data']['lines'][0]['on_hand'], 94.0)
        made = self.client.post(f'/production-api/work-orders/{order_id}/output/', {'quantity': '4'}, format='json')
        self.assertEqual(made.status_code, 200, made.content)
        done = self.client.post(f'/production-api/work-orders/{order_id}/complete/')
        self.assertEqual((done.status_code, done.json()['data']['status']), (200, 'completed'))
        self.assertEqual(len(done.json()['data']['events']), 3)

    def test_each_step_needs_its_own_permission(self):
        role = save_role(self.org, self.admin, {'name': 'Planner', 'permissions': [
            {'code': 'production.workorder.view'}, {'code': 'production.workorder.manage'}, {'code': 'production.bom.view'}]})
        create_member(self.org, self.admin, {'email': 'planner@acme.test', 'password': PASSWORD, 'all_branches': True, 'role_ids': [role.pk]})
        planner = APIClient()
        self.login('planner@acme.test', planner)
        created = planner.post('/production-api/work-orders/', {'bom_id': self.bom.pk, 'quantity': '1', 'source_warehouse_id': self.stores.pk}, format='json')
        self.assertEqual(created.status_code, 201, created.content)
        order_id = created.json()['data']['id']
        self.assertEqual(planner.post(f'/production-api/work-orders/{order_id}/release/').status_code, 403)
        self.assertEqual(planner.get('/production-api/reports/material-requirements/').status_code, 403)
        self.assertEqual(planner.post('/production-api/boms/', {'item_id': self.widget.pk, 'lines': [{'item_id': self.steel.pk, 'quantity': '1'}]}, format='json').status_code, 403)

    def test_other_organizations_documents_are_invisible(self):
        other, other_admin = create_organization(name='Globex', slug='globex', admin_email='a@globex.test', admin_password=PASSWORD,
                                                 module_keys=['inventory', 'production'])
        item = Item.objects.create(organization=other, sku='A', name='A')
        material = Item.objects.create(organization=other, sku='B', name='B')
        warehouse = Warehouse.objects.create(organization=other, name='W', code='W')
        bom = services.create_bom(other, other_admin, {'item_id': item.pk, 'lines': [{'item_id': material.pk, 'quantity': D('1')}]})
        order = services.create_work_order(other, other_admin, {'bom_id': bom.pk, 'quantity': D('1'), 'source_warehouse_id': warehouse.pk})
        self.assertEqual(self.client.get(f'/production-api/work-orders/{order.pk}/').status_code, 404)
        self.assertEqual(self.client.get(f'/production-api/boms/{bom.pk}/').status_code, 404)
        self.assertEqual(self.client.post(f'/production-api/work-orders/{order.pk}/release/').status_code, 404)

    def test_module_off_blocks_the_api(self):
        set_module_enabled(self.org, 'production', False)
        self.assertEqual(self.client.get('/production-api/boms/').status_code, 403)


class DashboardIntegrationTests(ProductionCase):
    def test_new_modules_appear_on_the_dashboard(self):
        set_module_enabled(self.org, 'hr', True)
        work_order = self.running('10')
        services.record_output(work_order, self.admin, {'quantity': D('4')})
        client = APIClient()
        cache.clear()
        client.post('/user-api/auth/', {'email': 'admin@acme.test', 'password': PASSWORD}, format='json', HTTP_HOST='acme.localhost')
        data = client.get('/dashboard-data/').json()['data']['sections']
        self.assertEqual(data['production']['in_progress'], 1)
        self.assertEqual(data['production']['recent'][0]['number'], work_order.number)
        self.assertEqual(D(str(data['finance']['cash'])), D('0'))
        self.assertEqual(len(data['finance']['monthly']), 6)
        self.assertEqual(data['hr']['headcount'], 0)


class FormShapeTests(ProductionCase):
    def test_blank_optional_quantities_are_accepted(self):
        client = APIClient()
        cache.clear()
        client.post('/user-api/auth/', {'email': 'admin@acme.test', 'password': PASSWORD}, format='json', HTTP_HOST='acme.localhost')
        order = self.running('4')
        reply = client.post(f'/production-api/work-orders/{order.pk}/output/', {'quantity': '4', 'scrap': None, 'batch_number': '', 'expiry_date': None}, format='json')
        self.assertEqual(reply.status_code, 200, reply.content)
