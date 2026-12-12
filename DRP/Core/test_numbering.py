from datetime import date

from Organization import numbering
from Organization.models import Branch, NumberingRule
from Organization.numbering import next_number
from UserDetail.services import create_member

from .tests import PASSWORD, PlatformCase

YEAR = date.today().year
URL = '/org-api/numbering/'


class NumberingTests(PlatformCase):
    def number(self):
        return next_number(self.org, 'sales.quotation', 'QT')

    def test_built_in_format_is_unchanged(self):
        self.assertEqual(self.number(), f'QT-{YEAR}-00001')
        self.assertEqual(self.number(), f'QT-{YEAR}-00002')

    def test_company_rule_changes_the_format_and_the_counter_carries_on(self):
        self.number()
        numbering.save_rule(self.org, {'doc_type': 'sales.quotation', 'prefix': 'QUO', 'suffix': '/HQ', 'width': 4, 'include_year': False, 'restart_yearly': False})
        self.assertEqual(self.number(), 'QUO-0002/HQ')            # carries on from the year counter, so nothing is issued twice
        self.assertEqual(self.number(), 'QUO-0003/HQ')

    def test_next_number_can_only_move_forward(self):
        rule = numbering.save_rule(self.org, {'doc_type': 'sales.quotation', 'next_number': 100})
        self.assertEqual(self.number(), f'QT-{YEAR}-00100')
        with self.assertRaises(Exception) as caught:
            numbering.save_rule(self.org, {'next_number': 50}, rule)
        self.assertIn('already used', str(caught.exception))

    def test_rules_are_checked(self):
        for data, message in (({'restart_yearly': True, 'include_year': False}, 'show the year'),
                              ({'prefix': '', 'include_year': False, 'restart_yearly': False}, 'prefix, a suffix or the year'),
                              ({'prefix': 'A B'}, 'letters, numbers'), ({'width': 20}, 'between 1 and 10')):
            with self.assertRaises(Exception) as caught:
                numbering.save_rule(self.org, {'doc_type': 'sales.quotation', **data})
            self.assertIn(message, str(caught.exception))

    def test_branch_numbering_is_separate_and_cannot_clash(self):
        hq, north = Branch.objects.create(organization=self.org, name='HQ', code='HQ'), Branch.objects.create(organization=self.org, name='North', code='NTH')
        with self.assertRaises(Exception) as caught:                  # identical to the built-in format
            numbering.save_rule(self.org, {'doc_type': 'sales.quotation', 'branch_id': north.pk, 'prefix': 'QT'})
        self.assertIn('looks exactly like this', str(caught.exception))
        numbering.save_rule(self.org, {'doc_type': 'sales.quotation', 'branch_id': north.pk, 'prefix': 'NQ'})
        role = self.role('Seller', ['sales.quotation.manage', 'sales.quotation.view', 'sales.customer.view'])
        create_member(self.org, self.admin, {'email': 'north@acme.test', 'password': PASSWORD, 'all_branches': False, 'branch_ids': [north.pk], 'role_ids': [role.pk]})
        from Sales.models import Customer
        customer = Customer.objects.create(organization=self.org, code='C-1', name='Blue Corp')
        body = {'customer_id': customer.pk, 'lines': [{'description': 'x', 'quantity': '1'}]}
        self.login('north@acme.test')
        self.assertEqual(self.client.post('/sales-api/quotations/', body, format='json').json()['data']['number'], f'NQ-{YEAR}-00001')
        self.login('admin@acme.test')
        self.assertEqual(self.client.post('/sales-api/quotations/', body, format='json').json()['data']['number'], f'QT-{YEAR}-00001')
        self.login('north@acme.test')
        self.assertEqual(self.client.post('/sales-api/quotations/', body, format='json').json()['data']['number'], f'NQ-{YEAR}-00002')
        self.assertEqual(hq.name, 'HQ')

    def test_api_lists_edits_and_resets(self):
        self.login('admin@acme.test')
        rows = self.client.get(URL + '?page_size=100').json()['data']['results']
        quote = next(r for r in rows if r['doc_type'] == 'sales.quotation')
        self.assertEqual((quote['custom'], quote['example']), (False, f'QT-{YEAR}-00001'))
        saved = self.client.post(URL, {'doc_type': 'sales.quotation', 'prefix': 'Q', 'width': 3}, format='json')
        self.assertEqual(saved.status_code, 201, saved.content)
        self.assertEqual(saved.json()['data']['example'], f'Q-{YEAR}-001')
        rule = NumberingRule.objects.get(organization=self.org, doc_type='sales.quotation')
        self.assertEqual(self.client.delete(f'{URL}{rule.pk}/').status_code, 200)
        self.assertEqual(self.number(), f'QT-{YEAR}-00001')

    def test_only_people_who_can_change_settings_may_edit(self):
        self.member('viewer@acme.test', [self.role('Viewer', ['core.settings.view'])])
        self.login('viewer@acme.test')
        self.assertEqual(self.client.get(URL).status_code, 200)
        self.assertEqual(self.client.post(URL, {'doc_type': 'sales.quotation', 'prefix': 'X'}, format='json').status_code, 403)
