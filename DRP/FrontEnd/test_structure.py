"""Guards for the project structure rules, so they cannot quietly drift again."""
import re
from pathlib import Path

from django.apps import apps
from django.contrib import admin
from django.test import SimpleTestCase, TestCase
from django.urls import NoReverseMatch, reverse

from .navigation import _API_URLS

PROJECT_APPS = {'UserDetail', 'Organization', 'AccessControl', 'Inventory', 'Procurement', 'Sales', 'Finance', 'HR', 'Production', 'Core', 'PlatformAdmin'}


class StructureTests(TestCase):
    def test_every_registered_api_url_resolves(self):
        broken = []
        for key, name in _API_URLS.items():
            try:
                reverse(name)
            except NoReverseMatch:
                broken.append(key)
        self.assertEqual(broken, [])

    def test_every_model_is_in_the_admin_directly_or_as_an_inline(self):
        covered = set(admin.site._registry)
        for model_admin in admin.site._registry.values():
            covered.update(inline.model for inline in model_admin.inlines)
        missing = [f'{m._meta.label}' for m in apps.get_models() if m._meta.app_label in PROJECT_APPS and m not in covered]
        self.assertEqual(missing, [])


class FrontendRuleTests(SimpleTestCase):
    def test_scripts_do_not_hardcode_api_urls(self):
        offenders = []
        pattern = re.compile(r"""['"`]/[a-z]+-api/""")
        for path in Path(__file__).parent.joinpath('static/js').rglob('*.js'):
            for number, line in enumerate(path.read_text().splitlines(), 1):
                if pattern.search(line) and not line.lstrip().startswith('//'):
                    offenders.append(f'{path.name}:{number}')
        self.assertEqual(offenders, [], 'API URLs must come from DRP.ctx.urls (see register_api_urls).')
