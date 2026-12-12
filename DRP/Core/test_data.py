from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook, load_workbook

from Inventory.models import Category, Item
from Procurement.models import Vendor

from .models import ImportJob
from .tests import PlatformCase, make_org


def workbook(headers, rows):
    book = Workbook()
    sheet = book.active
    sheet.title = 'Template'
    sheet.append(headers)
    for row in rows:
        sheet.append(row)
    out = BytesIO()
    book.save(out)
    return SimpleUploadedFile('items.xlsx', out.getvalue(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


ITEM_HEADERS = ['SKU *', 'Name *', 'Category', 'Unit', 'Selling price', 'Reorder level', 'Track batches', 'Description']


class ImportTests(PlatformCase):
    def setUp(self):
        super().setUp()
        self.login('admin@acme.test')

    def check(self, upload, kind='items'):
        return self.client.post('/core-api/imports/check/', {'type': kind, 'file': upload}, format='multipart', HTTP_HOST='acme.localhost')

    def test_template_downloads_with_headers_and_guide(self):
        reply = self.client.get('/core-api/imports/template/?type=items', HTTP_HOST='acme.localhost')
        self.assertEqual(reply.status_code, 200)
        book = load_workbook(BytesIO(reply.content))
        self.assertEqual(book['Template']['A1'].value, 'SKU *')
        self.assertIn('How to fill it in', book.sheetnames)

    def test_check_explains_every_bad_row_and_saves_nothing(self):
        Item.objects.create(organization=self.org, sku='OLD-1', name='Existing')
        reply = self.check(workbook(ITEM_HEADERS, [
            ['NEW-1', 'Bolt', 'Fasteners', 'pcs', 1.5, 10, 'No', ''],
            ['OLD-1', 'Clash', None, None, None, None, None, None],          # already in the system
            ['NEW-2', None, None, None, None, None, None, None],            # name missing
            ['NEW-3', 'Nut', None, None, 'abc', None, None, None],          # price is not a number
            ['NEW-1', 'Again', None, None, None, None, None, None],         # repeated in the file
        ]))
        self.assertEqual(reply.status_code, 200, reply.content)
        data = reply.json()['data']
        self.assertEqual((data['total_rows'], data['ready_rows'], data['skipped_rows']), (5, 1, 4))
        rows = {r['row']: r for r in data['rows']}
        self.assertEqual(rows[2]['status'], 'ready')
        self.assertIn('already exists', rows[3]['problem'])
        self.assertIn('already in the system', rows[3]['fix'])
        self.assertIn('Name is empty', rows[4]['problem'])
        self.assertIn('not a number', rows[5]['problem'])
        self.assertIn('row 2', rows[6]['problem'])
        self.assertEqual(Item.objects.filter(organization=self.org).count(), 1)

    def test_import_saves_only_the_ready_rows_and_creates_categories(self):
        reply = self.check(workbook(ITEM_HEADERS, [['A-1', 'Alpha', 'Metals', 'kg', 2, 5, 'Yes', 'x'], ['A-2', None, None, None, None, None, None, None]]))
        job = reply.json()['data']
        done = self.client.post(f'/core-api/imports/{job["id"]}/import/', {}, format='json', HTTP_HOST='acme.localhost')
        self.assertEqual(done.status_code, 200, done.content)
        self.assertEqual(done.json()['data']['imported_rows'], 1)
        item = Item.objects.get(organization=self.org, sku='A-1')
        self.assertEqual((item.unit, item.track_batches, item.category.name), ('kg', True, 'Metals'))
        self.assertTrue(Category.objects.filter(organization=self.org, name='Metals').exists())
        again = self.client.post(f'/core-api/imports/{job["id"]}/import/', {}, format='json', HTTP_HOST='acme.localhost')
        self.assertEqual(again.status_code, 400)
        report = self.client.get(f'/core-api/imports/{job["id"]}/report/', HTTP_HOST='acme.localhost')
        sheet = load_workbook(BytesIO(report.content)).active
        self.assertEqual([c.value for c in sheet[1]], ['Row', 'Name', 'Result', 'Problem', 'How to fix'])
        self.assertEqual({sheet.cell(row=r, column=3).value for r in (2, 3)}, {'Imported', 'Skipped'})

    def test_wrong_file_and_missing_columns_get_plain_messages(self):
        reply = self.check(workbook(['Name *'], [['Bolt']]))
        self.assertEqual(reply.status_code, 400)
        self.assertIn('SKU', reply.json()['error'])
        csv = self.client.post('/core-api/imports/check/', {'type': 'items', 'file': SimpleUploadedFile('items.csv', b'a,b')}, format='multipart', HTTP_HOST='acme.localhost')
        self.assertIn('.xlsx', csv.json()['error'])

    def test_vendors_import_and_employee_lookup_problems(self):
        vendor = self.check(workbook(['Name *', 'Email'], [['Apex Co', 'a@apex.test'], ['Beta Co', 'a@apex.test']]), 'vendors').json()['data']
        self.assertEqual(vendor['ready_rows'], 1)
        self.client.post(f'/core-api/imports/{vendor["id"]}/import/', {}, format='json', HTTP_HOST='acme.localhost')
        self.assertEqual(Vendor.objects.filter(organization=self.org, name='Apex Co').count(), 1)
        staff = self.check(workbook(['First name *', 'Hire date *', 'Department'], [['Maya', '2026-01-15', 'Nowhere']]), 'employees').json()['data']
        self.assertIn('no department called "Nowhere"', staff['rows'][0]['problem'])

    def test_permissions_and_isolation(self):
        clerk = self.member('clerk@acme.test', [self.role('Clerk', ['inventory.item.view'])])
        self.login('clerk@acme.test')
        self.assertEqual(self.check(workbook(ITEM_HEADERS, [['X', 'Y']])).status_code, 403)
        self.login('admin@acme.test')
        job = self.check(workbook(ITEM_HEADERS, [['X-1', 'Y']])).json()['data']
        other, other_admin = make_org('rival')
        self.login('admin@rival.test', host='rival.localhost')
        reply = self.client.post(f'/core-api/imports/{job["id"]}/import/', {}, format='json', HTTP_HOST='rival.localhost')
        self.assertEqual(reply.status_code, 404)
        self.assertFalse(Item.objects.filter(sku='X-1').exists())
        self.assertEqual(ImportJob.objects.filter(organization=self.org).count(), 1)


class ExportTests(PlatformCase):
    def test_excel_export_neutralises_formulas(self):
        self.login('admin@acme.test')
        reply = self.client.post('/core-api/exports/xlsx/', {'title': 'Vendors', 'columns': ['Name', 'Amount'], 'rows': [['=HYPERLINK("x")', '12.50'], ['Plain', '3']]},
                                 format='json', HTTP_HOST='acme.localhost')
        self.assertEqual(reply.status_code, 200)
        sheet = load_workbook(BytesIO(reply.content)).active
        self.assertEqual(sheet['A2'].value, "'=HYPERLINK(\"x\")")
        self.assertEqual(sheet['B2'].value, 12.5)
        self.assertEqual(self.client.post('/core-api/exports/xlsx/', {'columns': [], 'rows': []}, format='json', HTTP_HOST='acme.localhost').status_code, 400)

    def test_export_needs_sign_in(self):
        self.assertEqual(self.client.post('/core-api/exports/xlsx/', {'columns': ['A'], 'rows': [['1']]}, format='json', HTTP_HOST='acme.localhost').status_code, 401)
