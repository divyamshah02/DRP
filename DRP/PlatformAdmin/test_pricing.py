from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from Organization.services import create_organization
from UserDetail.models import User

from . import pricing
from .models import PriceBundle, PriceItem

PASSWORD = 'Str0ng-Pass-123!'
URL = '/platform-api/pricing/'


class PricingTests(TestCase):
    def setUp(self):
        cache.clear()
        self.platform = User.objects.create_superuser(email='root@drp.test', password=PASSWORD)
        self.org, self.org_admin = create_organization(name='Acme', slug='acme', admin_email='admin@acme.test', admin_password=PASSWORD, module_keys=['inventory'])
        self.client = APIClient()

    def login(self, email, host='localhost'):
        cache.clear()
        response = self.client.post('/user-api/auth/', {'email': email, 'password': PASSWORD}, format='json', HTTP_HOST=host)
        self.assertEqual(response.status_code, 200, response.content)

    def payload(self, **changes):
        data = pricing.catalogue()
        body = {
            'settings': data['settings'],
            'items': [{'key': i['key'], 'price': i['price'], 'description': i['description']} for i in data['items']],
            'bundles': [{'id': b['id'], 'name': b['name'], 'tag': b['tag'], 'price': b['price'], 'includes': b['includes'], 'highlight': b['highlight']} for b in data['bundles']],
        }
        body.update(changes)
        return body

    def test_the_first_read_fills_the_list_from_the_catalogue(self):
        self.login('root@drp.test')
        data = self.client.get(URL).json()['data']
        prices = {i['key']: i['price'] for i in data['items']}
        self.assertEqual(prices['core'], 7499)
        self.assertEqual(prices['production'], 34999)
        self.assertEqual([b['price'] for b in data['bundles']], [61999, 94999, 128999])
        self.assertEqual((data['settings']['gst_percent'], data['settings']['amc_minimum'], data['settings']['shared_hosting_monthly']), (18, 6000, 1200))
        self.assertEqual(PriceItem.objects.count(), 7)

    def test_only_a_platform_administrator_can_read_or_change_prices(self):
        self.assertEqual(self.client.get(URL).status_code, 401)
        self.login('admin@acme.test', host='acme.localhost')
        self.assertEqual(self.client.get(URL).status_code, 403)
        self.assertEqual(self.client.post(URL, self.payload(), format='json').status_code, 403)

    def test_saving_changes_prices_bundles_and_terms(self):
        self.login('root@drp.test')
        body = self.payload()
        body['items'][1]['price'] = 19999
        body['settings']['amc_percent'] = 20
        body['bundles'][0]['price'] = 59999
        body['bundles'].append({'id': None, 'name': 'Trade desk', 'tag': 'New', 'price': 40000, 'includes': ['core', 'sales', 'finance'], 'highlight': False})
        data = self.client.post(URL, body, format='json').json()['data']
        self.assertEqual({i['key']: i['price'] for i in data['items']}['procurement'], 19999)
        self.assertEqual(data['settings']['amc_percent'], 20)
        self.assertEqual([b['name'] for b in data['bundles']][-1], 'Trade desk')
        self.assertEqual(data['bundles'][0]['price'], 59999)
        self.assertEqual(data['bundles'][-1]['separate_price'], 7499 + 17999 + 24999)

    def test_a_bundle_left_out_of_the_save_is_removed(self):
        self.login('root@drp.test')
        body = self.payload()
        body['bundles'] = body['bundles'][:1]
        self.client.post(URL, body, format='json')
        self.assertEqual(PriceBundle.objects.count(), 1)

    def test_bundles_need_core_and_the_modules_a_module_depends_on(self):
        self.login('root@drp.test')
        body = self.payload()
        body['bundles'][0]['includes'] = ['procurement', 'sales']
        self.assertIn('Core', self.client.post(URL, body, format='json').json()['error'])
        body = self.payload()
        body['bundles'][0]['includes'] = ['core', 'production']
        self.assertIn('Inventory', self.client.post(URL, body, format='json').json()['error'])

    def test_bad_numbers_and_duplicate_names_are_refused(self):
        self.login('root@drp.test')
        body = self.payload()
        body['items'][0]['price'] = -5
        self.assertFalse(self.client.post(URL, body, format='json').json()['success'])
        body = self.payload()
        body['bundles'][1]['name'] = body['bundles'][0]['name']
        self.assertIn('Two bundles', self.client.post(URL, body, format='json').json()['error'])
        body = self.payload()
        body['settings']['gst_percent'] = 150
        self.assertFalse(self.client.post(URL, body, format='json').json()['success'])
