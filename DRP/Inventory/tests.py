from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from AccessControl.models import Membership
from AccessControl.services import save_role
from Inventory.models import Batch, BatchBalance, Item, StockBalance, StockEntry, StockMovement, Warehouse
from Inventory.services import (
    cancel_entry, create_and_post_entry, create_entry, find_balance_differences, post_entry, update_entry,
)
from Organization.models import Branch, ModuleSetting
from Organization.numbering import next_number
from Organization.services import create_organization
from UserDetail.services import create_member
from utils.exceptions import ServiceError

PASSWORD = 'Str0ng-Pass-123!'
D = Decimal


def make_org(slug, modules=('inventory',)):
    return create_organization(name=slug.title(), slug=slug, admin_email=f'admin@{slug}.test',
                               admin_password=PASSWORD, module_keys=modules)


class StockTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.org, self.admin = make_org('acme')
        self.hq = Branch.objects.get(organization=self.org, code='HO')
        self.main = Warehouse.objects.create(organization=self.org, name='Main', code='MAIN', branch=self.hq)
        self.spare = Warehouse.objects.create(organization=self.org, name='Spare', code='SPARE', branch=self.hq)
        self.bolt = Item.objects.create(organization=self.org, sku='BOLT', name='Bolt', unit='pcs')
        self.resin = Item.objects.create(organization=self.org, sku='RESIN', name='Resin', unit='kg', track_batches=True)

    def entry(self, entry_type, lines, **extra):
        data = {'entry_type': entry_type, 'lines': lines, **extra}
        return create_entry(self.org, self.admin, data)

    def inward(self, item, quantity, cost, warehouse=None, **line):
        entry = self.entry('inward', [{'item_id': item.pk, 'quantity': D(quantity), 'unit_cost': D(cost), **line}],
                           to_warehouse_id=(warehouse or self.main).pk)
        return post_entry(entry, self.admin)

    def outward(self, item, quantity, warehouse=None, **line):
        entry = self.entry('outward', [{'item_id': item.pk, 'quantity': D(quantity), **line}],
                           from_warehouse_id=(warehouse or self.main).pk)
        return post_entry(entry, self.admin)

    def balance(self, item, warehouse=None):
        return StockBalance.objects.get(item=item, warehouse=warehouse or self.main)


class PostingTests(StockTestCase):
    def test_draft_does_not_change_stock(self):
        self.entry('inward', [{'item_id': self.bolt.pk, 'quantity': D('5'), 'unit_cost': D('2')}],
                   to_warehouse_id=self.main.pk)
        self.assertFalse(StockBalance.objects.exists())
        self.assertFalse(StockMovement.objects.exists())

    def test_weighted_average_cost(self):
        self.inward(self.bolt, '10', '2.00')
        self.inward(self.bolt, '10', '4.00')
        balance = self.balance(self.bolt)
        self.assertEqual(balance.quantity, D('20'))
        self.assertEqual(balance.avg_cost, D('3'))

    def test_outward_uses_average_cost_and_cannot_go_negative(self):
        self.inward(self.bolt, '10', '3.00')
        self.outward(self.bolt, '4')
        movement = StockMovement.objects.get(movement_type='outward')
        self.assertEqual(movement.quantity, D('-4'))
        self.assertEqual(movement.unit_cost, D('3'))
        self.assertEqual(self.balance(self.bolt).quantity, D('6'))
        with self.assertRaises(ServiceError):
            self.outward(self.bolt, '7')
        self.assertEqual(self.balance(self.bolt).quantity, D('6'))

    def test_negative_stock_when_organization_allows_it(self):
        ModuleSetting.objects.create(organization=self.org, module_key='inventory',
                                     key='allow_negative_stock', value=True)
        self.outward(self.bolt, '3')
        self.assertEqual(self.balance(self.bolt).quantity, D('-3'))

    def test_posting_twice_is_refused(self):
        entry = self.inward(self.bolt, '5', '1')
        with self.assertRaises(ServiceError):
            post_entry(entry, self.admin)
        self.assertEqual(self.balance(self.bolt).quantity, D('5'))

    def test_transfer_moves_stock_and_cost(self):
        self.inward(self.bolt, '10', '5.00')
        transfer = self.entry('transfer', [{'item_id': self.bolt.pk, 'quantity': D('4')}],
                              from_warehouse_id=self.main.pk, to_warehouse_id=self.spare.pk)
        post_entry(transfer, self.admin)
        self.assertEqual(self.balance(self.bolt, self.main).quantity, D('6'))
        self.assertEqual(self.balance(self.bolt, self.spare).quantity, D('4'))
        self.assertEqual(self.balance(self.bolt, self.spare).avg_cost, D('5'))

    def test_transfer_to_same_warehouse_is_refused(self):
        with self.assertRaises(ServiceError):
            self.entry('transfer', [{'item_id': self.bolt.pk, 'quantity': D('1')}],
                       from_warehouse_id=self.main.pk, to_warehouse_id=self.main.pk)

    def test_adjustment_up_and_down(self):
        self.inward(self.bolt, '10', '2.00')
        down = self.entry('adjustment', [{'item_id': self.bolt.pk, 'quantity': D('-3')}], to_warehouse_id=self.main.pk)
        post_entry(down, self.admin)
        up = self.entry('adjustment', [{'item_id': self.bolt.pk, 'quantity': D('1')}], to_warehouse_id=self.main.pk)
        post_entry(up, self.admin)
        balance = self.balance(self.bolt)
        self.assertEqual(balance.quantity, D('8'))
        self.assertEqual(balance.avg_cost, D('2'))

    def test_zero_and_negative_quantities_are_refused(self):
        for quantity in ('0', '-1'):
            with self.assertRaises(ServiceError):
                self.entry('inward', [{'item_id': self.bolt.pk, 'quantity': D(quantity)}], to_warehouse_id=self.main.pk)
        with self.assertRaises(ServiceError):
            self.entry('adjustment', [{'item_id': self.bolt.pk, 'quantity': D('0')}], to_warehouse_id=self.main.pk)

    def test_ledger_always_matches_balances(self):
        self.inward(self.bolt, '10', '2.00')
        self.inward(self.bolt, '5', '3.50')
        self.outward(self.bolt, '7')
        transfer = self.entry('transfer', [{'item_id': self.bolt.pk, 'quantity': D('2')}],
                              from_warehouse_id=self.main.pk, to_warehouse_id=self.spare.pk)
        post_entry(transfer, self.admin)
        cancel_entry(transfer, self.admin)
        self.assertEqual(find_balance_differences(self.org), [])


class BatchTests(StockTestCase):
    def test_batch_number_is_required_and_tracked(self):
        with self.assertRaises(ServiceError):
            self.entry('inward', [{'item_id': self.resin.pk, 'quantity': D('5')}], to_warehouse_id=self.main.pk)
        self.inward(self.resin, '10', '1.00', batch_number='B1')
        self.inward(self.resin, '5', '1.00', batch_number='B2')
        self.assertEqual(Batch.objects.count(), 2)
        self.assertEqual(BatchBalance.objects.get(batch__batch_number='B1').quantity, D('10'))

    def test_outward_needs_an_existing_batch_with_enough_stock(self):
        self.inward(self.resin, '10', '1.00', batch_number='B1')
        with self.assertRaises(ServiceError):
            self.outward(self.resin, '1', batch_number='NOPE')
        with self.assertRaises(ServiceError):
            self.outward(self.resin, '11', batch_number='B1')
        self.outward(self.resin, '4', batch_number='B1')
        self.assertEqual(BatchBalance.objects.get(batch__batch_number='B1').quantity, D('6'))

    def test_batch_is_ignored_for_items_that_do_not_track_batches(self):
        self.inward(self.bolt, '3', '1.00', batch_number='IGNORED')
        self.assertFalse(Batch.objects.exists())


class CancelTests(StockTestCase):
    def test_cancelling_a_draft_has_no_stock_effect(self):
        entry = self.entry('inward', [{'item_id': self.bolt.pk, 'quantity': D('5')}], to_warehouse_id=self.main.pk)
        cancel_entry(entry, self.admin)
        entry.refresh_from_db()
        self.assertEqual(entry.status, StockEntry.CANCELLED)
        self.assertFalse(StockMovement.objects.exists())

    def test_cancelling_a_posted_entry_reverses_it(self):
        entry = self.inward(self.bolt, '10', '2.00')
        cancel_entry(entry, self.admin)
        self.assertEqual(self.balance(self.bolt).quantity, D('0'))
        self.assertEqual(StockMovement.objects.filter(reversal_of__isnull=False).count(), 1)
        with self.assertRaises(ServiceError):
            cancel_entry(entry, self.admin)

    def test_cannot_cancel_when_the_stock_was_already_used(self):
        entry = self.inward(self.bolt, '10', '2.00')
        self.outward(self.bolt, '8')
        with self.assertRaises(ServiceError):
            cancel_entry(entry, self.admin)
        entry.refresh_from_db()
        self.assertEqual(entry.status, StockEntry.POSTED)
        self.assertEqual(self.balance(self.bolt).quantity, D('2'))

    def test_only_drafts_can_be_edited(self):
        entry = self.entry('inward', [{'item_id': self.bolt.pk, 'quantity': D('5')}], to_warehouse_id=self.main.pk)
        update_entry(entry, self.admin, {'lines': [{'item_id': self.bolt.pk, 'quantity': D('7')}]})
        self.assertEqual(entry.lines.get().quantity, D('7'))
        post_entry(entry, self.admin)
        with self.assertRaises(ServiceError):
            update_entry(entry, self.admin, {'remarks': 'late change'})


class NumberingTests(StockTestCase):
    def test_numbers_are_sequential_per_type_and_organization(self):
        first = self.entry('inward', [{'item_id': self.bolt.pk, 'quantity': D('1')}], to_warehouse_id=self.main.pk)
        second = self.entry('inward', [{'item_id': self.bolt.pk, 'quantity': D('1')}], to_warehouse_id=self.main.pk)
        out = self.entry('outward', [{'item_id': self.bolt.pk, 'quantity': D('1')}], from_warehouse_id=self.main.pk)
        self.assertTrue(first.number.startswith('IN-') and first.number.endswith('-00001'))
        self.assertTrue(second.number.endswith('-00002'))
        self.assertTrue(out.number.startswith('OUT-') and out.number.endswith('-00001'))

        other, _ = make_org('globex')
        self.assertTrue(next_number(other, 'inventory.inward', 'IN').endswith('-00001'))


class IsolationAndAccessTests(StockTestCase):
    def setUp(self):
        super().setUp()
        self.other, self.other_admin = make_org('globex')
        self.other_item = Item.objects.create(organization=self.other, sku='X', name='Other item')
        self.other_wh = Warehouse.objects.create(organization=self.other, name='Other', code='O1')
        self.client = APIClient()

    def login(self, email, host='acme.localhost'):
        cache.clear()
        response = self.client.post('/user-api/auth/', {'email': email, 'password': PASSWORD}, format='json', HTTP_HOST=host)
        self.assertEqual(response.status_code, 200, response.content)

    def test_other_organizations_records_are_invisible(self):
        self.login('admin@acme.test')
        self.assertEqual(self.client.get(f'/inventory-api/items/{self.other_item.pk}/').status_code, 404)
        skus = [row['sku'] for row in self.client.get('/inventory-api/items/').json()['data']['results']]
        self.assertEqual(sorted(skus), ['BOLT', 'RESIN'])

        response = self.client.post('/inventory-api/entries/', {
            'entry_type': 'inward', 'to_warehouse_id': self.other_wh.pk,
            'lines': [{'item_id': self.bolt.pk, 'quantity': '1'}]}, format='json')
        self.assertEqual(response.status_code, 404)
        response = self.client.post('/inventory-api/entries/', {
            'entry_type': 'inward', 'to_warehouse_id': self.main.pk,
            'lines': [{'item_id': self.other_item.pk, 'quantity': '1'}]}, format='json')
        self.assertEqual(response.status_code, 404)

    def test_full_flow_through_the_api(self):
        self.login('admin@acme.test')
        created = self.client.post('/inventory-api/entries/', {
            'entry_type': 'inward', 'to_warehouse_id': self.main.pk, 'reference': 'PO-1',
            'lines': [{'item_id': self.bolt.pk, 'quantity': '12.5', 'unit_cost': '4'}]}, format='json')
        self.assertEqual(created.status_code, 201, created.content)
        entry_id = created.json()['data']['id']

        posted = self.client.post(f'/inventory-api/entries/{entry_id}/post/')
        self.assertEqual(posted.status_code, 200, posted.content)
        self.assertEqual(posted.json()['data']['status'], 'posted')

        summary = self.client.get('/inventory-api/stock/').json()['data']['results']
        bolt = next(r for r in summary if r['sku'] == 'BOLT')
        self.assertEqual(D(bolt['quantity']), D('12.5'))
        self.assertEqual(D(bolt['value']), D('50'))

        ledger = self.client.get('/inventory-api/ledger/').json()['data']
        self.assertEqual(ledger['count'], 1)
        self.assertEqual(self.client.post(f'/inventory-api/entries/{entry_id}/cancel/').status_code, 200)

    def test_posting_needs_its_own_permission(self):
        role = save_role(self.org, self.admin, {'name': 'Stock clerk', 'permissions': [
            {'code': 'inventory.entry.view'}, {'code': 'inventory.entry.manage'}, {'code': 'inventory.item.view'}]})
        create_member(self.org, self.admin, {'email': 'clerk@acme.test', 'password': PASSWORD,
                                             'all_branches': True, 'role_ids': [role.pk]})
        self.login('clerk@acme.test')
        created = self.client.post('/inventory-api/entries/', {
            'entry_type': 'inward', 'to_warehouse_id': self.main.pk,
            'lines': [{'item_id': self.bolt.pk, 'quantity': '1'}]}, format='json')
        self.assertEqual(created.status_code, 201, created.content)
        entry_id = created.json()['data']['id']
        self.assertEqual(self.client.post(f'/inventory-api/entries/{entry_id}/post/').status_code, 403)
        self.assertEqual(self.client.get('/inventory-api/stock/').status_code, 403)

    def test_branch_limited_user_cannot_use_another_branchs_warehouse(self):
        plant = Branch.objects.create(organization=self.org, name='Plant', code='P1')
        far = Warehouse.objects.create(organization=self.org, name='Far', code='FAR', branch=plant)
        role = save_role(self.org, self.admin, {'name': 'Manager', 'permissions': [
            {'code': 'inventory.entry.view', 'scope': 'branch'}, {'code': 'inventory.entry.manage', 'scope': 'branch'},
            {'code': 'inventory.warehouse.view'}]})
        create_member(self.org, self.admin, {'email': 'plant@acme.test', 'password': PASSWORD,
                                             'branch_ids': [plant.pk], 'role_ids': [role.pk]})
        self.login('plant@acme.test')

        visible = [w['code'] for w in self.client.get('/inventory-api/warehouses/').json()['data']['results']]
        self.assertEqual(visible, ['FAR'])
        denied = self.client.post('/inventory-api/entries/', {
            'entry_type': 'inward', 'to_warehouse_id': self.main.pk,
            'lines': [{'item_id': self.bolt.pk, 'quantity': '1'}]}, format='json')
        self.assertEqual(denied.status_code, 403)
        allowed = self.client.post('/inventory-api/entries/', {
            'entry_type': 'inward', 'to_warehouse_id': far.pk,
            'lines': [{'item_id': self.bolt.pk, 'quantity': '1'}]}, format='json')
        self.assertEqual(allowed.status_code, 201, allowed.content)

        # entries created by the head office are invisible to the plant manager
        hq_entry = self.entry('inward', [{'item_id': self.bolt.pk, 'quantity': D('1')}], to_warehouse_id=self.main.pk)
        self.assertEqual(self.client.get(f'/inventory-api/entries/{hq_entry.pk}/').status_code, 404)

    def test_module_switched_off_blocks_the_api(self):
        from Organization.services import set_module_enabled
        set_module_enabled(self.org, 'inventory', False)
        self.login('admin@acme.test')
        self.assertEqual(self.client.get('/inventory-api/items/').status_code, 403)
        set_module_enabled(self.org, 'inventory', True)
        self.assertEqual(self.client.get('/inventory-api/items/').status_code, 200)

    def test_item_sku_must_be_unique_and_batch_tracking_is_locked_after_use(self):
        self.login('admin@acme.test')
        clash = self.client.post('/inventory-api/items/', {'sku': 'bolt', 'name': 'Another bolt', 'unit': 'pcs'}, format='json')
        self.assertEqual(clash.status_code, 400)
        self.inward(self.bolt, '1', '1')
        locked = self.client.put(f'/inventory-api/items/{self.bolt.pk}/', {'track_batches': True}, format='json')
        self.assertEqual(locked.status_code, 400)
