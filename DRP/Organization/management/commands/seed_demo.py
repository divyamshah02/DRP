from datetime import time, timedelta
from decimal import Decimal as D

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from Inventory.models import Category, Item, Warehouse
from Organization.models import Branch, Organization, TaxRate
from Procurement import services
from Procurement.models import Vendor

DEMO_PASSWORD = '12345'


class Command(BaseCommand):
    help = ('Fills the "acme" demo organization with sample vendors, tax rates and purchasing documents, and '
            f'sets the password of admin@acme.test to {DEMO_PASSWORD}. Development only. Safe to run twice.')

    def _ensure_buyer(self, organization, admin):
        """A limited account: raises requests and orders but cannot approve anything."""
        from AccessControl.models import Role
        from AccessControl.services import save_role
        from UserDetail.services import create_member

        permissions = [
            {'code': 'procurement.vendor.view'}, {'code': 'procurement.request.view', 'scope': 'own'},
            {'code': 'procurement.request.manage', 'scope': 'own'}, {'code': 'procurement.quotation.view'},
            {'code': 'procurement.quotation.manage'}, {'code': 'procurement.order.view'},
            {'code': 'procurement.order.manage'}, {'code': 'procurement.receipt.view'}, {'code': 'inventory.item.view'},
        ]
        role = Role.objects.filter(organization=organization, name='Buyer').first()
        if role is None:
            role = save_role(organization, admin, {'name': 'Buyer', 'description': 'Raises requests and orders, cannot approve',
                                                   'permissions': permissions})
        if not get_user_model().objects.filter(email='buyer@acme.test').exists():
            create_member(organization, admin, {'email': 'buyer@acme.test', 'password': 'Buyer@12345', 'first_name': 'Bina',
                                                'designation': 'Buyer', 'all_branches': True, 'role_ids': [role.pk]})

    def handle(self, *args, **options):
        organization = Organization.objects.filter(slug='acme').first()
        if organization is None:
            raise CommandError('The "acme" demo organization does not exist.')
        User = get_user_model()
        admin = User.objects.filter(email='admin@acme.test').first()
        if admin is None:
            raise CommandError('admin@acme.test does not exist.')
        admin.set_password(DEMO_PASSWORD)
        admin.save(update_fields=['password'])

        self._ensure_buyer(organization, admin)

        if Vendor.objects.filter(organization=organization).exists():
            self.stdout.write('Demo purchasing data already exists.')
        else:
            self._seed_purchasing(organization, admin)
        self._seed_sales(organization, admin)
        self._seed_returns(organization, admin)
        self._seed_workforce_books_and_production(organization, admin)
        self._seed_hr_extras(organization, admin)
        self._seed_platform(organization, admin)
        self._seed_tasks(organization, admin)

    def _seed_purchasing(self, organization, admin):
        today = timezone.localdate()
        hq = Branch.objects.get(organization=organization, code='HO')
        warehouse, _ = Warehouse.objects.get_or_create(organization=organization, code='MAIN',
                                                       defaults={'name': 'Main Store', 'branch': hq})
        packaging, _ = Category.objects.get_or_create(organization=organization, name='Packaging')
        raw, _ = Category.objects.get_or_create(organization=organization, name='Raw material')
        rod, _ = Item.objects.get_or_create(organization=organization, sku='STL-ROD-12',
                                            defaults={'name': 'Steel rod 12mm', 'category': raw, 'unit': 'pcs', 'reorder_level': 100})
        resin, _ = Item.objects.get_or_create(organization=organization, sku='RESIN-A',
                                              defaults={'name': 'Epoxy resin', 'category': raw, 'unit': 'kg', 'track_batches': True, 'reorder_level': 50})
        box, _ = Item.objects.get_or_create(organization=organization, sku='BOX-M',
                                            defaults={'name': 'Carton box medium', 'category': packaging, 'unit': 'pcs', 'reorder_level': 200})

        vat = TaxRate.objects.create(organization=organization, name='VAT 10%', rate=D('10'))
        TaxRate.objects.create(organization=organization, name='Zero rated', rate=D('0'))

        steel = Vendor.objects.create(organization=organization, code=services.next_vendor_code(organization),
                                      name='Northwind Steel Works', email='sales@northwind-steel.example', phone='+1 555 0142',
                                      tax_number='NW-882301', payment_terms_days=30, address='14 Foundry Road, Pittsburgh')
        pack = Vendor.objects.create(organization=organization, code=services.next_vendor_code(organization),
                                     name='Apex Packaging Co', email='orders@apex-pack.example', phone='+1 555 0177',
                                     payment_terms_days=15, address='220 Mill Lane, Dayton')
        chem = Vendor.objects.create(organization=organization, code=services.next_vendor_code(organization),
                                     name='Greenfield Chemicals', email='hello@greenfield-chem.example', payment_terms_days=45)
        services.save_contact(steel, {'name': 'Dana Whitfield', 'designation': 'Account manager', 'email': 'dana@northwind-steel.example',
                                      'phone': '+1 555 0143', 'is_primary': True})
        services.save_contact(steel, {'name': 'Marco Ruiz', 'designation': 'Dispatch', 'phone': '+1 555 0144'})
        services.save_contact(pack, {'name': 'Priya Nair', 'designation': 'Sales', 'email': 'priya@apex-pack.example', 'is_primary': True})

        # A request waiting for approval, and one already approved and ordered.
        waiting = services.create_request(organization, admin, {
            'purpose': 'Restock cartons for the March shipments', 'required_by': today + timedelta(days=14),
            'lines': [{'item_id': box.pk, 'quantity': D('500'), 'remarks': 'Medium size'}]})
        services.submit_request(waiting, admin)

        approved = services.create_request(organization, admin, {
            'purpose': 'Rods for the Q1 frame batch', 'required_by': today + timedelta(days=10),
            'lines': [{'item_id': rod.pk, 'quantity': D('400')}]})
        services.submit_request(approved, admin)
        services.decide_request(approved, admin, True, 'Within budget')
        draft_order = services.order_from_request(approved, admin, steel.pk)
        services.update_order(draft_order, admin, {'lines': [
            {'item_id': rod.pk, 'quantity': D('400'), 'unit_price': D('1.85'), 'tax_rate_id': vat.pk}]})

        # Quotations: one still open, one accepted and ordered.
        services.create_quotation(organization, admin, {
            'vendor_id': pack.pk, 'reference': 'AP-Q-2291', 'valid_until': today + timedelta(days=20),
            'lines': [{'item_id': box.pk, 'quantity': D('500'), 'unit_price': D('0.62'), 'tax_rate_id': vat.pk}]})
        accepted = services.create_quotation(organization, admin, {
            'vendor_id': chem.pk, 'reference': 'GC-0457',
            'lines': [{'item_id': resin.pk, 'quantity': D('120'), 'unit_price': D('8.40'), 'discount_percent': D('5'), 'tax_rate_id': vat.pk}]})
        services.decide_quotation(accepted, admin, True)
        resin_order = services.order_from_quotation(accepted, admin)
        services.update_order(resin_order, admin, {'expected_date': today + timedelta(days=6), 'delivery_warehouse_id': warehouse.pk})
        services.approve_order(resin_order, admin)

        # An order that is partly delivered, with one return, and one that is overdue.
        partial = services.create_order(organization, admin, {
            'vendor_id': steel.pk, 'reference': 'NW-5510', 'expected_date': today + timedelta(days=3),
            'delivery_warehouse_id': warehouse.pk,
            'lines': [{'item_id': rod.pk, 'quantity': D('500'), 'unit_price': D('1.80'), 'tax_rate_id': vat.pk}]})
        services.approve_order(partial, admin)
        receipt = services.create_receipt(organization, admin, {
            'purchase_order_id': partial.pk, 'delivery_note': 'DN-88123',
            'lines': [{'order_line_id': partial.lines.get().pk, 'quantity': D('300')}]})
        services.post_receipt(receipt, admin)
        returned = services.create_return(organization, admin, {
            'receipt_id': receipt.pk, 'reason': 'Bent rods, 20 pieces',
            'lines': [{'receipt_line_id': receipt.lines.get().pk, 'quantity': D('20')}]})
        services.post_return(returned, admin)

        overdue = services.create_order(organization, admin, {
            'vendor_id': pack.pk, 'expected_date': today - timedelta(days=4), 'delivery_warehouse_id': warehouse.pk,
            'lines': [{'item_id': box.pk, 'quantity': D('250'), 'unit_price': D('0.65'), 'tax_rate_id': vat.pk}]})
        services.approve_order(overdue, admin)

        self.stdout.write(self.style.SUCCESS('Demo purchasing data created for Acme Fabrication.'))

    def _seed_sales(self, organization, admin):
        from Inventory.models import Item, Warehouse
        from Organization.models import TaxRate
        from Sales import services as sales
        from Sales.models import Customer

        if Customer.objects.filter(organization=organization).exists():
            self.stdout.write('Demo sales data already exists.')
            return
        today = timezone.localdate()
        warehouse = Warehouse.objects.filter(organization=organization, code='MAIN').first()
        vat = TaxRate.objects.filter(organization=organization, name='VAT 10%').first()
        rod = Item.objects.filter(organization=organization, sku='STL-ROD-12').first()
        box = Item.objects.filter(organization=organization, sku='BOX-M').first()
        if rod and not rod.sale_price:
            rod.sale_price = D('2.60')
            rod.save(update_fields=['sale_price'])
        if box and not box.sale_price:
            box.sale_price = D('0.95')
            box.save(update_fields=['sale_price'])

        def customer(name, email, terms, **extra):
            return Customer.objects.create(organization=organization, code=sales.next_customer_code(organization),
                                           name=name, email=email, payment_terms_days=terms, **extra)

        bluebird = customer('Bluebird Fabrication', 'accounts@bluebird.example', 30, phone='+1 555 0210',
                            address='88 Harbor Way, Baltimore', tax_number='BB-440912')
        harlow = customer('Harlow & Sons', 'purchasing@harlow.example', 15, phone='+1 555 0233', address='9 Mill Street, Albany')
        customer('Greenway Retail', 'orders@greenway.example', 0)
        sales.save_contact(bluebird, {'name': 'Tomas Reyes', 'designation': 'Purchasing lead', 'email': 'tomas@bluebird.example',
                                      'phone': '+1 555 0211', 'is_primary': True})
        sales.save_contact(harlow, {'name': 'Edith Harlow', 'designation': 'Owner', 'is_primary': True})

        def line(item, quantity, price=None, **extra):
            return {'item_id': item.pk, 'quantity': D(quantity), 'unit_price': D(price or item.sale_price),
                    'tax_rate_id': vat.pk if vat else None, **extra}

        # Quotations: one still a draft, one sent, one accepted and turned into an order.
        sales.create_quotation(organization, admin, {
            'customer_id': harlow.pk, 'valid_until': today + timedelta(days=21), 'lines': [line(box, '300')]})
        sent = sales.create_quotation(organization, admin, {
            'customer_id': bluebird.pk, 'reference': 'RFQ-3381', 'valid_until': today + timedelta(days=14), 'lines': [line(rod, '120')]})
        sales.send_quotation(sent, admin)
        accepted = sales.create_quotation(organization, admin, {
            'customer_id': bluebird.pk, 'reference': 'RFQ-3302', 'lines': [line(rod, '60', '2.50', discount_percent=D('5'))]})
        sales.send_quotation(accepted, admin)
        sales.decide_quotation(accepted, admin, True)
        draft_order = sales.order_from_quotation(accepted, admin)
        sales.update_order(draft_order, admin, {'delivery_date': today + timedelta(days=9)})

        # An order that has been partly delivered and invoiced, with a payment against the invoice.
        big = sales.create_order(organization, admin, {
            'customer_id': bluebird.pk, 'reference': 'BB-PO-7714', 'delivery_date': today + timedelta(days=5),
            'warehouse_id': warehouse.pk if warehouse else None, 'lines': [line(rod, '200')]})
        sales.confirm_order(big, admin)
        delivery = sales.create_delivery(organization, admin, {
            'sales_order_id': big.pk, 'transport': 'Truck RT-204',
            'lines': [{'order_line_id': big.lines.get().pk, 'quantity': D('120')}]})
        sales.post_delivery(delivery, admin)
        invoice = sales.create_invoice(organization, admin, {
            'sales_order_id': big.pk, 'lines': [{'order_line_id': big.lines.get().pk, 'quantity': D('120')}]})
        sales.issue_invoice(invoice, admin)
        sales.record_payment(invoice, admin, {'amount': D('150'), 'method': 'bank', 'reference': 'TRF-90412'})

        # A fully delivered and invoiced order whose invoice is overdue.
        late = sales.create_order(organization, admin, {
            'customer_id': harlow.pk, 'order_date': today - timedelta(days=40), 'warehouse_id': warehouse.pk if warehouse else None,
            'lines': [line(rod, '30')]})
        sales.confirm_order(late, admin)
        sales.post_delivery(sales.create_delivery(organization, admin, {
            'sales_order_id': late.pk, 'delivery_date': today - timedelta(days=38),
            'lines': [{'order_line_id': late.lines.get().pk, 'quantity': D('30')}]}), admin)
        overdue = sales.create_invoice(organization, admin, {
            'sales_order_id': late.pk, 'invoice_date': today - timedelta(days=35),
            'lines': [{'order_line_id': late.lines.get().pk, 'quantity': D('30')}]})
        sales.issue_invoice(overdue, admin)

        # A stand-alone invoice for a service.
        service = sales.create_invoice(organization, admin, {
            'customer_id': harlow.pk, 'lines': [{'description': 'On-site installation', 'unit': 'day', 'quantity': D('2'),
                                                'unit_price': D('420'), 'tax_rate_id': vat.pk if vat else None}]})
        sales.issue_invoice(service, admin)

        self.stdout.write(self.style.SUCCESS('Demo sales data created for Acme Fabrication.'))

    def _seed_returns(self, organization, admin):
        from Sales import services as sales
        from Sales.models import Delivery, SalesInvoice, SalesReturn

        if SalesReturn.objects.filter(organization=organization).exists():
            return
        delivery = Delivery.objects.filter(organization=organization, status=Delivery.POSTED, transport='Truck RT-204').first()
        invoice = SalesInvoice.objects.filter(organization=organization, sales_order=delivery.sales_order).first() if delivery else None
        if delivery is None or invoice is None:
            return
        record = sales.create_return(organization, admin, {
            'delivery_id': delivery.pk, 'reason': 'Rods bent in transit',
            'lines': [{'delivery_line_id': delivery.lines.get().pk, 'quantity': D('10')}]})
        sales.post_return(record, admin)
        note = sales.create_credit_note(organization, admin, {
            'invoice_id': invoice.pk, 'sales_return_id': record.pk, 'reason': 'Rods bent in transit',
            'lines': [{'invoice_line_id': invoice.lines.get().pk, 'quantity': D('10')}]})
        sales.issue_credit_note(note, admin)
        self.stdout.write(self.style.SUCCESS('Demo sales return and credit note created.'))

    def _seed_workforce_books_and_production(self, organization, admin):
        """Switches Finance, HR and Production on for Acme and adds a believable month of activity."""
        from datetime import date

        from Finance import services as books
        from Finance.models import Account
        from HR import services as hr
        from HR.models import Attendance, Employee, Holiday, LeaveType
        from Inventory import services as stock
        from Inventory.models import Item, Warehouse
        from Organization.models import Department
        from Organization.services import set_module_enabled
        from Production import services as production

        if Employee.objects.filter(organization=organization).exists():
            return
        for key in ('finance', 'hr', 'production'):
            set_module_enabled(organization, key, True)          # Finance posts the documents that already exist
        today = timezone.localdate()

        # ---- HR
        departments = {name: Department.objects.get_or_create(organization=organization, code=code, defaults={'name': name})[0]
                       for name, code in (('Operations', 'OPS'), ('Sales', 'SAL'), ('Administration', 'ADM'))}
        people = [('Asha', 'Rao', 'Operations Director', 'Operations', '5200.00', date(2024, 2, 1)),
                  ('Ben', 'Cole', 'Production Supervisor', 'Operations', '3400.00', date(2024, 9, 16)),
                  ('Cara', 'Lopez', 'Sales Executive', 'Sales', '3100.00', date(2025, 4, 7)),
                  ('Dev', 'Nair', 'Accountant', 'Administration', '3600.00', date(2025, 8, 1)),
                  ('Elena', 'Fox', 'Machine Operator', 'Operations', '2500.00', date(2026, 3, 2))]
        employees = []
        for first, last, role, department, salary, joined in people:
            employees.append(Employee.objects.create(
                organization=organization, code=hr.next_employee_code(organization), first_name=first, last_name=last,
                designation=role, department=departments[department], hire_date=joined, basic_salary=D(salary),
                email=f'{first.lower()}@acme.example', bank_name='First Harbor Bank', bank_account=f'00{joined.year}{len(employees)}771'))
        employees[0].user = admin
        employees[0].save(update_fields=['user'])

        annual = LeaveType.objects.create(organization=organization, name='Annual leave', annual_days=D('18'), paid=True)
        LeaveType.objects.create(organization=organization, name='Sick leave', annual_days=D('10'), paid=True)
        unpaid = LeaveType.objects.create(organization=organization, name='Unpaid leave', annual_days=D('0'), paid=False)
        for day, name in ((date(today.year, 12, 25), 'Christmas Day'), (date(today.year + 1, 1, 1), "New Year's Day"), (date(today.year, 11, 26), 'Founders Day')):
            Holiday.objects.get_or_create(organization=organization, holiday_date=day, defaults={'name': name})

        # Last month: a little leave, then payroll
        first_of_month = today.replace(day=1)
        last_month_end = first_of_month - timedelta(days=1)
        last_month_start = last_month_end.replace(day=1)
        days = hr.working_dates(organization, last_month_start, last_month_end)
        leave = hr.create_leave(organization, admin, {'employee_id': employees[2].pk, 'leave_type_id': unpaid.pk,
                                                      'start_date': days[8], 'end_date': days[9], 'reason': 'Family matter'})
        hr.approve_leave(leave, admin, 'Approved')
        Attendance.objects.create(organization=organization, employee=employees[1], work_date=days[4], status=Attendance.ABSENT, notes='Unwell')
        run = hr.generate_payroll(organization, admin, {'year': last_month_end.year, 'month': last_month_end.month, 'pay_date': last_month_end})
        line = run.lines.get(employee=employees[0])
        hr.update_payroll(run, admin, {'lines': [{'id': line.pk, 'allowances': D('250'), 'other_deductions': D('120'), 'notes': 'Year-end bonus, tax withheld'}]})
        hr.approve_payroll(run, admin)
        hr.pay_payroll(run, admin, {'payment_date': last_month_end, 'method': 'bank'})

        # This month: a pending request and the last few days of attendance
        upcoming = hr.working_dates(organization, today + timedelta(days=3), today + timedelta(days=30))
        if len(upcoming) > 3:
            hr.create_leave(organization, admin, {'employee_id': employees[3].pk, 'leave_type_id': annual.pk,
                                                  'start_date': upcoming[1], 'end_date': upcoming[3], 'reason': 'Holiday trip'})
        recent = [d for d in hr.working_dates(organization, today - timedelta(days=9), today)][-5:]
        for day in recent:
            hr.save_day(organization, admin, day, [{'employee_id': e.pk, 'status': 'present', 'check_in': time(9, 0), 'check_out': time(17, 30)}
                                                    for e in employees if hr.day_sheet(organization, day) and e.hire_date <= day])
        if recent:
            hr.save_day(organization, admin, recent[-1], [{'employee_id': employees[4].pk, 'status': 'absent', 'notes': 'Called in sick'}])

        # ---- Finance: opening capital, rent, a bill that is paid and one that is overdue
        capital = books.create_journal(organization, admin, {'journal_date': today - timedelta(days=60), 'memo': 'Opening capital', 'lines': [
            {'account_id': Account.objects.get(organization=organization, code='1010').pk, 'debit': D('60000')},
            {'account_id': Account.objects.get(organization=organization, code='3000').pk, 'credit': D('60000')}]})
        books.post_draft_journal(capital, admin)
        rent_account = Account.objects.get(organization=organization, code='6200').pk
        office_account = Account.objects.get(organization=organization, code='6300').pk
        bank = Account.objects.get(organization=organization, code='1010').pk
        rent = books.post_bill(books.create_bill(organization, admin, {
            'supplier': 'Harbor Properties', 'reference': 'RENT-DEC', 'bill_date': today - timedelta(days=8), 'due_date': today + timedelta(days=7),
            'lines': [{'description': 'Workshop rent, December', 'account_id': rent_account, 'amount': D('2400')}]}), admin)
        books.record_bill_payment(rent, admin, {'amount': D('1000'), 'paid_from_id': bank, 'payment_date': today - timedelta(days=2), 'reference': 'TRF-5521'})
        books.post_bill(books.create_bill(organization, admin, {
            'supplier': 'Paperline Supplies', 'reference': 'PL-8812', 'bill_date': today - timedelta(days=50), 'due_date': today - timedelta(days=20),
            'lines': [{'description': 'Printer paper and toner', 'account_id': office_account, 'amount': D('310'), 'tax_amount': D('31')}]}), admin)

        # ---- Production: two recipes and three work orders
        warehouse = Warehouse.objects.filter(organization=organization, code='MAIN').first()
        rod = Item.objects.filter(organization=organization, sku='STL-ROD-12').first()
        box = Item.objects.filter(organization=organization, sku='BOX-M').first()
        if warehouse is None or rod is None or box is None:
            return
        assembly = Item.objects.create(organization=organization, sku='ASM-ROD', name='Rod assembly', unit='pcs', sale_price=D('14.50'))
        kit = Item.objects.create(organization=organization, sku='KIT-ROD', name='Boxed rod kit', unit='pcs', sale_price=D('16.90'))
        bom = production.create_bom(organization, admin, {'name': 'Rod assembly', 'item_id': assembly.pk, 'output_quantity': D('1'),
                                                           'lines': [{'item_id': rod.pk, 'quantity': D('4'), 'scrap_percent': D('2.5')}]})
        kit_bom = production.create_bom(organization, admin, {'name': 'Boxed rod kit', 'item_id': kit.pk, 'output_quantity': D('1'), 'lines': [
            {'item_id': assembly.pk, 'quantity': D('1')}, {'item_id': box.pk, 'quantity': D('1')}]})
        base = {'source_warehouse_id': warehouse.pk, 'target_warehouse_id': warehouse.pk}

        done = production.create_work_order(organization, admin, {**base, 'bom_id': bom.pk, 'quantity': D('12'), 'planned_start': today - timedelta(days=6),
                                                                   'due_date': today - timedelta(days=2), 'reference': 'Stock build'})
        production.release_work_order(done, admin)
        production.issue_materials(done, admin, {})
        production.record_output(done, admin, {'quantity': D('11'), 'scrap': D('1')})
        production.complete_work_order(done, admin)

        running = production.create_work_order(organization, admin, {**base, 'bom_id': bom.pk, 'quantity': D('20'), 'planned_start': today - timedelta(days=1),
                                                                      'due_date': today - timedelta(days=1), 'reference': 'SO for Bluebird'})
        production.release_work_order(running, admin)
        part = running.lines.first()
        production.issue_materials(running, admin, {'lines': [{'line_id': part.pk, 'quantity': D('40')}]})

        waiting = production.create_work_order(organization, admin, {**base, 'bom_id': kit_bom.pk, 'quantity': D('8'), 'planned_start': today + timedelta(days=2),
                                                                      'due_date': today + timedelta(days=9)})
        production.release_work_order(waiting, admin)
        self.stdout.write(self.style.SUCCESS('Demo Finance, HR and Production data created.'))

    def _seed_hr_extras(self, organization, admin):
        """Pay components, identity document types, richer employee profiles and a few company assets."""
        from datetime import date

        from HR import services as hr
        from HR.models import (
            Asset, AssetCategory, Employee, IdentityType, SalaryComponent,
        )

        if Asset.objects.filter(organization=organization).exists() or not Employee.objects.filter(organization=organization).exists():
            return
        today = timezone.localdate()
        SalaryComponent.objects.get_or_create(organization=organization, name='Housing allowance', defaults={
            'kind': 'earning', 'calculation': 'percent_basic', 'value': D('10'), 'applies_to_all': True})
        SalaryComponent.objects.get_or_create(organization=organization, name='Meal allowance', defaults={
            'kind': 'earning', 'calculation': 'fixed', 'value': D('120')})
        SalaryComponent.objects.get_or_create(organization=organization, name='Income tax', defaults={
            'kind': 'deduction', 'calculation': 'percent_gross', 'value': D('8'), 'applies_to_all': True})
        SalaryComponent.objects.get_or_create(organization=organization, name='Pension contribution', defaults={
            'kind': 'deduction', 'calculation': 'percent_basic', 'value': D('3'), 'applies_to_all': True})
        for name, expiry in (('National ID', False), ('Passport', True), ('Work permit', True)):
            IdentityType.objects.get_or_create(organization=organization, name=name, defaults={'requires_expiry': expiry})

        people = {e.first_name: e for e in Employee.objects.filter(organization=organization)}
        profile = {
            'Asha': {'date_of_birth': date(1988, 3, 14), 'marital_status': 'married', 'blood_group': 'O+', 'spouse_name': 'Rohan Rao',
                     'personal_phone': '+1 555 0141', 'address': '12 Orchard Lane, Baltimore', 'permanent_address': '12 Orchard Lane, Baltimore',
                     'bank_branch': 'Harbor Street', 'bank_code': 'FHB00412'},
            'Ben': {'date_of_birth': date(1991, 9, 2), 'marital_status': 'single', 'personal_phone': '+1 555 0152', 'reporting_to': 'Asha'},
            'Cara': {'date_of_birth': date(1994, 11, 21), 'personal_phone': '+1 555 0163', 'reporting_to': 'Asha'},
        }
        for first, values in profile.items():
            employee = people.get(first)
            if employee is None:
                continue
            for field, value in values.items():
                setattr(employee, field, people[value] if field == 'reporting_to' else value)
            employee.save()
        if 'Asha' in people:
            hr.save_emergency_contact(people['Asha'], {'name': 'Rohan Rao', 'relationship': 'Spouse', 'phone': '+1 555 0142', 'is_primary': True})
            hr.save_emergency_contact(people['Asha'], {'name': 'Meera Rao', 'relationship': 'Sister', 'phone': '+1 555 0143'})
        if 'Ben' in people:
            hr.save_emergency_contact(people['Ben'], {'name': 'Lena Cole', 'relationship': 'Mother', 'phone': '+1 555 0153', 'is_primary': True})
            hr.set_employee_components(people['Ben'], admin, [{'component_id': SalaryComponent.objects.get(organization=organization, name='Meal allowance').pk, 'enabled': True}])

        laptops, phones, vehicles = (AssetCategory.objects.get_or_create(organization=organization, name=name)[0] for name in ('Laptop', 'Mobile phone', 'Vehicle'))
        bought = today - timedelta(days=200)
        make = lambda **kw: hr.create_asset(organization, admin, kw)
        macbook = make(name='MacBook Pro 14"', category_id=laptops.pk, serial_number='C02XK1AAJGH5', make_model='Apple MacBook Pro 14', purchase_cost=D('1999'),
                       purchase_date=bought, warranty_until=today + timedelta(days=165))
        thinkpad = make(name='ThinkPad T14', category_id=laptops.pk, serial_number='PF3K88ZQ', make_model='Lenovo ThinkPad T14', purchase_cost=D('1250'),
                        purchase_date=bought, warranty_until=today + timedelta(days=90))
        iphone = make(name='iPhone 15', category_id=phones.pk, serial_number='F2LXK0MNP1', make_model='Apple iPhone 15', purchase_cost=D('799'), purchase_date=bought)
        make(name='Galaxy S23', category_id=phones.pk, serial_number='R5CT90XZ1Q', make_model='Samsung Galaxy S23', purchase_cost=D('699'), purchase_date=bought,
             warranty_until=today - timedelta(days=20))
        van = make(name='Delivery van', category_id=vehicles.pk, serial_number='VAN-8821', make_model='Ford Transit', purchase_cost=D('28500'), purchase_date=bought - timedelta(days=300))
        for asset, who, back_days in ((macbook, 'Asha', 190), (thinkpad, 'Ben', 120), (iphone, 'Asha', 150)):
            if who in people:
                hr.assign_asset(asset, admin, {'employee_id': people[who].pk, 'movement_date': today - timedelta(days=back_days), 'condition': 'New'})
        if 'Ben' in people and 'Cara' in people:
            hr.transfer_asset(thinkpad, admin, {'employee_id': people['Cara'].pk, 'movement_date': today - timedelta(days=40), 'notes': 'Moved with the sales team', 'condition': 'Good'})
        hr.send_to_repair(van, admin, {'movement_date': today - timedelta(days=6), 'notes': 'Gearbox service'})
        self.stdout.write(self.style.SUCCESS('Demo HR profiles, pay components and assets created.'))

    def _seed_platform(self, organization, admin):
        """An approval workflow with one request waiting, a document in the library and the first reminders."""
        from django.core.files.uploadedfile import SimpleUploadedFile

        from AccessControl.models import Role
        from Core import approvals, files
        from Core.models import ApprovalFlow
        from Core.notifications import send_reminders
        from Procurement import services as procurement
        from Procurement.models import Vendor
        from django.contrib.auth import get_user_model

        if ApprovalFlow.objects.filter(organization=organization).exists():
            return
        approver_role = Role.objects.filter(organization=organization, name='Administrator').first()
        buyer = get_user_model().objects.filter(email='buyer@acme.test').first()
        vendor = Vendor.objects.filter(organization=organization).first()
        if approver_role is None or buyer is None or vendor is None:
            return
        approvals.save_flow(organization, {'name': 'Large purchase orders', 'doc_type': 'procurement.order', 'min_amount': D('1000'),
                                           'steps': [{'role_id': approver_role.pk}]})
        order = procurement.create_order(organization, buyer, {
            'vendor_id': vendor.pk, 'notes': 'Quarterly restock',
            'lines': [{'description': 'Steel plate 6mm', 'unit': 'sheet', 'quantity': D('30'), 'unit_price': D('52')}]})
        approvals.submit(organization, buyer, 'procurement.order', order.pk, 'Needed before month end.')
        files.upload_file(organization, admin, {'title': 'Employee handbook', 'category': 'Policies', 'description': 'Working hours, leave and conduct.'},
                          SimpleUploadedFile('handbook.txt', b'Welcome to the company.\nWorking hours are 9 to 5.\n', content_type='text/plain'))
        send_reminders(organization)
        self.stdout.write(self.style.SUCCESS('Demo workflow, library document and reminders created.'))

    def _seed_tasks(self, organization, admin):
        """A few tasks about real records, one of them overdue."""
        from datetime import timedelta

        from django.utils import timezone

        from Core import tasks
        from Core.models import Task
        from Procurement.models import PurchaseOrder, Vendor

        if Task.objects.filter(organization=organization).exists():
            return
        today = timezone.localdate()
        vendor = Vendor.objects.filter(organization=organization).first()
        order = PurchaseOrder.objects.filter(organization=organization).order_by('-id').first()
        links = ([{'type': 'procurement-api/vendors', 'id': vendor.pk}] if vendor else []) + ([{'type': 'procurement-api/orders', 'id': order.pk}] if order else [])
        tasks.create_task(organization, admin, {'title': 'Confirm delivery dates with the vendor', 'priority': 'high', 'due_date': today - timedelta(days=1),
                                                'description': 'The steel plate order is needed before month end. Ask for a firm date.', 'assignee_ids': [admin.pk], 'links': links})
        tasks.create_task(organization, admin, {'title': 'Review the quarterly stock count', 'priority': 'normal', 'due_date': today + timedelta(days=5),
                                                'assignee_ids': [admin.pk]})
        self.stdout.write(self.style.SUCCESS('Demo tasks created.'))
