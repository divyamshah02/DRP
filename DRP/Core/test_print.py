from decimal import Decimal

from Core.printing import Formatter
from Organization.models import OrganizationSettings
from Sales import services as sales
from Sales.models import Customer

from .tests import PlatformCase, make_org

D = Decimal


class PrintTests(PlatformCase):
    def setUp(self):
        super().setUp()
        customer = Customer.objects.create(organization=self.org, code='C-1', name='Blue Corp', address='1 Main St')
        self.quote = sales.create_quotation(self.org, self.admin, {'customer_id': customer.pk, 'lines': [
            {'description': 'Widget <b>', 'quantity': D('3'), 'unit_price': D('1500.50')}]})
        self.login('admin@acme.test')

    def test_every_layout_renders_the_same_document_and_escapes_text(self):
        for layout in ('modern', 'elegant', 'classic', 'basic'):
            page = self.client.get(f'/print/sales.quotation/{self.quote.pk}/?layout={layout}', HTTP_HOST='acme.localhost')
            self.assertEqual(page.status_code, 200)
            html = page.content.decode()
            self.assertIn(self.quote.number, html)
            self.assertIn(f'layout-{layout}', html)
            self.assertIn('Widget &lt;b&gt;', html)
            self.assertIn('Download PDF', html)

    def test_pdf_is_a_real_pdf_and_can_be_downloaded(self):
        reply = self.client.get(f'/core-api/print/sales.quotation/{self.quote.pk}/pdf/?layout=classic&download=1', HTTP_HOST='acme.localhost')
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.content[:4], b'%PDF')
        self.assertIn(f'attachment; filename="{self.quote.number}.pdf"', reply['Content-Disposition'])

    def test_company_default_layout_and_name_only(self):
        OrganizationSettings.objects.filter(organization=self.org).update(print_layout='elegant', print_show_logo=False, print_footer='Pay within 30 days')
        html = self.client.get(f'/print/sales.quotation/{self.quote.pk}/', HTTP_HOST='acme.localhost').content.decode()
        self.assertIn('layout-elegant', html)
        self.assertIn('Pay within 30 days', html)
        self.assertNotIn('<img class="logo"', html)
        self.assertIn('layout-modern', self.client.get(f'/print/sales.quotation/{self.quote.pk}/?layout=modern', HTTP_HOST='acme.localhost').content.decode())
        self.assertIn('layout-elegant', self.client.get(f'/print/sales.quotation/{self.quote.pk}/?layout=nonsense', HTTP_HOST='acme.localhost').content.decode())

    def test_other_companies_and_unknown_types_are_not_found(self):
        self.assertEqual(self.client.get('/print/sales.nothing/1/', HTTP_HOST='acme.localhost').status_code, 404)
        self.assertEqual(self.client.get('/print/sales.quotation/99999/', HTTP_HOST='acme.localhost').status_code, 404)
        make_org('rival')
        self.login('admin@rival.test', host='rival.localhost')
        self.assertEqual(self.client.get(f'/print/sales.quotation/{self.quote.pk}/', HTTP_HOST='rival.localhost').status_code, 404)
        self.assertEqual(self.client.get(f'/core-api/print/sales.quotation/{self.quote.pk}/pdf/', HTTP_HOST='rival.localhost').status_code, 404)

    def test_people_who_cannot_see_quotations_cannot_print_them(self):
        self.member('buyer@acme.test', [self.role('Buyer', ['procurement.vendor.view'])])
        self.login('buyer@acme.test')
        self.assertEqual(self.client.get(f'/print/sales.quotation/{self.quote.pk}/', HTTP_HOST='acme.localhost').status_code, 404)

    def test_amounts_follow_the_company_number_format(self):
        class Settings:
            currency, date_format = 'INR', 'DD/MM/YYYY'
            number_format = 'indian'
        self.assertEqual(Formatter(Settings).money(D('1234567.5')), '₹12,34,567.50')
        Settings.number_format, Settings.currency = 'european', 'EUR'
        self.assertEqual(Formatter(Settings).money(D('-1234.5')), '-€1.234,50')
        Settings.currency = 'USD'
        Settings.number_format = 'international'
        self.assertEqual(Formatter(Settings).money(D('1234.5')), '$1,234.50')
        self.assertEqual(Formatter(Settings).quantity(D('2.500')), '2.5')
