from django.test import TestCase

from Organization.services import create_organization, set_module_enabled

from .models import Role
from .services import add_standard_roles, standard_roles


class StandardRoleTests(TestCase):
    def setUp(self):
        self.organization, self.admin = create_organization(
            name='Roles Co', slug='roles-co', admin_email='boss@roles.test', admin_password='pw-12345-xyz', module_keys=['inventory', 'sales'])

    def test_a_new_company_gets_the_usual_roles_for_its_modules(self):
        names = set(Role.objects.filter(organization=self.organization).values_list('name', flat=True))
        self.assertIn('Store keeper', names)
        self.assertIn('Sales executive', names)
        self.assertIn('Team member', names)
        self.assertNotIn('HR manager', names)
        self.assertNotIn('Buyer', names)

    def test_switching_on_a_module_adds_its_roles(self):
        set_module_enabled(self.organization, 'hr', True)
        self.assertTrue(Role.objects.filter(organization=self.organization, name='HR manager').exists())

    def test_roles_only_carry_permissions_of_switched_on_modules(self):
        keeper = Role.objects.get(organization=self.organization, name='Store keeper')
        codes = set(keeper.role_permissions.values_list('permission__code', flat=True))
        self.assertIn('inventory.entry.post', codes)
        self.assertFalse({c for c in codes if c.startswith('procurement.')})

    def test_narrow_roles_see_only_their_own_records(self):
        executive = Role.objects.get(organization=self.organization, name='Sales executive')
        scopes = set(executive.role_permissions.filter(permission__code='sales.order.manage').values_list('scope', flat=True))
        self.assertEqual(scopes, {'own'})

    def test_adding_twice_does_not_duplicate(self):
        keys = [r['key'] for r in standard_roles(self.organization)]
        self.assertEqual(add_standard_roles(self.organization, self.admin, keys), [])
        self.assertEqual(Role.objects.filter(organization=self.organization, name='Store keeper').count(), 1)

    def test_a_role_for_a_module_that_is_off_is_refused(self):
        from utils.exceptions import ServiceError
        with self.assertRaises(ServiceError):
            add_standard_roles(self.organization, self.admin, ['hr.manager'])
