from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from AccessControl.models import Membership
from Organization.models import Organization, Subscription
from Organization.services import create_organization
from UserDetail.models import User

PASSWORD = 'Str0ng-Pass-123!'
BASE = '/platform-api/organizations/'


class PlatformCase(TestCase):
    def setUp(self):
        cache.clear()
        self.platform = User.objects.create_superuser(email='root@drp.test', password=PASSWORD)
        self.org, self.org_admin = create_organization(
            name='Acme', slug='acme', admin_email='admin@acme.test', admin_password=PASSWORD, module_keys=['inventory'])
        self.client = APIClient()

    def login(self, email, host='localhost'):
        cache.clear()
        response = self.client.post('/user-api/auth/', {'email': email, 'password': PASSWORD}, format='json', HTTP_HOST=host)
        self.assertEqual(response.status_code, 200, response.content)

    def new_customer(self, **extra):
        body = {'name': 'Globex', 'slug': 'globex', 'admin_email': 'boss@globex.test', 'admin_first_name': 'Gina',
                'admin_password': PASSWORD, 'module_keys': ['inventory', 'procurement'], 'plan_name': 'Growth', **extra}
        return self.client.post(BASE, body, format='json')


class AccessTests(PlatformCase):
    def test_only_platform_administrators_may_use_the_console(self):
        urls = [BASE, f'{BASE}{self.org.pk}/', '/platform-api/summary/', '/platform-api/modules/']
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 401, url)
        self.login('admin@acme.test', host='acme.localhost')
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.assertEqual(self.new_customer().status_code, 403)
        self.assertFalse(Organization.objects.filter(slug='globex').exists())

    def test_platform_administrator_can_read(self):
        self.login('root@drp.test')
        listing = self.client.get(BASE).json()['data']
        self.assertEqual(listing['count'], 1)
        row = listing['results'][0]
        self.assertEqual((row['slug'], row['user_count'], row['subscription']['effective_status']), ('acme', 1, 'active'))
        self.assertEqual([m['key'] for m in row['modules']], ['inventory'])


class CreateCustomerTests(PlatformCase):
    def test_creates_a_working_customer(self):
        self.login('root@drp.test')
        response = self.new_customer(status='trial')
        self.assertEqual(response.status_code, 201, response.content)
        data = response.json()['data']
        self.assertEqual(data['subscription']['status'], 'trial')
        self.assertEqual(data['subscription']['trial_ends_on'], str(timezone.localdate() + timedelta(days=14)))
        enabled = [m['key'] for m in data['modules'] if m['enabled'] and not m['is_core']]
        self.assertEqual(sorted(enabled), ['inventory', 'procurement'])

        # The customer's own administrator can sign in and has full access.
        self.client.post('/user-api/logout/')
        self.login('boss@globex.test', host='globex.localhost')
        self.assertEqual(self.client.get('/inventory-api/items/').status_code, 200)

    def test_rejects_bad_input_without_creating_anything(self):
        self.login('root@drp.test')
        for body, fragment in [
            ({'slug': 'acme'}, 'slug'),
            ({'slug': 'Bad Slug!'}, 'slug'),
            ({'admin_email': 'admin@acme.test'}, 'already exists'),
            ({'admin_password': '12345'}, 'password'),
            ({'module_keys': ['nope']}, None),
        ]:
            response = self.new_customer(**body)
            if fragment is None:   # unknown modules are ignored, not fatal
                self.assertEqual(response.status_code, 201)
                continue
            self.assertEqual(response.status_code, 400, (body, response.content))
            self.assertIn(fragment, response.json()['error'].lower())
        self.assertEqual(Organization.objects.filter(slug='globex').count(), 1)  # only the last, valid one


class ManageCustomerTests(PlatformCase):
    def test_update_details_and_user_limit(self):
        self.login('root@drp.test')
        response = self.client.put(f'{BASE}{self.org.pk}/', {'name': 'Acme Inc', 'user_limit': 50}, format='json')
        self.assertEqual(response.status_code, 200, response.content)
        self.org.refresh_from_db()
        self.assertEqual((self.org.name, self.org.user_limit), ('Acme Inc', 50))
        low = self.client.put(f'{BASE}{self.org.pk}/', {'user_limit': 0}, format='json')
        self.assertEqual(low.status_code, 400)
        slug = self.client.put(f'{BASE}{self.org.pk}/', {'slug': 'changed'}, format='json')
        self.assertEqual(slug.status_code, 200)
        self.org.refresh_from_db()
        self.assertEqual(self.org.slug, 'acme')  # the subdomain never changes here

    def test_suspending_blocks_sign_in_and_expiry_makes_read_only(self):
        self.login('root@drp.test')
        self.client.put(f'{BASE}{self.org.pk}/subscription/', {'status': 'suspended'}, format='json')
        self.client.post('/user-api/logout/')
        blocked = self.client.post('/user-api/auth/', {'email': 'admin@acme.test', 'password': PASSWORD},
                                   format='json', HTTP_HOST='acme.localhost')
        self.assertNotEqual(blocked.status_code, 200)

        self.login('root@drp.test')
        yesterday = timezone.localdate() - timedelta(days=1)
        update = self.client.put(f'{BASE}{self.org.pk}/subscription/', {'status': 'active', 'start_date': str(yesterday - timedelta(days=30)), 'end_date': str(yesterday)}, format='json')
        self.assertEqual(update.status_code, 200, update.content)
        row = self.client.get(f'{BASE}{self.org.pk}/').json()['data']['subscription']
        self.assertEqual((row['status'], row['effective_status'], row['access_level']), ('active', 'expired', 'read_only'))
        expired = self.client.get(f'{BASE}?status=expired').json()['data']
        self.assertEqual(expired['count'], 1)
        self.assertEqual(self.client.get(f'{BASE}?status=active').json()['data']['count'], 0)

    def test_subscription_rules(self):
        self.login('root@drp.test')
        start = timezone.localdate()
        bad = self.client.put(f'{BASE}{self.org.pk}/subscription/', {'start_date': str(start), 'end_date': str(start - timedelta(days=3))}, format='json')
        self.assertEqual(bad.status_code, 400)
        unknown = self.client.put(f'{BASE}{self.org.pk}/subscription/', {'status': 'free'}, format='json')
        self.assertEqual(unknown.status_code, 400)
        self.client.put(f'{BASE}{self.org.pk}/subscription/', {'end_date': str(start + timedelta(days=30))}, format='json')
        self.client.put(f'{BASE}{self.org.pk}/subscription/', {'end_date': str(start + timedelta(days=60))}, format='json')
        self.assertIsNotNone(Subscription.objects.get(organization=self.org).renewed_at)

    def test_modules_switch_without_losing_data(self):
        self.login('root@drp.test')
        on = self.client.put(f'{BASE}{self.org.pk}/modules/procurement/', {'enabled': True}, format='json')
        self.assertEqual(on.status_code, 200, on.content)
        states = {m['key']: m['enabled'] for m in on.json()['data']['modules']}
        self.assertTrue(states['procurement'])
        off = self.client.put(f'{BASE}{self.org.pk}/modules/inventory/', {'enabled': False}, format='json')
        self.assertEqual(off.status_code, 200)
        self.assertEqual(self.client.put(f'{BASE}{self.org.pk}/modules/core/', {'enabled': False}, format='json').status_code, 400)
        self.assertEqual(self.client.put(f'{BASE}{self.org.pk}/modules/nope/', {'enabled': True}, format='json').status_code, 404)

    def test_user_support_actions(self):
        self.login('root@drp.test')
        users = self.client.get(f'{BASE}{self.org.pk}/users/').json()['data']
        self.assertEqual([u['email'] for u in users], ['admin@acme.test'])
        self.assertTrue(users[0]['is_administrator'])

        # the last administrator cannot be switched off
        last = self.client.post(f'{BASE}{self.org.pk}/users/{self.org_admin.pk}/active/', {'active': False}, format='json')
        self.assertEqual(last.status_code, 400)

        added = self.client.post(f'{BASE}{self.org.pk}/administrators/', {'email': 'second@acme.test', 'password': PASSWORD}, format='json')
        self.assertEqual(added.status_code, 201, added.content)
        second = User.objects.get(email='second@acme.test')
        off = self.client.post(f'{BASE}{self.org.pk}/users/{self.org_admin.pk}/active/', {'active': False}, format='json')
        self.assertEqual(off.status_code, 200, off.content)
        self.assertFalse(User.objects.get(pk=self.org_admin.pk).is_active)

        weak = self.client.post(f'{BASE}{self.org.pk}/users/{second.pk}/password/', {'password': '12345'}, format='json')
        self.assertEqual(weak.status_code, 400)
        ok = self.client.post(f'{BASE}{self.org.pk}/users/{second.pk}/password/', {'password': 'An0ther-Pass-456!'}, format='json')
        self.assertEqual(ok.status_code, 200)
        self.assertTrue(User.objects.get(pk=second.pk).check_password('An0ther-Pass-456!'))

    def test_user_actions_stay_inside_the_chosen_organization(self):
        other, other_admin = create_organization(name='Globex', slug='globex', admin_email='boss@globex.test', admin_password=PASSWORD)
        self.login('root@drp.test')
        reply = self.client.post(f'{BASE}{self.org.pk}/users/{other_admin.pk}/password/', {'password': 'An0ther-Pass-456!'}, format='json')
        self.assertEqual(reply.status_code, 404)
        self.assertTrue(User.objects.get(pk=other_admin.pk).check_password(PASSWORD))
        self.assertEqual(Membership.objects.filter(organization=other, active=True).count(), 1)

    def test_summary_numbers(self):
        create_organization(name='Globex', slug='globex', admin_email='boss@globex.test', admin_password=PASSWORD, module_keys=['inventory'])
        Subscription.objects.filter(organization__slug='globex').update(status='suspended')
        self.login('root@drp.test')
        data = self.client.get('/platform-api/summary/').json()['data']
        self.assertEqual((data['organizations'], data['users']), (2, 2))
        self.assertEqual((data['by_status']['active'], data['by_status']['suspended']), (1, 1))
        self.assertEqual({m['key']: m['organizations'] for m in data['modules']}, {'inventory': 2})


class PageTests(PlatformCase):
    def test_console_pages_are_for_platform_administrators_only(self):
        self.login('admin@acme.test', host='acme.localhost')
        for url in ('/platform/organizations/', '/platform/organization-form/', f'/platform/organizations/{self.org.pk}/'):
            self.assertEqual(self.client.get(url, HTTP_HOST='acme.localhost').status_code, 403, url)

    def test_platform_administrator_sees_the_console_not_customer_pages(self):
        self.login('root@drp.test')
        for url in ('/platform/organizations/', '/platform/organization-form/', f'/platform/organizations/{self.org.pk}/', '/dashboard/'):
            self.assertEqual(self.client.get(url).status_code, 200, url)
        redirected = self.client.get('/users/')
        self.assertEqual(redirected.status_code, 302)
        self.assertEqual(redirected['Location'], '/dashboard/')
