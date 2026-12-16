from pathlib import Path

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from Organization.services import create_organization
from UserDetail.models import User

from .navigation import build_navigation

PASSWORD = 'Str0ng-Pass-123!'


class GuidePageTests(TestCase):
    def setUp(self):
        cache.clear()
        self.platform = User.objects.create_superuser(email='root@drp.test', password=PASSWORD)
        self.org, self.admin = create_organization(name='Acme', slug='acme', admin_email='admin@acme.test', admin_password=PASSWORD, module_keys=['inventory', 'sales'])
        self.client = APIClient()

    def login(self, email, host='localhost'):
        cache.clear()
        response = self.client.post('/user-api/auth/', {'email': email, 'password': PASSWORD}, format='json', HTTP_HOST=host)
        self.assertEqual(response.status_code, 200, response.content)

    def test_visitors_are_sent_to_sign_in(self):
        for url in ('/guide/', '/platform/price-calculator/', '/platform/pricing/'):
            self.assertEqual(self.client.get(url).status_code, 302, url)

    def test_everyone_signed_in_can_open_the_guide(self):
        self.login('admin@acme.test', host='acme.localhost')
        response = self.client.get('/guide/', HTTP_HOST='acme.localhost')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="gd-tabs"')

    def test_a_platform_administrator_can_open_the_guide_to_show_every_module(self):
        self.login('root@drp.test')
        self.assertEqual(self.client.get('/guide/').status_code, 200)

    def test_the_guide_is_in_the_menu_for_customers(self):
        self.login('admin@acme.test', host='acme.localhost')
        request = self.client.get('/guide/', HTTP_HOST='acme.localhost').wsgi_request
        labels = [item['label'] for group in build_navigation(request) for section in group['sections'] for item in section['items']]
        self.assertIn('Guide', labels)
        self.assertNotIn('Price calculator', labels)

    def test_the_price_pages_are_for_platform_administrators_only(self):
        self.login('admin@acme.test', host='acme.localhost')
        for url in ('/platform/price-calculator/', '/platform/pricing/'):
            self.assertEqual(self.client.get(url, HTTP_HOST='acme.localhost').status_code, 403, url)
        self.login('root@drp.test')
        for url in ('/platform/price-calculator/', '/platform/pricing/'):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_the_price_pages_are_in_the_platform_menu(self):
        self.login('root@drp.test')
        request = self.client.get('/platform/pricing/').wsgi_request
        labels = [item['label'] for group in build_navigation(request) for section in group['sections'] for item in section['items']]
        self.assertIn('Price calculator', labels)
        self.assertIn('Price list', labels)


class GuideScriptTests(SimpleTestCase):
    """The guide runs in the browser only, so these checks keep it from reaching the server by accident."""

    folder = Path(__file__).parent / 'static' / 'js' / 'guide'

    def test_the_sandbox_never_calls_the_server(self):
        for path in self.folder.glob('*.js'):
            text = path.read_text()
            self.assertNotIn('DRP.request', text, path.name)
            self.assertNotIn('fetch(', text, path.name)
            self.assertNotIn('XMLHttpRequest', text, path.name)

    def test_the_sandbox_lives_in_session_storage_not_local_storage(self):
        text = (self.folder / 'sandbox.js').read_text()
        self.assertIn('sessionStorage', text)
        self.assertNotIn('localStorage', text)

    def test_every_step_file_is_loaded_by_the_page(self):
        template = (Path(__file__).parent / 'templates' / 'guide.html').read_text()
        for path in self.folder.glob('*.js'):
            self.assertIn(f"js/guide/{path.name}", template, path.name)
