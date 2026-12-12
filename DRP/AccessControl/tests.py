from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from AccessControl.models import Membership
from AccessControl.services import (
    apply_scope, get_effective_permissions, get_scope, has_permission, save_role,
)
from Organization.models import Branch, Subscription
from Organization.services import create_organization, set_module_enabled
from UserDetail.services import create_member
from utils.exceptions import ServiceError

PASSWORD = 'Str0ng-Pass-123!'


def make_org(slug, modules=()):
    organization, admin = create_organization(
        name=slug.title(), slug=slug, admin_email=f'admin@{slug}.test',
        admin_password=PASSWORD, module_keys=modules,
    )
    return organization, admin


def make_role(organization, actor, name, permissions):
    return save_role(organization, actor, {'name': name, 'permissions': permissions})


def make_member(organization, actor, email, **data):
    data.setdefault('first_name', email.split('@')[0])
    return create_member(organization, actor, {'email': email, 'password': PASSWORD, **data})


class PermissionTests(TestCase):
    def setUp(self):
        cache.clear()
        self.org, self.admin = make_org('acme')

    def test_admin_has_everything_and_unknown_modules_nothing(self):
        self.assertTrue(has_permission(self.admin, 'core.user.view'))
        self.assertIsNone(get_scope(self.admin, 'inventory.item.view'))  # inventory not enabled

    def test_scope_limits_records(self):
        role = make_role(self.org, self.admin, 'Own viewer', [{'code': 'core.user.view', 'scope': 'own'}])
        manager = make_member(self.org, self.admin, 'boss@acme.test', role_ids=[role.pk])
        report = make_member(self.org, self.admin, 'report@acme.test', reports_to_id=manager.pk)
        make_member(self.org, self.admin, 'other@acme.test')

        everyone = Membership.objects.for_organization(self.org)
        seen_own = apply_scope(manager.user, everyone, 'core.user.view', owner_field='user', branch_field=None)
        self.assertEqual({m.user.email for m in seen_own}, {'boss@acme.test'})

        team_role = make_role(self.org, self.admin, 'Team viewer', [{'code': 'core.user.view', 'scope': 'team'}])
        manager.roles.set([team_role])
        manager.user._drp_permission_ranks = None
        del manager.user._drp_permission_ranks
        seen_team = apply_scope(manager.user, everyone, 'core.user.view', owner_field='user', branch_field=None)
        self.assertEqual({m.user.email for m in seen_team}, {'boss@acme.test', 'report@acme.test'})

    def test_branch_restriction_applies_to_every_scope(self):
        other_branch = Branch.objects.create(organization=self.org, name='Plant 2', code='P2')
        role = make_role(self.org, self.admin, 'All viewer', [{'code': 'core.user.view', 'scope': 'organization'}])
        plant_user = make_member(self.org, self.admin, 'plant@acme.test', role_ids=[role.pk],
                                 branch_ids=[other_branch.pk])
        make_member(self.org, self.admin, 'hq@acme.test', branch_ids=[Branch.objects.get(organization=self.org, code='HO').pk])

        visible = apply_scope(plant_user.user, Membership.objects.for_organization(self.org),
                              'core.user.view', owner_field='user', branch_field='branches')
        self.assertEqual({m.user.email for m in visible}, {'plant@acme.test'})

    def test_cannot_grant_more_than_you_hold(self):
        role = make_role(self.org, self.admin, 'Role manager', [
            {'code': 'core.role.manage', 'scope': 'organization'},
            {'code': 'core.role.view', 'scope': 'organization'},
        ])
        manager = make_member(self.org, self.admin, 'rm@acme.test', role_ids=[role.pk])
        with self.assertRaises(ServiceError):
            save_role(self.org, manager.user, {'name': 'Sneaky', 'permissions': [{'code': '*'}]})
        with self.assertRaises(ServiceError):
            save_role(self.org, manager.user, {'name': 'Sneaky 2', 'permissions': [{'code': 'core.user.create'}]})

    def test_disabled_role_grants_nothing(self):
        role = make_role(self.org, self.admin, 'Viewer', [{'code': 'core.user.view'}])
        member = make_member(self.org, self.admin, 'v@acme.test', role_ids=[role.pk])
        self.assertTrue(has_permission(member.user, 'core.user.view'))
        role.active = False
        role.save()
        fresh = Membership.objects.get(pk=member.pk).user
        self.assertFalse(has_permission(fresh, 'core.user.view'))
        self.assertEqual(get_effective_permissions(fresh), {})

    def test_module_switch_keeps_working(self):
        set_module_enabled(self.org, 'inventory', True)
        set_module_enabled(self.org, 'inventory', False)
        with self.assertRaises(ServiceError):
            set_module_enabled(self.org, 'core', False)


class OrganizationRuleTests(TestCase):
    def setUp(self):
        cache.clear()

    @override_settings(DRP_DEPLOYMENT_MODE='dedicated')
    def test_dedicated_install_allows_one_organization(self):
        make_org('solo')
        with self.assertRaises(ServiceError):
            make_org('second')

    def test_user_limit_is_enforced(self):
        org, admin = make_org('tiny')
        org.user_limit = 1
        org.save()
        with self.assertRaises(ServiceError):
            make_member(org, admin, 'extra@tiny.test')


class ApiIsolationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.acme, self.acme_admin = make_org('acme')
        self.globex, self.globex_admin = make_org('globex')
        self.client = APIClient()

    def login(self, email, host='acme.localhost'):
        response = self.client.post('/user-api/auth/', {'email': email, 'password': PASSWORD},
                                    format='json', HTTP_HOST=host)
        return response

    def test_login_and_wrong_password(self):
        self.assertEqual(self.login('admin@acme.test').status_code, 200)
        cache.clear()
        bad = self.client.post('/user-api/auth/', {'email': 'admin@acme.test', 'password': 'nope'}, format='json')
        self.assertEqual(bad.status_code, 401)
        self.assertFalse(bad.json()['success'])

    def test_login_refused_at_another_organizations_address(self):
        self.assertEqual(self.login('admin@acme.test', host='globex.localhost').status_code, 403)
        self.assertEqual(self.login('admin@acme.test', host='acme.localhost').status_code, 200)

    def test_suspended_organization_cannot_sign_in(self):
        Subscription.objects.filter(organization=self.acme).update(status='suspended')
        self.assertEqual(self.login('admin@acme.test').status_code, 403)

    def test_expired_subscription_is_read_only(self):
        self.login('admin@acme.test')
        Subscription.objects.filter(organization=self.acme).update(
            status='active', end_date=timezone.localdate() - timedelta(days=1))
        self.assertEqual(self.client.get('/user-api/users/').status_code, 200)
        write = self.client.post('/user-api/users/', {'email': 'n@acme.test', 'password': PASSWORD}, format='json')
        self.assertEqual(write.status_code, 403)

    def test_users_never_cross_organizations(self):
        globex_membership = Membership.objects.get(user=self.globex_admin)
        self.login('admin@acme.test')

        listing = self.client.get('/user-api/users/').json()['data']
        self.assertEqual([r['user']['email'] for r in listing['results']], ['admin@acme.test'])

        self.assertEqual(self.client.get(f'/user-api/users/{globex_membership.pk}/').status_code, 404)
        self.assertEqual(self.client.delete(f'/user-api/users/{globex_membership.pk}/').status_code, 404)
        update = self.client.put(f'/user-api/users/{globex_membership.pk}/', {'first_name': 'X'}, format='json')
        self.assertEqual(update.status_code, 404)

    def test_cannot_reference_another_organizations_records(self):
        foreign_branch = Branch.objects.get(organization=self.globex, code='HO')
        self.login('admin@acme.test')
        response = self.client.post('/user-api/users/', {
            'email': 'new@acme.test', 'password': PASSWORD, 'branch_ids': [foreign_branch.pk],
        }, format='json')
        self.assertEqual(response.status_code, 404)

    def test_user_without_permission_is_refused(self):
        make_member(self.acme, self.acme_admin, 'plain@acme.test')
        self.login('plain@acme.test')
        self.assertEqual(self.client.get('/user-api/users/').status_code, 403)
        self.assertEqual(self.client.get('/org-api/settings/').status_code, 403)
        me = self.client.get('/user-api/me/')
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()['data']['permissions'], {})

    def test_logged_out_requests_are_refused(self):
        response = self.client.get('/user-api/users/')
        self.assertEqual(response.status_code, 401)
        self.assertTrue(response.json()['user_not_logged_in'])

    def test_sidebar_only_shows_what_the_user_may_open(self):
        role = make_role(self.acme, self.acme_admin, 'Branch viewer', [{'code': 'core.branch.view'}])
        make_member(self.acme, self.acme_admin, 'bv@acme.test', role_ids=[role.pk])

        self.login('bv@acme.test')
        page = self.client.get('/dashboard/').content.decode()
        self.assertIn('href="/branches/"', page)
        self.assertNotIn('href="/users/"', page)
        self.assertNotIn('href="/departments/"', page)

        self.assertEqual(self.client.get('/branches/').status_code, 200)
        denied = self.client.get('/users/')
        self.assertEqual(denied.status_code, 403)
        self.assertIn('do not have access', denied.content.decode())

    def test_pages_redirect_visitors_to_login(self):
        response = self.client.get('/users/')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], '/login/')

    def test_admin_sees_every_core_page_and_lists_are_paginated(self):
        self.login('admin@acme.test')
        page = self.client.get('/dashboard/').content.decode()
        for href in ('/users/', '/branches/', '/departments/'):
            self.assertIn(f'href="{href}"', page)
        for url in ('/org-api/branches/', '/org-api/departments/', '/access-api/roles/'):
            data = self.client.get(url + '?page_size=5').json()['data']
            self.assertEqual(set(data), {'results', 'count', 'page', 'page_size', 'total_pages'})

    def test_user_can_be_deactivated_and_reactivated(self):
        member = make_member(self.acme, self.acme_admin, 'temp@acme.test')
        self.login('admin@acme.test')
        url = f'/user-api/users/{member.pk}/'
        self.assertEqual(self.client.delete(url).status_code, 200)
        self.assertFalse(Membership.objects.get(pk=member.pk).user.is_active)
        self.assertEqual(self.client.put(url, {'active': True}, format='json').status_code, 200)
        self.assertTrue(Membership.objects.get(pk=member.pk).user.is_active)

    def test_branding_needs_its_own_permission(self):
        role = make_role(self.acme, self.acme_admin, 'Settings editor', [
            {'code': 'core.settings.view'}, {'code': 'core.settings.update'},
        ])
        make_member(self.acme, self.acme_admin, 'ed@acme.test', role_ids=[role.pk])
        self.login('ed@acme.test')
        self.assertEqual(self.client.post('/org-api/settings/', {'currency': 'eur'}, format='json').status_code, 200)
        self.assertEqual(self.client.post('/org-api/settings/', {'brand_primary': '#112233'}, format='json').status_code, 403)

    def test_admin_can_update_branding_and_bad_values_are_rejected(self):
        self.login('admin@acme.test')
        ok = self.client.post('/org-api/settings/', {'brand_primary': '#112233', 'template': 'classic'}, format='json')
        self.assertEqual(ok.status_code, 200)
        bad = self.client.post('/org-api/settings/', {'brand_primary': 'red;}</style>'}, format='json')
        self.assertEqual(bad.status_code, 400)
        bad_template = self.client.post('/org-api/settings/', {'template': 'nope'}, format='json')
        self.assertEqual(bad_template.status_code, 400)


class RoleEditingTests(TestCase):
    def setUp(self):
        cache.clear()
        self.org, self.admin = make_org('acme', modules=('inventory',))
        self.client = APIClient()

    def login(self, email):
        cache.clear()
        response = self.client.post('/user-api/auth/', {'email': email, 'password': PASSWORD}, format='json', HTTP_HOST='acme.localhost')
        self.assertEqual(response.status_code, 200, response.content)

    def test_role_list_is_paginated_and_searchable(self):
        save_role(self.org, self.admin, {'name': 'Cashier', 'permissions': [{'code': 'core.user.view'}]})
        save_role(self.org, self.admin, {'name': 'Stock helper', 'permissions': []})
        self.login('admin@acme.test')
        data = self.client.get('/access-api/roles/?search=cash').json()['data']
        self.assertEqual([r['name'] for r in data['results']], ['Cashier'])
        from AccessControl.models import Role
        everything = Role.objects.filter(organization=self.org).count()
        self.assertEqual(self.client.get('/access-api/roles/?page_size=1').json()['data']['count'], everything)

    def test_editing_a_role_keeps_grants_of_modules_that_are_switched_off(self):
        from AccessControl.models import RolePermission
        role = save_role(self.org, self.admin, {'name': 'Stock clerk', 'permissions': [
            {'code': 'core.user.view'}, {'code': 'inventory.item.view'}]})
        set_module_enabled(self.org, 'inventory', False)
        save_role(self.org, self.admin, {'permissions': [{'code': 'core.user.view'}]}, role=role)
        codes = set(RolePermission.objects.filter(role=role).values_list('permission__code', flat=True))
        self.assertEqual(codes, {'core.user.view', 'inventory.item.view'})

    def test_resaving_a_role_does_not_need_rights_you_do_not_hold(self):
        # A manager may edit a role that already grants something they do not hold, as long as
        # they do not add to it.
        role = save_role(self.org, self.admin, {'name': 'Mixed', 'permissions': [
            {'code': 'core.user.view'}, {'code': 'core.role.view'}]})
        limited = save_role(self.org, self.admin, {'name': 'Role manager', 'permissions': [
            {'code': 'core.role.view'}, {'code': 'core.role.manage'}]})
        create_member(self.org, self.admin, {'email': 'rm@acme.test', 'password': PASSWORD, 'all_branches': True,
                                             'role_ids': [limited.pk]})
        from django.contrib.auth import get_user_model
        rm = get_user_model().objects.get(email='rm@acme.test')
        save_role(self.org, rm, {'description': 'Edited', 'permissions': [
            {'code': 'core.user.view'}, {'code': 'core.role.view'}]}, role=role)
        with self.assertRaises(ServiceError):
            save_role(self.org, rm, {'permissions': [
                {'code': 'core.user.view'}, {'code': 'core.role.view'}, {'code': 'core.user.create'}]}, role=role)
