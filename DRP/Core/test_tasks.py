from django.core.files.uploadedfile import SimpleUploadedFile

from Core.models import Notification, StoredFile, Task
from Procurement.models import Vendor
from Sales.models import Customer

from .tests import PlatformCase, make_org

URL = '/core-api/tasks/'
TASKS = ['core.task.view', 'core.task.create', 'procurement.vendor.view']


class TaskTests(PlatformCase):
    def setUp(self):
        super().setUp()
        self.ann = self.member('ann@acme.test', [self.role('Staff', TASKS)])
        self.bob = self.member('bob@acme.test', [self.role('Helper', ['core.task.view'])])
        self.eve = self.member('eve@acme.test', [self.role('Outsider', ['core.task.view'])])
        self.vendor = Vendor.objects.create(organization=self.org, code='V-1', name='Apex Packaging')
        self.login('ann@acme.test')

    def make(self, **extra):
        body = {'title': 'Chase the delivery', 'assignee_ids': [self.bob.pk], 'priority': 'high', 'due_date': '2099-01-31', **extra}
        reply = self.client.post(URL, body, format='json', HTTP_HOST='acme.localhost')
        self.assertEqual(reply.status_code, 201, reply.content)
        return reply.json()['data']

    def test_a_task_is_given_to_people_about_records_and_they_are_told(self):
        self.member('buyer@acme.test', [self.role('Buyer', ['procurement.vendor.view'])])
        task = self.make(links=[{'type': 'procurement-api/vendors', 'id': self.vendor.pk}])
        self.assertTrue(task['number'].startswith('TSK-'))
        self.assertEqual(task['links'][0]['label'], 'V-1 · Apex Packaging')
        self.assertEqual(task['links'][0]['kind'], 'Vendor')
        told = Notification.objects.get(user=self.bob, kind='task')
        self.assertIn('gave you a task', told.title)
        self.assertEqual(Notification.objects.filter(user=self.ann, kind='task').count(), 0)

    def test_a_task_without_people_is_for_the_creator(self):
        task = self.make(assignee_ids=[])
        self.assertEqual([a['id'] for a in task['assignees']], [self.ann.pk])

    def test_only_people_involved_can_see_a_task(self):
        task = self.make()
        self.login('bob@acme.test')
        self.assertEqual(self.client.get(f'{URL}{task["id"]}/', HTTP_HOST='acme.localhost').status_code, 200)
        self.assertEqual(self.client.get(f'{URL}?scope=mine', HTTP_HOST='acme.localhost').json()['data']['count'], 1)
        self.login('eve@acme.test')
        self.assertEqual(self.client.get(f'{URL}{task["id"]}/', HTTP_HOST='acme.localhost').status_code, 404)
        self.assertEqual(self.client.get(f'{URL}?scope=all', HTTP_HOST='acme.localhost').json()['data']['count'], 0)
        self.login('admin@acme.test')
        self.assertEqual(self.client.get(f'{URL}{task["id"]}/', HTTP_HOST='acme.localhost').status_code, 200)

    def test_you_cannot_link_a_record_you_cannot_see(self):
        customer = Customer.objects.create(organization=self.org, code='C-1', name='Blue Corp')
        reply = self.client.post(URL, {'title': 'x', 'links': [{'type': 'sales-api/customers', 'id': customer.pk}]}, format='json', HTTP_HOST='acme.localhost')
        self.assertEqual(reply.status_code, 404)
        self.assertFalse(Task.objects.exists())
        rows = self.client.get(f'{URL}link-search/?type=sales-api/customers&q=blue', HTTP_HOST='acme.localhost')
        self.assertEqual(rows.status_code, 403)

    def test_status_changes_follow_the_rules_and_tell_the_creator(self):
        task = self.make()
        self.login('eve@acme.test')
        self.assertEqual(self.client.post(f'{URL}{task["id"]}/status/', {'status': 'done'}, format='json', HTTP_HOST='acme.localhost').status_code, 404)
        self.login('bob@acme.test')
        started = self.client.post(f'{URL}{task["id"]}/status/', {'status': 'in_progress'}, format='json', HTTP_HOST='acme.localhost')
        self.assertEqual(started.json()['data']['status'], 'in_progress')
        done = self.client.post(f'{URL}{task["id"]}/status/', {'status': 'done'}, format='json', HTTP_HOST='acme.localhost')
        self.assertEqual(done.json()['data']['completed_by_name'], 'bob@acme.test')
        self.assertTrue(Notification.objects.filter(user=self.ann, title__contains='finished').exists())
        self.assertEqual(self.client.post(f'{URL}{task["id"]}/status/', {'status': 'cancelled'}, format='json', HTTP_HOST='acme.localhost').status_code, 400)
        reopened = self.client.post(f'{URL}{task["id"]}/status/', {'status': 'open'}, format='json', HTTP_HOST='acme.localhost')
        self.assertIsNone(reopened.json()['data']['completed_by_name'] or None)

    def test_only_the_creator_edits_and_assignees_can_comment(self):
        task = self.make()
        self.login('bob@acme.test')
        self.assertEqual(self.client.put(f'{URL}{task["id"]}/', {'title': 'Mine now'}, format='json', HTTP_HOST='acme.localhost').status_code, 403)
        comment = self.client.post(f'{URL}{task["id"]}/comments/', {'body': 'On it'}, format='json', HTTP_HOST='acme.localhost')
        self.assertEqual(comment.status_code, 201)
        self.assertTrue(Notification.objects.filter(user=self.ann, title__contains='commented').exists())
        self.login('ann@acme.test')
        changed = self.client.put(f'{URL}{task["id"]}/', {'title': 'Chase it', 'assignee_ids': [self.bob.pk, self.eve.pk]}, format='json', HTTP_HOST='acme.localhost')
        self.assertEqual(sorted(a['id'] for a in changed.json()['data']['assignees']), sorted([self.bob.pk, self.eve.pk]))
        self.assertTrue(Notification.objects.filter(user=self.eve, kind='task').exists())

    def test_people_without_the_create_permission_cannot_create(self):
        self.login('bob@acme.test')
        self.assertEqual(self.client.post(URL, {'title': 'x'}, format='json', HTTP_HOST='acme.localhost').status_code, 403)

    def test_files_are_attached_to_a_task_and_only_its_people_reach_them(self):
        task = self.make()
        upload = SimpleUploadedFile('brief.txt', b'what to do', content_type='text/plain')
        made = self.client.post('/core-api/files/', {'file': upload, 'link_type': 'core-api/tasks', 'link_id': task['id']}, format='multipart', HTTP_HOST='acme.localhost')
        self.assertEqual(made.status_code, 201, made.content)
        stored = StoredFile.objects.get()
        self.assertEqual((stored.link_type, stored.link_label), ('core-api/tasks', task['number']))
        self.login('bob@acme.test')
        mine = self.client.get(f'/core-api/files/?link_type=core-api/tasks&link_id={task["id"]}', HTTP_HOST='acme.localhost')
        self.assertEqual(mine.json()['data']['count'], 1)
        self.login('eve@acme.test')
        self.assertEqual(self.client.get(f'/core-api/files/?link_type=core-api/tasks&link_id={task["id"]}', HTTP_HOST='acme.localhost').status_code, 404)
        self.assertEqual(self.client.get(f'/core-api/files/{stored.pk}/download/', HTTP_HOST='acme.localhost').status_code, 404)
        self.member('lib@acme.test', [self.role('Library', ['core.document.view'])])
        self.login('lib@acme.test')
        self.assertEqual(self.client.get('/core-api/files/', HTTP_HOST='acme.localhost').json()['data']['count'], 0)

    def test_other_companies_cannot_reach_tasks(self):
        task = self.make()
        make_org('rival')
        self.login('admin@rival.test', host='rival.localhost')
        self.assertEqual(self.client.get(f'{URL}{task["id"]}/', HTTP_HOST='rival.localhost').status_code, 404)
