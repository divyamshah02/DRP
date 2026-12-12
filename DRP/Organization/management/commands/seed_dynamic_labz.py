"""Builds the Dynamic Labz demo company: eight months of believable trading in a lab-instrument factory.

Everything is created through the same services the screens use, so stock, ledgers, payables, receivables,
payroll and the books all agree with each other. Dates are set to the past; the newest documents are still open.

  python manage.py seed_dynamic_labz

Development and demo only. The admin signs in as admin@dynamiclabz.net with the password 12345."""
import random
from collections import defaultdict
from datetime import date, time, timedelta
from decimal import Decimal as D
from math import ceil

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from Organization.dynamic_labz_data import (
    BRANCHES, CATEGORIES, COMPANY, CUSTOMERS, DEPARTMENTS, FINISHED, PEOPLE, QUARTERLY, RAW, RECIPES, RECURRING, TAX_RATES, VENDORS, WAREHOUSES)
from Organization.models import Branch, Department, Organization, OrganizationSettings, TaxRate
from Organization.services import create_organization
from utils.exceptions import ServiceError

DEMO_PASSWORD = '12345'
MEMBER_PASSWORD = 'Demo@12345'
ZERO = D('0')


def money(value):
    return D(value).quantize(D('0.01'))


class Command(BaseCommand):
    help = 'Creates the "Dynamic Labz" demo company with eight months of purchasing, production, sales, HR and accounting. Development only.'

    # ------------------------------------------------------------------ entry
    def handle(self, *args, **options):
        if Organization.objects.filter(slug=COMPANY['slug']).exists():
            raise CommandError('Dynamic Labz already exists. Delete it first if you want to build it again.')
        self.rng = random.Random(2026)
        self.today = timezone.localdate()
        self.problems = []
        with transaction.atomic():
            self.company()
            self.masters()
            self.people()
            self.history()
            self.hr_history()
            self.finish()
            self.backdate()
        self.stdout.write(self.style.SUCCESS('Dynamic Labz is ready: admin@dynamiclabz.net / ' + DEMO_PASSWORD))
        for line in self.problems[:40]:
            self.stdout.write(self.style.WARNING('  skipped: ' + line))
        if len(self.problems) > 40:
            self.stdout.write(self.style.WARNING(f'  ... and {len(self.problems) - 40} more'))

    def attempt(self, label, fn, *args, **kwargs):
        """Runs one step; a business-rule refusal is noted and the story carries on."""
        try:
            with transaction.atomic():
                return fn(*args, **kwargs)
        except ServiceError as error:
            self.problems.append(f'{label}: {error}')
            return None

    # ------------------------------------------------------------- the company
    def company(self):
        User = get_user_model()
        modules = ['procurement', 'inventory', 'sales', 'production', 'hr', 'finance']
        self.org, self.admin = create_organization(
            name=COMPANY['name'], slug=COMPANY['slug'], admin_email='admin@dynamiclabz.net', admin_password='Dy-Labz-Temp-2026!', admin_first_name='Rahul',
            email=COMPANY['email'], contact_number=COMPANY['phone'], module_keys=modules, plan_name='Complete Business ERP')
        self.admin.last_name = 'Mehta'
        self.admin.set_password(DEMO_PASSWORD)
        self.admin.save()
        org = self.org
        org.legal_name = COMPANY['legal_name']
        org.save()
        settings = OrganizationSettings.objects.get(organization=org)
        for field, value in dict(currency='INR', timezone='Asia/Kolkata', date_format='DD/MM/YYYY', number_format='indian', fiscal_year_start_month=4,
                                 address=COMPANY['address'], city=COMPANY['city'], state=COMPANY['state'], country=COMPANY['country'],
                                 postal_code=COMPANY['postal_code'], tax_id=COMPANY['tax_id'], website=COMPANY['website'],
                                 print_footer=COMPANY['footer'], print_layout='modern').items():
            setattr(settings, field, value)
        settings.save()
        from HR.models import HRSettings
        hr_settings, _ = HRSettings.objects.get_or_create(organization=org)
        hr_settings.weekly_off_days = [6]
        hr_settings.save()

        self.hq = Branch.objects.get(organization=org, code='HO')
        self.hq.name, self.hq.address, self.hq.city, self.hq.state, self.hq.country = 'Head Office, Paldi', COMPANY['address'], 'Ahmedabad', 'Gujarat', 'India'
        self.hq.save()
        self.branches = {'HO': self.hq}
        for code, name, address, city in BRANCHES:
            self.branches[code] = Branch.objects.create(organization=org, code=code, name=name, address=address, city=city, state='Gujarat', country='India')
        self.departments = {code: Department.objects.create(organization=org, code=code, name=name) for code, name in DEPARTMENTS}
        self.taxes = {name: TaxRate.objects.create(organization=org, name=name, rate=D(rate)) for name, rate in TAX_RATES}
        # Not every standard role has been added yet, so the Standard roles list still has something to offer.
        from AccessControl.models import Role
        from Core.models import AuditEntry
        Role.objects.filter(organization=org, name__in=['Auditor (read only)', 'Payroll officer', 'Team lead', 'Dispatch coordinator', 'Purchase approver', 'HR executive']).delete()
        AuditEntry.objects.filter(organization=org, summary__startswith='Deleted role').delete()
        self.stdout.write('Company, branches and departments created.')

    # ------------------------------------------------------------ master data
    def masters(self):
        from Inventory.models import Category, Item, Warehouse
        from Procurement import services as procurement
        from Procurement.models import Vendor
        from Production import services as production
        from Sales import services as sales
        from Sales.models import Customer

        org, admin, rng = self.org, self.admin, self.rng
        self.wh = {code: Warehouse.objects.create(organization=org, code=code, name=name, branch=self.branches[branch])
                   for code, name, branch in WAREHOUSES}
        categories = {name: Category.objects.create(organization=org, name=name) for name in CATEGORIES}
        gst = self.taxes['GST 18%']
        self.items = {}
        usage = defaultdict(D)
        for fg, recipe in RECIPES.items():
            for raw, qty in recipe:
                usage[raw] += D(qty) * D(FINISHED[fg][4])
        for sku, (name, category, unit, price, reorder, vendor) in RAW.items():
            # Re-order level: about a third of a month's use, so a few items run low at the end of the story.
            level = max(D(reorder), (usage[sku] * D('0.34')).quantize(D('1')))
            self.items[sku] = Item.objects.create(organization=org, sku=sku, name=name, category=categories[category], unit=unit, reorder_level=level)
        for sku, (name, category, price, reorder, _) in FINISHED.items():
            self.items[sku] = Item.objects.create(organization=org, sku=sku, name=name, category=categories[category], unit='pcs',
                                                  sale_price=D(price), reorder_level=D(reorder),
                                                  description='Calibrated and tested before dispatch. 12 months warranty.')

        self.vendors, self.vendor_key = {}, {}
        for key, (name, city, gstin, terms, domain, contact, designation) in VENDORS.items():
            vendor = Vendor.objects.create(organization=org, code=procurement.next_vendor_code(org), name=name, email=f'accounts@{domain}', phone=self._phone(),
                                           tax_number=gstin, payment_terms_days=terms, address=f'{rng.randint(11, 480)}, Industrial Estate, {city}')
            procurement.save_contact(vendor, {'name': contact, 'designation': designation, 'email': f'{contact.split()[0].lower()}@{domain}', 'phone': self._phone(), 'is_primary': True})
            self.vendors[key] = vendor
        self.customers, self.customer_meta = [], {}
        for name, city, state, gstin, terms, weight, discount, contact, designation in CUSTOMERS:
            domain = ''.join(c for c in name.lower().split(' ')[0] if c.isalpha()) + '.in'
            customer = Customer.objects.create(
                organization=org, code=sales.next_customer_code(org), name=name, email=f'purchase@{domain}', phone=self._phone(), tax_number=gstin,
                payment_terms_days=terms, address=f'{rng.randint(2, 320)}, {rng.choice(["Science Park Road", "Ring Road", "University Area", "MIDC Estate", "Station Road"])}, {city}, {state}',
                shipping_address=f'Receiving dock, {rng.randint(2, 99)} {rng.choice(["Research Campus", "Industrial Area", "Lab Complex"])}, {city}, {state}')
            sales.save_contact(customer, {'name': contact, 'designation': designation, 'email': f'{contact.split()[-1].lower().strip(".")}@{domain}', 'phone': self._phone(), 'is_primary': True})
            self.customers.append(customer)
            self.customer_meta[customer.pk] = {'weight': weight, 'discount': discount, 'reseller': weight >= 8, 'slow': name.split()[0] in ('Orion', 'Pinnacle', 'Coastal')}

        self.boms = {}
        for fg, recipe in RECIPES.items():
            self.boms[fg] = production.create_bom(org, admin, {
                'name': FINISHED[fg][0], 'item_id': self.items[fg].pk, 'output_quantity': D('1'),
                'lines': [{'item_id': self.items[raw].pk, 'quantity': D(qty), 'scrap_percent': D('1.5') if raw in ('SS-304-12', 'SLD-WIRE', 'PNT-PWD') else ZERO}
                          for raw, qty in recipe]})
        self.gst = gst
        self.stdout.write('Items, vendors, customers and bills of materials created.')

    def _phone(self):
        return f'+91 {self.rng.choice(["98", "99", "97", "93", "90", "79"])}{self.rng.randint(10, 99)} {self.rng.randint(10000, 99999)}'

    # ----------------------------------------------------------------- people
    def people(self):
        from AccessControl.models import Role
        from HR import services as hr
        from HR.models import Employee, IdentityType, LeaveType, SalaryComponent
        from UserDetail.services import create_member

        org, admin, rng = self.org, self.admin, self.rng
        roles = {r.name: r for r in Role.objects.filter(organization=org)}
        self.users, self.employees = {}, {}
        for first, last, designation, dept, salary, (y, m, d), role in PEOPLE:
            user = None
            if role == 'Administrator':
                user = admin
            elif role:
                user = create_member(org, admin, {'email': f'{first.lower()}.{last.lower()}@dynamiclabz.net', 'password': MEMBER_PASSWORD, 'first_name': first, 'last_name': last,
                                                  'designation': designation, 'all_branches': True, 'role_ids': [roles[role].pk]})
                user = user if hasattr(user, 'pk') and not hasattr(user, 'user') else getattr(user, 'user', user)
            employee = Employee.objects.create(
                organization=org, code=hr.next_employee_code(org), first_name=first, last_name=last, designation=designation, department=self.departments[dept],
                hire_date=date(y, m, d), basic_salary=D(salary), email=f'{first.lower()}.{last.lower()}@dynamiclabz.net', phone=self._phone(),
                branch=self.branches['NRD'] if dept in ('PRD', 'STO', 'QLT') else self.hq, user=user,
                bank_name=rng.choice(['Axis Bank', 'HDFC Bank', 'State Bank of India', 'ICICI Bank']), bank_account=f'{rng.randint(10**11, 10**12 - 1)}',
                address=f'{rng.randint(4, 220)}, {rng.choice(["Satellite", "Vastrapur", "Naranpura", "Maninagar", "Bopal", "Gota"])}, Ahmedabad')
            self.employees[first] = employee
            if user is not None:
                self.users[first] = user
        for first, boss in (('Hetal', 'Rahul'), ('Vikram', 'Rahul'), ('Nisha', 'Rahul'), ('Mehul', 'Rahul'), ('Pooja', 'Rahul'), ('Imran', 'Vikram'), ('Jignesh', 'Vikram'),
                            ('Dinesh', 'Jignesh'), ('Ramesh', 'Jignesh'), ('Arjun', 'Jignesh'), ('Sunita', 'Aditi'), ('Aditi', 'Vikram'), ('Karan', 'Nisha'),
                            ('Priyanka', 'Nisha'), ('Kavita', 'Mehul'), ('Ritu', 'Imran')):
            self.employees[first].reporting_to = self.employees[boss]
            self.employees[first].save(update_fields=['reporting_to'])

        for name, kind, calc, value, everyone in (('House rent allowance', 'earning', 'percent_basic', 40, True), ('Conveyance allowance', 'earning', 'fixed', 1600, True),
                                                  ('Production incentive', 'earning', 'fixed', 1500, False), ('Provident fund (employee)', 'deduction', 'percent_basic', 12, True),
                                                  ('Professional tax', 'deduction', 'fixed', 200, True)):
            SalaryComponent.objects.create(organization=org, name=name, kind=kind, calculation=calc, value=D(value), applies_to_all=everyone)
        incentive = SalaryComponent.objects.get(organization=org, name='Production incentive')
        for first in ('Vikram', 'Jignesh', 'Dinesh', 'Ramesh', 'Arjun'):
            hr.set_employee_components(self.employees[first], admin, [{'component_id': incentive.pk, 'enabled': True}])
        self.leave_types = {name: LeaveType.objects.create(organization=org, name=name, annual_days=D(days), paid=paid)
                            for name, days, paid in (('Casual leave', 12, True), ('Sick leave', 8, True), ('Privilege leave', 15, True), ('Unpaid leave', 0, False))}
        for name, expiry in (('Aadhaar', False), ('PAN', False), ('Passport', True), ('Driving licence', True)):
            IdentityType.objects.create(organization=org, name=name, requires_expiry=expiry)
        self.stdout.write('People, users and pay rules created.')

    # ------------------------------------------------------------- the story
    HOLIDAYS = [((2026, 4, 14), 'Dr. Ambedkar Jayanti'), ((2026, 5, 1), 'Gujarat Foundation Day'), ((2026, 8, 15), 'Independence Day'),
                ((2026, 9, 14), 'Ganesh Chaturthi'), ((2026, 10, 2), 'Gandhi Jayanti'), ((2026, 10, 20), 'Dussehra'), ((2026, 11, 9), 'Diwali'),
                ((2026, 11, 10), 'Gujarati New Year'), ((2026, 12, 25), 'Christmas Day'), ((2027, 1, 1), "New Year's Day"), ((2027, 1, 26), 'Republic Day')]

    def blocks(self):
        """One block per month, from eight months ago to today: (first day, last day we can act on, real month end)."""
        year, month = self.today.year, self.today.month - 8
        while month <= 0:
            month, year = month + 12, year - 1
        cursor, out = date(year, month, 1), []
        while cursor <= self.today:
            following = (cursor.replace(day=28) + timedelta(days=4)).replace(day=1)
            out.append((cursor, min(following - timedelta(days=1), self.today), following - timedelta(days=1)))
            cursor = following
        return out

    def wd(self, day):
        """The same day, or the next one people are at work."""
        off = {date(*d) for d, _ in self.HOLIDAYS}
        while day.weekday() == 6 or day in off:
            day += timedelta(days=1)
        return day

    def on_hand(self, sku, warehouse):
        from Inventory.models import StockBalance
        row = StockBalance.objects.filter(organization=self.org, item=self.items[sku], warehouse=self.wh[warehouse]).first()
        return row.quantity if row else ZERO

    def history(self):
        from Finance import services as books
        from Finance.models import Account
        from Inventory import services as stock
        from Production import services as production  # noqa: F401  (imported so a missing module fails early)

        self.books, self.stock = books, stock
        self.acc = {a.code: a for a in Account.objects.filter(organization=self.org)}
        self.po = self.users['Hetal']
        self.keeper = self.users['Imran']
        self.fin = self.users['Mehul']
        self.maker = self.users['Vikram']
        self.sales_users = [self.users['Nisha'], self.users['Karan'], self.users['Priyanka']]
        self.monthly_sales = defaultdict(D)
        from HR.models import Holiday
        for (y, m, d), name in self.HOLIDAYS:
            Holiday.objects.create(organization=self.org, holiday_date=date(y, m, d), name=name)

        blocks = self.blocks()
        first = blocks[0][0]
        capital = books.create_journal(self.org, self.admin, {'journal_date': first, 'memo': 'Capital brought in by the promoters', 'lines': [
            {'account_id': self.acc['1010'].pk, 'debit': D('7500000')}, {'account_id': self.acc['3000'].pk, 'credit': D('7500000')}]})
        books.post_draft_journal(capital, self.admin)

        def monthly_plan(index):
            start, end, month_end = blocks[index]
            covered = ((end - start).days + 1) / ((month_end - start).days + 1)
            ramp = (0.65 + 0.075 * index) * (1.08 if start.month in (10, 11) else 1.0)
            # The last month is only partly over, but orders are placed early, so more of it has happened than the calendar suggests.
            share = min(1.0, covered * 1.7) if covered < 1 else 1.0
            return share, {sku: max(1, round(FINISHED[sku][4] * ramp * share * self.rng.uniform(0.9, 1.1))) for sku in FINISHED}

        plans = [monthly_plan(i) for i in range(len(blocks))]
        for index, (start, end, month_end) in enumerate(blocks):
            share, plan = plans[index]
            self.block = (start, end, month_end)
            self.stdout.write(f'  {start:%B %Y}: ' + ', '.join(f'{k.split("-")[1]} {v}' for k, v in plan.items()))
            make = {sku: qty + max(2, round(qty * 0.08)) for sku, qty in plan.items()}
            if index + 1 < len(blocks) and plans[index + 1][0] < 1:       # stock up so early orders next month can ship straight away
                make = {sku: qty + round(plans[index + 1][1][sku] * 0.8) for sku, qty in make.items()}
            carry = {sku: self.on_hand(sku, 'FG') for sku in FINISHED}
            # Purchasing always covers the whole month, even when today falls in the middle of it.
            self.purchases({sku: round(q / share) if share < 1 else q for sku, q in make.items()})
            self.production_runs(make)
            self.sales_for_month(plan, carry)
            self.running_costs(start, end, month_end, last=(index == len(blocks) - 1))
            if index > 0:
                self.gst_settlement(blocks[index - 1][2], start)
        self.open_items()

    # --- purchasing ----------------------------------------------------------
    def purchases(self, make):
        from Procurement import services as proc

        start, end, _ = self.block
        need = defaultdict(D)
        for fg, qty in make.items():
            for raw, per in RECIPES[fg]:
                need[raw] += D(per) * qty * (D('1.016') if raw in ('SS-304-12', 'SLD-WIRE', 'PNT-PWD') else D(1))
        wanted = defaultdict(list)
        for raw, qty in need.items():
            deficit = qty * D('1.08') - self.on_hand(raw, 'RM')
            if deficit <= 0:
                continue
            unit = RAW[raw][2]
            if unit in ('pcs', 'set', 'pack'):
                deficit = D(ceil(deficit)); deficit = D(-(-int(deficit) // 10) * 10) if deficit > 30 else deficit
            else:
                deficit = D(ceil(deficit * 10)) / 10
            wanted[RAW[raw][5]].append((raw, deficit))
        months_in = (start.year - self.blocks()[0][0].year) * 12 + start.month - self.blocks()[0][0].month
        drift = D(1) + D('0.004') * months_in
        for vendor_key, rows in wanted.items():
            vendor = self.vendors[vendor_key]
            placed = self.wd(start + timedelta(days=self.rng.choice([0, 0, 1])))
            expected = self.wd(placed + timedelta(days=self.rng.randint(2, 3)))
            lines = []
            for raw, qty in rows:
                tax = self.taxes['GST 12%'] if RAW[raw][1] == 'Packaging' else self.gst
                price = money(D(RAW[raw][3]) * drift * D(self.rng.uniform(0.985, 1.015)))
                lines.append({'item_id': self.items[raw].pk, 'quantity': qty, 'unit_price': price, 'tax_rate_id': tax.pk})
            route = self.rng.random()
            order = None
            ref = f'{"".join(w[0] for w in vendor.name.split()[:2]).upper()}-{self.rng.randint(1000, 9999)}'
            if route < 0.22:
                order = self.attempt(f'quotation for {vendor.name}', self._order_via_quotation, vendor, lines, placed, expected, ref)
            elif route < 0.40:
                order = self.attempt(f'request for {vendor.name}', self._order_via_request, vendor, lines, placed, expected)
            if order is None:
                order = self.attempt(f'order for {vendor.name}', proc.create_order, self.org, self.po, {
                    'vendor_id': vendor.pk, 'order_date': placed, 'expected_date': expected, 'delivery_warehouse_id': self.wh['RM'].pk, 'reference': ref, 'lines': lines})
            if order is None:
                continue
            proc.approve_order(order, self.admin)
            self._receive(order, vendor, placed, expected)

    def _order_via_quotation(self, vendor, lines, placed, expected, ref):
        from Procurement import services as proc
        from Procurement.models import VendorQuotation
        quote = proc.create_quotation(self.org, self.po, {'vendor_id': vendor.pk, 'reference': f'Q-{ref}', 'quotation_date': placed - timedelta(days=self.rng.randint(4, 9)),
                                                          'valid_until': self.today + timedelta(days=30), 'lines': lines})
        proc.decide_quotation(quote, self.admin, True)
        VendorQuotation.objects.filter(pk=quote.pk).update(valid_until=placed + timedelta(days=15))
        order = proc.order_from_quotation(quote, self.po)
        return proc.update_order(order, self.po, {'order_date': placed, 'expected_date': expected, 'delivery_warehouse_id': self.wh['RM'].pk})

    def _order_via_request(self, vendor, lines, placed, expected):
        from Procurement import services as proc
        request = proc.create_request(self.org, self.po, {
            'purpose': f'Material for the {placed:%B} production plan', 'request_date': placed - timedelta(days=self.rng.randint(3, 7)), 'required_by': expected,
            'lines': [{'item_id': l['item_id'], 'quantity': l['quantity']} for l in lines]})
        proc.submit_request(request, self.po)
        proc.decide_request(request, self.admin, True, 'Approved against the production plan')
        order = proc.order_from_request(request, self.po, vendor.pk)
        return proc.update_order(order, self.po, {'order_date': placed, 'expected_date': expected, 'delivery_warehouse_id': self.wh['RM'].pk, 'lines': lines})

    def _receive(self, order, vendor, placed, expected):
        from Procurement import services as proc

        order_lines = list(order.lines.select_related('item'))
        split = self.rng.random() < 0.22
        shares = [D('0.6'), D('0.4')] if split else [D('1')]
        taken = defaultdict(D)
        for number, share in enumerate(shares):
            when = expected + timedelta(days=self.rng.randint(-1, 2) + (3 if number else 0))
            if when > self.today:
                continue
            rows = []
            for line in order_lines:
                last_share = number == len(shares) - 1
                if last_share:
                    qty = line.quantity - taken[line.pk]                        # the rest of the order
                else:
                    step = D('1') if line.item.unit in ('pcs', 'set', 'pack') else D('0.1')
                    qty = (line.quantity * share).quantize(step)
                if qty > 0:
                    taken[line.pk] += qty
                    rows.append({'order_line_id': line.pk, 'quantity': qty})
            receipt = self.attempt(f'receipt for {order.number}', proc.create_receipt, self.org, self.keeper, {
                'purchase_order_id': order.pk, 'receipt_date': when, 'delivery_note': f'DN-{self.rng.randint(10000, 99999)}', 'lines': rows})
            if receipt is None:
                continue
            proc.post_receipt(receipt, self.keeper)
            subtotal = sum((r['quantity'] * next(l.unit_price for l in order_lines if l.pk == r['order_line_id']) for r in rows), ZERO)
            tax = sum((r['quantity'] * next(l.unit_price for l in order_lines if l.pk == r['order_line_id']) * next(l.tax_rate.rate if l.tax_rate else ZERO for l in order_lines if l.pk == r['order_line_id']) / 100
                       for r in rows), ZERO)
            # A rare return of faulty goods; the vendor replaces them a few days later and bills the full order.
            if self.rng.random() < 0.05 and when + timedelta(days=3) <= self.today:
                line = receipt.lines.first()
                replaced = self.attempt(f'return for {receipt.number}', self._purchase_return, receipt, line, when + timedelta(days=3))
                if replaced:
                    again = self.attempt(f'replacement for {order.number}', proc.create_receipt, self.org, self.keeper, {
                        'purchase_order_id': order.pk, 'receipt_date': when + timedelta(days=6), 'delivery_note': f'DN-{self.rng.randint(10000, 99999)} (replacement)',
                        'lines': [{'order_line_id': line.order_line_id, 'quantity': replaced}]})
                    if again is not None:
                        proc.post_receipt(again, self.keeper)
            self._vendor_bill(vendor, order, receipt, when, money(subtotal), money(tax))

    def _purchase_return(self, receipt, line, when):
        from Procurement import services as proc
        qty = D('2') if line.order_line.item.unit in ('pcs', 'set', 'pack') else D('1')
        record = proc.create_return(self.org, self.po, {'receipt_id': receipt.pk, 'return_date': when, 'reason': 'Found faulty on incoming inspection',
                                                         'lines': [{'receipt_line_id': line.pk, 'quantity': qty}]})
        proc.post_return(record, self.po)
        return qty

    def _vendor_bill(self, vendor, order, receipt, received, subtotal, tax):
        books = self.books
        billed = received + timedelta(days=self.rng.randint(0, 3))
        if billed > self.today:
            return
        terms = vendor.payment_terms_days
        invoice_no = f'{"".join(w[0] for w in vendor.name.split()[:2]).upper()}/{billed:%y%m}/{self.rng.randint(100, 999)}'
        bill = self.attempt(f'bill for {receipt.number}', books.create_bill, self.org, self.fin, {
            'supplier': vendor.name, 'reference': invoice_no, 'bill_date': billed, 'due_date': billed + timedelta(days=terms),
            'lines': [{'description': f'Goods received against {order.number} ({receipt.number})', 'account_id': self.acc['2100'].pk, 'amount': subtotal, 'tax_amount': tax}]})
        if bill is None:
            return
        books.post_bill(bill, self.fin)
        due = billed + timedelta(days=terms)
        paid_on = due + timedelta(days=self.rng.randint(-4, 6))
        if self.rng.random() < 0.05:
            paid_on += timedelta(days=self.rng.randint(15, 30))             # a slow month for this one
        if paid_on <= self.today:
            self.attempt(f'payment for {bill.number}', books.record_bill_payment, bill, self.fin, {
                'amount': bill.total, 'paid_from_id': self.acc['1010'].pk, 'payment_date': paid_on, 'reference': f'NEFT-{self.rng.randint(10**7, 10**8 - 1)}'})

    # --- production ----------------------------------------------------------
    def production_runs(self, make):
        from Production import services as prod

        start, end, _ = self.block
        for sku, qty in make.items():
            parts = [qty] if qty < 28 else [qty // 2 + qty % 2, qty // 2]
            for number, part in enumerate(parts):
                begins = self.wd(start + timedelta(days=6 + number * 6 + self.rng.randint(0, 1)))
                due = self.wd(begins + timedelta(days=self.rng.randint(3, 4)))
                if begins > self.today:
                    continue
                order = self.attempt(f'work order {sku}', prod.create_work_order, self.org, self.maker, {
                    'bom_id': self.boms[sku].pk, 'quantity': D(part), 'planned_start': begins, 'due_date': due, 'source_warehouse_id': self.wh['RM'].pk,
                    'target_warehouse_id': self.wh['FG'].pk, 'reference': f'Plan {start:%b %Y}'})
                if order is None:
                    continue
                prod.release_work_order(order, self.maker)
                self.attempt(f'issue for {order.number}', prod.issue_materials, order, self.keeper, {'entry_date': begins})
                if due > self.today:
                    continue                                              # still on the shop floor
                scrap = D('1') if part > 10 and self.rng.random() < 0.3 else ZERO
                if self.attempt(f'output for {order.number}', prod.record_output, order, self.maker, {'quantity': D(part) - scrap, 'scrap': scrap, 'entry_date': due}) is not None:
                    self.attempt(f'complete {order.number}', prod.complete_work_order, order, self.maker)

    # --- sales -------------------------------------------------------------------
    CAPS = {'DL-PH100': 12, 'DL-MS200': 10, 'DL-CF300': 4, 'DL-WB400': 5, 'DL-IN500': 3, 'DL-BN600': 3}

    def sales_for_month(self, plan, carry):
        start, end, month_end = self.block
        self.carry = dict(carry)
        remaining = dict(plan)
        weights = [self.customer_meta[c.pk]['weight'] for c in self.customers]
        specs = []
        while any(v > 0 for v in remaining.values()):
            customer = self.rng.choices(self.customers, weights)[0]
            reseller = self.customer_meta[customer.pk]['reseller']
            open_skus = [sku for sku, left in remaining.items() if left > 0]
            lines = []
            for sku in self.rng.sample(open_skus, k=min(len(open_skus), self.rng.choice([1, 1, 2, 3]))):
                quantity = min(remaining[sku], self.rng.randint(1, self.CAPS[sku] * (2 if reseller else 1)))
                remaining[sku] -= quantity
                lines.append((sku, quantity))
            span = max(0, (end - start).days - 1)
            ordered = self.wd(start + timedelta(days=self.rng.randint(0, min(span, 24))))
            earliest = ordered + timedelta(days=self.rng.randint(2, 5))
            if all(self.carry[sku] >= quantity for sku, quantity in lines):            # shipped from stock made last month
                for sku, quantity in lines:
                    self.carry[sku] -= quantity
                deliver = self.wd(max(earliest, start + timedelta(days=2)))
            else:                                                                   # waits for this month's production
                deliver = self.wd(max(earliest, start + timedelta(days=10)))
            specs.append({'customer': customer, 'lines': lines, 'ordered': ordered, 'deliver': deliver})
        specs.sort(key=lambda spec: spec['ordered'])
        for spec in specs:
            self.attempt(f'sale to {spec["customer"].name}', self.sell, spec)
        self.extra_quotations(start, end)

    def sell(self, spec):
        from Sales import services as sales
        from Sales.models import SalesQuotation

        customer, ordered, deliver = spec['customer'], spec['ordered'], spec['deliver']
        meta = self.customer_meta[customer.pk]
        seller = self.rng.choice(self.sales_users)
        lines = []
        for sku, quantity in spec['lines']:
            discount = D(meta['discount']) + (D('2') if quantity >= 10 else ZERO)
            lines.append({'item_id': self.items[sku].pk, 'quantity': D(quantity), 'unit_price': self.items[sku].sale_price, 'discount_percent': discount, 'tax_rate_id': self.gst.pk})
        reference = f'{"".join(w[0] for w in customer.name.split()[:3]).upper()}/PO/{self.rng.randint(1000, 9999)}'
        if self.rng.random() < 0.38:
            quote = sales.create_quotation(self.org, seller, {'customer_id': customer.pk, 'quotation_date': ordered - timedelta(days=self.rng.randint(4, 12)),
                                                              'valid_until': self.today + timedelta(days=30), 'reference': reference, 'lines': lines})
            sales.send_quotation(quote, seller)
            sales.decide_quotation(quote, seller, True)
            SalesQuotation.objects.filter(pk=quote.pk).update(valid_until=ordered + timedelta(days=15))
            order = sales.order_from_quotation(quote, seller)
            order = sales.update_order(order, seller, {'order_date': ordered, 'delivery_date': deliver, 'warehouse_id': self.wh['FG'].pk, 'reference': reference})
        else:
            order = sales.create_order(self.org, seller, {'customer_id': customer.pk, 'order_date': ordered, 'delivery_date': deliver, 'warehouse_id': self.wh['FG'].pk,
                                                          'reference': reference, 'lines': lines})
        sales.confirm_order(order, seller)
        if deliver > self.today:
            return
        order_lines = list(order.lines.all())
        partial = self.rng.random() < 0.10 and len(order_lines) > 1 or (self.rng.random() < 0.06 and order_lines[0].quantity >= 4)
        waves = [(deliver, {l.pk: (l.quantity * D('0.6')).quantize(D('1')) if partial and l.quantity >= 3 else l.quantity for l in order_lines})]
        if partial:
            rest = {l.pk: l.quantity - waves[0][1][l.pk] for l in order_lines}
            waves.append((self.wd(deliver + timedelta(days=self.rng.randint(5, 9))), rest))
        for when, quantities in waves:
            quantities = {k: v for k, v in quantities.items() if v > 0}
            if not quantities or when > self.today:
                continue
            delivery = sales.create_delivery(self.org, self.keeper, {
                'sales_order_id': order.pk, 'delivery_date': when, 'transport': self.rng.choice(['Safe Express LR ', 'Blue Dart AWB ', 'VRL Logistics LR ', 'Gati Cargo docket ']) + str(self.rng.randint(100000, 999999)),
                'lines': [{'order_line_id': pk, 'quantity': q} for pk, q in quantities.items()]})
            sales.post_delivery(delivery, self.keeper)
            billed = when + timedelta(days=self.rng.choice([0, 0, 1]))
            if billed > self.today:
                continue
            invoice = sales.create_invoice(self.org, self.users['Kavita'], {'sales_order_id': order.pk, 'invoice_date': billed,
                                                                           'lines': [{'order_line_id': pk, 'quantity': q} for pk, q in quantities.items()]})
            sales.issue_invoice(invoice, self.fin)
            invoice.refresh_from_db()
            self.monthly_sales[(billed.year, billed.month)] += invoice.total
            if self.rng.random() < 0.03 and billed + timedelta(days=12) <= self.today:
                self.attempt(f'return on {invoice.number}', self._sales_return, delivery, invoice, billed + timedelta(days=self.rng.randint(6, 12)))
            self.collect(invoice, billed, meta)

    def _sales_return(self, delivery, invoice, when):
        from Sales import services as sales
        line = delivery.lines.first()
        reason = self.rng.choice(['Display fault on arrival', 'Damaged in transit', 'Calibration out of tolerance, replaced', 'Wrong model ordered by customer'])
        record = sales.create_return(self.org, self.sales_users[0], {'delivery_id': delivery.pk, 'return_date': when, 'reason': reason,
                                                                      'lines': [{'delivery_line_id': line.pk, 'quantity': D('1')}]})
        sales.post_return(record, self.keeper)
        invoice_line = invoice.lines.filter(item_id=line.item_id).first() or invoice.lines.first()
        note = sales.create_credit_note(self.org, self.fin, {'invoice_id': invoice.pk, 'sales_return_id': record.pk, 'credit_date': when + timedelta(days=1), 'reason': reason,
                                                              'lines': [{'invoice_line_id': invoice_line.pk, 'quantity': D('1')}]})
        sales.issue_credit_note(note, self.fin)

    def collect(self, invoice, billed, meta):
        """Customers pay near the due date; a few pay in two parts, a few pay late, and the newest invoices are still open."""
        from Sales import services as sales
        invoice.refresh_from_db()
        due = billed + timedelta(days=invoice.payment_terms_days)
        pay_on = due + timedelta(days=self.rng.randint(-6, 8) + (self.rng.randint(22, 40) if meta['slow'] else 0))
        roll = self.rng.random()
        if roll < 0.03:
            return                                                              # a dispute: left unpaid
        method = self.rng.choices(['bank', 'cheque', 'other', 'cash'], [70, 20, 8, 2])[0]
        ref = {'bank': 'NEFT-', 'cheque': 'CHQ-', 'other': 'UPI-', 'cash': 'RCPT-'}[method] + str(self.rng.randint(100000, 9999999))
        if roll < 0.15:                                                         # an advance, then the rest
            first = money(invoice.balance * D(self.rng.choice(['0.4', '0.5', '0.6'])))
            early = billed + timedelta(days=self.rng.randint(3, 12))
            if early <= self.today and first > 0:
                sales.record_payment(invoice, self.fin, {'amount': first, 'method': method, 'reference': ref, 'payment_date': early})
                invoice.refresh_from_db()
        if pay_on <= self.today and invoice.balance > 0:
            sales.record_payment(invoice, self.fin, {'amount': invoice.balance, 'method': method, 'reference': ref + 'B', 'payment_date': pay_on})

    def extra_quotations(self, start, end):
        """Quotations that did not turn into orders: some declined, some still waiting for an answer."""
        from Sales import services as sales
        from Sales.models import SalesQuotation
        for number in range(self.rng.randint(2, 4)):
            customer = self.rng.choice(self.customers)
            sku = self.rng.choice(list(FINISHED))
            when = self.wd(start + timedelta(days=self.rng.randint(0, max(0, (end - start).days))))
            seller = self.rng.choice(self.sales_users)
            quote = self.attempt('extra quotation', sales.create_quotation, self.org, seller, {
                'customer_id': customer.pk, 'quotation_date': when, 'valid_until': self.today + timedelta(days=30), 'reference': f'ENQ-{self.rng.randint(1000, 9999)}',
                'lines': [{'item_id': self.items[sku].pk, 'quantity': D(self.rng.randint(1, 6)), 'unit_price': self.items[sku].sale_price,
                           'discount_percent': D(self.customer_meta[customer.pk]['discount']), 'tax_rate_id': self.gst.pk}]})
            if quote is None:
                continue
            age = (self.today - when).days
            if age < 14 and self.rng.random() < 0.5:
                continue                                                         # still a draft
            sales.send_quotation(quote, seller)
            if age > 25:
                sales.decide_quotation(quote, seller, False)
                SalesQuotation.objects.filter(pk=quote.pk).update(valid_until=when + timedelta(days=15))
            elif age > 14:
                SalesQuotation.objects.filter(pk=quote.pk).update(valid_until=when + timedelta(days=18))

    # --- running costs, tax ----------------------------------------------------
    def running_costs(self, start, end, month_end, last):
        books = self.books
        monthly_sales = self.monthly_sales.get((start.year, start.month), ZERO)
        entries = []
        for supplier, text, account, base, gst, day, terms in RECURRING:
            amount = money(D(base) * D(self.rng.uniform(0.94, 1.08))) if 'Electricity' in supplier else money(D(base))
            entries.append((supplier, f'{text}, {start:%B %Y}', account, amount, gst, day, terms))
        freight = money(monthly_sales * D(self.rng.uniform(0.013, 0.019)))
        entries.append(('Safe Express Logistics', f'Outward freight, {start:%B %Y}', '6400', freight, 5, 26, 10))
        if start.month in (4, 7, 10, 1):
            for supplier, text, account, base, gst in QUARTERLY:
                entries.append((supplier, f'{text}, quarter from {start:%B %Y}', account, money(D(base)), gst, 9, 15))
        if start.month == 9:
            entries.append(('Gujarat Science Expo Pvt Ltd', 'Stall and travel for the Vibrant Science Expo', '6000', money(D('118000')), 18, 14, 10))
        for supplier, text, account, amount, gst, day, terms in entries:
            billed = start.replace(day=min(day, 28))
            if billed > self.today:
                continue
            tax = money(amount * D(gst) / 100)
            bill = self.attempt(f'bill {supplier}', books.create_bill, self.org, self.fin, {
                'supplier': supplier, 'reference': f'{supplier.split()[0][:3].upper()}-{billed:%y%m}-{self.rng.randint(100, 999)}', 'bill_date': billed,
                'due_date': billed + timedelta(days=terms), 'lines': [{'description': text, 'account_id': self.acc[account].pk, 'amount': amount, 'tax_amount': tax}]})
            if bill is None:
                continue
            books.post_bill(bill, self.fin)
            paid_on = billed + timedelta(days=terms - self.rng.randint(0, 3))
            if paid_on <= self.today:
                self.attempt(f'pay {supplier}', books.record_bill_payment, bill, self.fin, {
                    'amount': bill.total, 'paid_from_id': self.acc['1010'].pk, 'payment_date': paid_on, 'reference': f'NEFT-{self.rng.randint(10**7, 10**8 - 1)}'})
        charges = start.replace(day=28)
        if charges <= self.today:
            amount = money(D(self.rng.randint(900, 2200)))
            entry = books.create_journal(self.org, self.fin, {'journal_date': charges, 'memo': f'Bank charges and interest, {start:%B %Y}', 'lines': [
                {'account_id': self.acc['6900'].pk, 'debit': amount}, {'account_id': self.acc['1010'].pk, 'credit': amount}]})
            books.post_draft_journal(entry, self.fin)

    def gst_settlement(self, month_end, current_start):
        """The previous month's GST: output tax less the input credit, paid on the 20th."""
        from django.db.models import Sum
        from Finance.models import Journal, JournalLine
        books = self.books
        paid_on = current_start.replace(day=20)
        if paid_on > self.today:
            return
        lines = JournalLine.objects.filter(journal__organization=self.org, journal__status=Journal.POSTED, journal__journal_date__year=month_end.year,
                                           journal__journal_date__month=month_end.month)
        output = lines.filter(account=self.acc['2300']).aggregate(c=Sum('credit'), d=Sum('debit'))
        output = (output['c'] or ZERO) - (output['d'] or ZERO)
        credit = lines.filter(account=self.acc['1300']).aggregate(d=Sum('debit'), c=Sum('credit'))
        credit = (credit['d'] or ZERO) - (credit['c'] or ZERO)
        if output <= 0:
            return
        credit = max(ZERO, min(credit, output))
        entry_lines = [{'account_id': self.acc['2300'].pk, 'debit': output}]
        if credit:
            entry_lines.append({'account_id': self.acc['1300'].pk, 'credit': credit})
        entry_lines.append({'account_id': self.acc['1010'].pk, 'credit': output - credit})
        entry = books.create_journal(self.org, self.fin, {'journal_date': paid_on, 'memo': f'GST for {month_end:%B %Y} paid ({self.rng.randint(10**7, 10**8 - 1)} challan)', 'lines': entry_lines})
        books.post_draft_journal(entry, self.fin)

    # --- where the story ends: documents still in flight ------------------------
    def open_items(self):
        from Core import approvals
        from Procurement import services as proc

        today, rng = self.today, self.rng
        item = lambda sku: self.items[sku].pk
        priced = lambda sku, qty, tax='GST 18%': {'item_id': item(sku), 'quantity': D(qty), 'unit_price': money(D(RAW[sku][3]) * D('1.03')), 'tax_rate_id': self.taxes[tax].pk}
        warehouse = self.wh['RM'].pk

        # Purchase requests: two waiting for a decision, one declined, one still being written.
        for purpose, sku, qty, days, state in (('LCD displays for the Q4 push', 'LCD-43', 160, 9, 'waiting'), ('Spare BLDC motors for centrifuge repairs', 'MOT-BLDC', 12, 12, 'waiting'),
                                               ('Premium packaging trial', 'FOAM-SET', 400, 20, 'declined'), ('Extra solder for the rework bench', 'SLD-WIRE', 6, 25, 'draft')):
            request = self.attempt(purpose, proc.create_request, self.org, self.po, {'purpose': purpose, 'request_date': today - timedelta(days=days // 2), 'required_by': today + timedelta(days=days),
                                                                                       'lines': [{'item_id': item(sku), 'quantity': D(qty)}]})
            if request is None or state == 'draft':
                continue
            proc.submit_request(request, self.po)
            if state == 'declined':
                proc.decide_request(request, self.admin, False, 'Current cartons are fine. Revisit next year.')

        # Vendor quotations: two being compared, one turned down.
        for vendor, sku, qty, state in (('sensor', 'PRB-PH', 180, 'open'), ('display', 'LCD-43', 160, 'open'), ('motor', 'MOT-BLDC', 12, 'declined')):
            quote = self.attempt('open quotation', proc.create_quotation, self.org, self.po, {
                'vendor_id': self.vendors[vendor].pk, 'reference': f'Q-{rng.randint(1000, 9999)}', 'quotation_date': today - timedelta(days=rng.randint(3, 8)),
                'valid_until': today + timedelta(days=20), 'lines': [priced(sku, qty)]})
            if quote and state == 'declined':
                proc.decide_quotation(quote, self.admin, False)

        # Orders: one draft, one on its way, one overdue, one part delivered.
        def order(vendor, sku, qty, placed, expected, approve=True, tax='GST 18%'):
            doc = self.attempt('open order', proc.create_order, self.org, self.po, {'vendor_id': self.vendors[vendor].pk, 'order_date': placed, 'expected_date': expected,
                                                                                       'delivery_warehouse_id': warehouse, 'lines': [priced(sku, qty, tax)]})
            if doc and approve:
                proc.approve_order(doc, self.admin)
            return doc
        order('paint', 'PNT-PWD', 40, today, today + timedelta(days=10), approve=False)
        order('heater', 'HTR-1500', 40, today - timedelta(days=3), today + timedelta(days=4))
        order('plastics', 'ENC-ABS', 220, today - timedelta(days=15), today - timedelta(days=5))
        part = order('motor', 'MOT-DC24', 120, today - timedelta(days=9), today - timedelta(days=1))
        if part:
            self.attempt('part receipt', lambda: proc.post_receipt(proc.create_receipt(self.org, self.keeper, {
                'purchase_order_id': part.pk, 'receipt_date': today - timedelta(days=2), 'delivery_note': 'DN-48210',
                'lines': [{'order_line_id': part.lines.get().pk, 'quantity': D('70')}]}), self.keeper))

        # A large order that needs the managing director's approval before it goes out.
        from AccessControl.models import Role
        approvals.save_flow(self.org, {'name': 'Purchase orders above ₹1,50,000', 'doc_type': 'procurement.order', 'min_amount': D('150000'),
                                       'steps': [{'role_id': Role.objects.get(organization=self.org, name='Administrator').pk}]})
        big = self.attempt('large order', proc.create_order, self.org, self.po, {
            'vendor_id': self.vendors['steel'].pk, 'order_date': today - timedelta(days=1), 'expected_date': today + timedelta(days=8), 'delivery_warehouse_id': warehouse,
            'reference': 'SGST-ANNUAL-1', 'lines': [priced('SS-304-12', 900), priced('MS-ANG-40', 600)]})
        if big:
            self.attempt('submit large order', approvals.submit, self.org, self.po, 'procurement.order', big.pk, 'Stock up before the price revision in January.')

        # Stock: a transfer to the consumables store, a count correction, damaged goods.
        stock = self.stock
        self.attempt('transfer', stock.create_and_post_entry, self.org, self.keeper, {
            'entry_type': 'transfer', 'entry_date': today - timedelta(days=10), 'from_warehouse_id': self.wh['RM'].pk, 'to_warehouse_id': self.wh['SPR'].pk,
            'reason': 'Consumables for the service bench', 'lines': [{'item_id': item('FST-KIT'), 'quantity': D('40')}, {'item_id': item('SLD-WIRE'), 'quantity': D('0.4')}]})
        self.attempt('adjustment', stock.create_and_post_entry, self.org, self.keeper, {
            'entry_type': 'adjustment', 'entry_date': today - timedelta(days=17), 'to_warehouse_id': self.wh['RM'].pk, 'reason': 'Damaged in handling, written off',
            'lines': [{'item_id': item('LCD-43'), 'quantity': D('-2')}, {'item_id': item('ENC-ABS'), 'quantity': D('-3')}]})
        self.attempt('count', stock.create_and_post_entry, self.org, self.keeper, {
            'entry_type': 'adjustment', 'entry_date': today - timedelta(days=30), 'to_warehouse_id': self.wh['FG'].pk, 'reason': 'Year-end cycle count correction',
            'lines': [{'item_id': item('DL-PH100'), 'quantity': D('1')}]})

        # Sales: orders that are only drafts and a quotation written but not sent.
        from Sales import services as sales
        for customer, sku, qty in ((self.customers[0], 'DL-CF300', 3), (self.customers[18], 'DL-PH100', 25)):
            self.attempt('draft sale', sales.create_order, self.org, self.sales_users[1], {
                'customer_id': customer.pk, 'order_date': today, 'delivery_date': today + timedelta(days=14), 'warehouse_id': self.wh['FG'].pk,
                'lines': [{'item_id': item(sku), 'quantity': D(qty), 'unit_price': self.items[sku].sale_price, 'discount_percent': D(self.customer_meta[customer.pk]['discount']),
                           'tax_rate_id': self.gst.pk}]})

        # Production: next week's job is planned and released.
        from Production import services as prod
        planned = self.attempt('planned work order', prod.create_work_order, self.org, self.maker, {
            'bom_id': self.boms['DL-IN500'].pk, 'quantity': D('6'), 'planned_start': today + timedelta(days=2), 'due_date': today + timedelta(days=9),
            'source_warehouse_id': self.wh['RM'].pk, 'target_warehouse_id': self.wh['FG'].pk, 'reference': 'For Navkar Pharma'})
        if planned:
            prod.release_work_order(planned, self.maker)
        self.attempt('draft work order', prod.create_work_order, self.org, self.maker, {
            'bom_id': self.boms['DL-BN600'].pk, 'quantity': D('4'), 'planned_start': today + timedelta(days=12), 'due_date': today + timedelta(days=18),
            'source_warehouse_id': self.wh['RM'].pk, 'target_warehouse_id': self.wh['FG'].pk})

        # Books: scrap sold now and then, and one entry still waiting to be posted.
        books = self.books
        for month_offset, amount in ((140, 21400), (82, 18900), (25, 24650)):
            when = today - timedelta(days=month_offset)
            entry = books.create_journal(self.org, self.fin, {'journal_date': when, 'memo': 'Sale of metal offcuts and packaging scrap', 'lines': [
                {'account_id': self.acc['1010'].pk, 'debit': D(amount)}, {'account_id': self.acc['4900'].pk, 'credit': D(amount)}]})
            books.post_draft_journal(entry, self.fin)
        books.create_journal(self.org, self.fin, {'journal_date': today, 'memo': 'Year-end provision for warranty claims (to review)', 'lines': [
            {'account_id': self.acc['6000'].pk, 'debit': D('45000')}, {'account_id': self.acc['2000'].pk, 'credit': D('45000')}]})

    # --- HR: leave, attendance, payroll ----------------------------------------
    def hr_history(self):
        from HR import services as hr
        from HR.models import Attendance, Employee

        org, admin, rng, today = self.org, self.admin, self.rng, self.today
        manager = self.users['Pooja']
        first = self.blocks()[0][0]
        people = list(Employee.objects.filter(organization=org))
        days = hr.working_dates(org, first, today - timedelta(days=1))

        types = list(self.leave_types.values())
        for n in range(30):
            employee = rng.choice(people)
            kind = rng.choices(types, [5, 3, 2, 1])[0]
            pool = [d for d in days if d >= max(employee.hire_date, first) and d < today - timedelta(days=4)]
            if not pool:
                continue
            begins = rng.choice(pool)
            ends = begins + timedelta(days=rng.choice([0, 0, 1, 2]))
            ends = max(d for d in hr.working_dates(org, begins, ends) or [begins])
            leave = self.attempt('leave', hr.create_leave, org, manager, {'employee_id': employee.pk, 'leave_type_id': kind.pk, 'start_date': begins, 'end_date': ends,
                                                                         'reason': rng.choice(['Family function', 'Fever and rest advised', 'Personal work', 'Travel out of town', 'Medical appointment'])})
            if leave is None:
                continue
            if rng.random() < 0.9:
                self.attempt('approve leave', hr.approve_leave, leave, self.users['Mehul'] if employee.first_name == 'Rahul' else admin, 'Approved')
            else:
                self.attempt('reject leave', hr.reject_leave, leave, self.users['Mehul'] if employee.first_name == 'Rahul' else admin, 'Deadline week. Please reschedule.')
        upcoming = hr.working_dates(org, today + timedelta(days=5), today + timedelta(days=25))
        for who, kind, offset in (('Kavita', 'Privilege leave', 2), ('Karan', 'Casual leave', 6)):
            if len(upcoming) > offset + 2:
                self.attempt('pending leave', hr.create_leave, org, manager, {'employee_id': self.employees[who].pk, 'leave_type_id': self.leave_types[kind].pk,
                                                                              'start_date': upcoming[offset], 'end_date': upcoming[offset + 1], 'reason': 'Wedding in the family'})

        for day in days:
            on_leave = set(Attendance.objects.filter(organization=org, work_date=day, status=Attendance.LEAVE).values_list('employee_id', flat=True))
            rows = []
            for employee in people:
                if employee.hire_date > day or employee.pk in on_leave:
                    continue
                roll = rng.random()
                if roll < 0.018:
                    rows.append({'employee_id': employee.pk, 'status': 'absent', 'notes': rng.choice(['Informed late', 'Unwell'])})
                elif roll < 0.045:
                    rows.append({'employee_id': employee.pk, 'status': 'half_day', 'check_in': time(9, rng.randint(0, 20)), 'check_out': time(13, rng.randint(0, 40))})
                else:
                    late = rng.random() < 0.08
                    rows.append({'employee_id': employee.pk, 'status': 'present', 'check_in': time(9, rng.randint(40, 55)) if late else time(8, rng.randint(40, 59)),
                                 'check_out': time(17, rng.randint(35, 59)) if rng.random() < 0.8 else time(18, rng.randint(0, 40))})
            if rows:
                hr.save_day(org, manager, day, rows)

        # Payroll for every finished month, approved by the director and paid by bank on the last working day.
        for start, end, month_end in self.blocks():
            if month_end >= today:
                run = self.attempt('draft payroll', hr.generate_payroll, org, manager, {'year': start.year, 'month': start.month, 'pay_date': month_end})
                continue
            run = self.attempt('payroll', hr.generate_payroll, org, manager, {'year': start.year, 'month': start.month, 'pay_date': month_end})
            if run is None:
                continue
            pay_day = max(d for d in hr.working_dates(org, month_end - timedelta(days=6), month_end))
            hr.approve_payroll(run, admin)
            hr.pay_payroll(run, admin, {'payment_date': pay_day, 'method': 'bank'})
            self.attempt('pf and pt deposit', self.deposit_deductions, month_end)

    def deposit_deductions(self, month_end):
        from django.db.models import Sum
        from Finance.models import Journal, JournalLine
        paid_on = month_end + timedelta(days=15)
        if paid_on > self.today:
            return
        total = JournalLine.objects.filter(journal__organization=self.org, journal__status=Journal.POSTED, account=self.acc['2210'], journal__journal_date__year=month_end.year,
                                           journal__journal_date__month=month_end.month).aggregate(c=Sum('credit'))['c'] or ZERO
        if total <= 0:
            return
        entry = self.books.create_journal(self.org, self.fin, {'journal_date': paid_on, 'memo': f'Provident fund and professional tax for {month_end:%B %Y} deposited', 'lines': [
            {'account_id': self.acc['2210'].pk, 'debit': total}, {'account_id': self.acc['1010'].pk, 'credit': total}]})
        self.books.post_draft_journal(entry, self.fin)

    def finish(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from Core import files, tasks
        from Core.notifications import send_reminders
        from HR import services as hr
        from HR.models import AssetCategory
        from Procurement.models import PurchaseOrder, Vendor
        from Production.models import WorkOrder
        from Sales.models import SalesInvoice

        org, admin, today, rng = self.org, self.admin, self.today, self.rng
        # ---- assets
        cats = {name: AssetCategory.objects.create(organization=org, name=name) for name in ('Laptop', 'Mobile phone', 'Vehicle', 'Calibration equipment', 'Test instruments')}
        make = lambda **kw: hr.create_asset(org, admin, kw)
        buy = today - timedelta(days=330)
        rows = [
            (make(name='Dell Latitude 5440', category_id=cats['Laptop'].pk, serial_number='DL5440-8841X', make_model='Dell Latitude 5440', purchase_cost=D('78500'), purchase_date=buy, warranty_until=today + timedelta(days=400)), 'Rahul'),
            (make(name='Lenovo ThinkPad E14', category_id=cats['Laptop'].pk, serial_number='PF4RT19K', make_model='Lenovo ThinkPad E14', purchase_cost=D('61200'), purchase_date=buy, warranty_until=today + timedelta(days=60)), 'Nisha'),
            (make(name='HP ProBook 440', category_id=cats['Laptop'].pk, serial_number='5CD3341QXP', make_model='HP ProBook 440 G9', purchase_cost=D('58900'), purchase_date=buy, warranty_until=today - timedelta(days=15)), 'Mehul'),
            (make(name='iPhone 15', category_id=cats['Mobile phone'].pk, serial_number='F2LXK0MNP1', make_model='Apple iPhone 15', purchase_cost=D('69900'), purchase_date=buy), 'Rahul'),
            (make(name='Samsung Galaxy A54', category_id=cats['Mobile phone'].pk, serial_number='R5CT90XZ1Q', make_model='Samsung Galaxy A54', purchase_cost=D('32990'), purchase_date=buy), 'Hetal'),
            (make(name='Tata Ace delivery vehicle', category_id=cats['Vehicle'].pk, serial_number='GJ01-DL-4821', make_model='Tata Ace Gold', purchase_cost=D('641000'), purchase_date=buy - timedelta(days=200)), 'Imran'),
            (make(name='Fluke 87V multimeter', category_id=cats['Test instruments'].pk, serial_number='FL87V-22019', make_model='Fluke 87V', purchase_cost=D('38500'), purchase_date=buy, warranty_until=today + timedelta(days=30)), 'Aditi'),
            (make(name='Reference pH buffer calibration kit', category_id=cats['Calibration equipment'].pk, serial_number='CAL-PH-0042', make_model='Hanna HI-5000 kit', purchase_cost=D('24800'), purchase_date=buy), 'Sunita'),
        ]
        for asset, who in rows:
            self.attempt('assign asset', hr.assign_asset, asset, admin, {'employee_id': self.employees[who].pk, 'movement_date': buy + timedelta(days=rng.randint(1, 10)), 'condition': 'Good'})
        self.attempt('repair', hr.send_to_repair, rows[5][0], admin, {'movement_date': today - timedelta(days=5), 'notes': 'Clutch plate replacement at the dealer'})
        self.attempt('spare asset', make, name='Dell Latitude 3440 (spare)', category_id=cats['Laptop'].pk, serial_number='DL3440-1182Q', make_model='Dell Latitude 3440',
                     purchase_cost=D('52400'), purchase_date=today - timedelta(days=40), warranty_until=today + timedelta(days=690))
        for who, rel, name in (('Rahul', 'Spouse', 'Anjali Mehta'), ('Vikram', 'Brother', 'Kunal Patel'), ('Nisha', 'Father', 'Harish Desai')):
            self.attempt('emergency contact', hr.save_emergency_contact, self.employees[who], {'name': name, 'relationship': rel, 'phone': self._phone(), 'is_primary': True})

        # ---- library and attachments
        library = [('Quality policy', 'Policies', 'Our commitment to calibrated, traceable instruments.'),
                   ('Employee handbook 2026', 'Policies', 'Working hours, leave, conduct and safety.'),
                   ('GST registration certificate', 'Statutory', 'GSTIN 24AAKCD4821M1ZT, registered in Gujarat.'),
                   ('Calibration procedure for pH meters', 'Quality', 'Two-point and three-point calibration, buffer storage and records.'),
                   ('Warehouse receiving SOP', 'Operations', 'How incoming material is inspected, binned and booked.')]
        for title, category, text in library:
            self.attempt('library', files.upload_file, org, admin, {'title': title, 'category': category, 'description': text},
                         SimpleUploadedFile(title.lower().replace(' ', '-') + '.txt', f'{title}\n\n{text}\n'.encode(), content_type='text/plain'))
        invoice = SalesInvoice.objects.filter(organization=org).order_by('-id').first()
        order = PurchaseOrder.objects.filter(organization=org, status='approved').order_by('-id').first()
        for record, link, title in ((invoice, 'sales-api/invoices', 'Customer purchase order copy'), (order, 'procurement-api/orders', 'Vendor price confirmation email')):
            if record:
                self.attempt('attachment', files.upload_file, org, admin, {'title': title, 'category': 'Attachments', 'link_type': link, 'link_id': record.pk},
                             SimpleUploadedFile(title.lower().replace(' ', '-') + '.txt', f'{title} for {record.number}\n'.encode(), content_type='text/plain'))

        # ---- tasks about real records
        overdue = [i for i in SalesInvoice.objects.filter(organization=org).exclude(status='paid') if i.balance > 0 and i.due_date and i.due_date < today - timedelta(days=3)]
        late_invoice = overdue[0] if overdue else invoice
        late_order = PurchaseOrder.objects.filter(organization=org, status='approved', expected_date__lt=today).order_by('-id').first()
        running = WorkOrder.objects.filter(organization=org, status='in_progress').first()
        vendor = Vendor.objects.filter(organization=org).first()
        ids = lambda *names: [self.users[n].pk for n in names]
        make_task = lambda user, data: self.attempt('task ' + data['title'], tasks.create_task, org, user, data)
        specs = [
            (self.users['Nisha'], {'title': f'Chase payment on {late_invoice.number}', 'priority': 'high', 'due_date': today + timedelta(days=2), 'assignee_ids': ids('Kavita'),
                                   'description': f'{late_invoice.customer.name} is past the due date. Call their accounts team and confirm the payment date.',
                                   'links': [{'type': 'sales-api/invoices', 'id': late_invoice.pk}, {'type': 'sales-api/customers', 'id': late_invoice.customer_id}]}, None),
            (admin, {'title': 'Confirm delivery date with the motor vendor', 'priority': 'urgent', 'due_date': today, 'assignee_ids': ids('Hetal'),
                     'description': 'The DC motor order is part-delivered. We need the balance 70 pieces before the next centrifuge run.',
                     'links': [{'type': 'procurement-api/orders', 'id': late_order.pk}] if late_order else []}, 'comment'),
            (self.users['Vikram'], {'title': 'Reduce scrap on the incubator line', 'priority': 'normal', 'due_date': today + timedelta(days=9), 'assignee_ids': ids('Rahul', 'Aditi', 'Vikram'),
                                    'description': 'Review the last three batches and propose a fixture change for the stainless sheet cutting step.',
                                    'links': [{'type': 'production-api/work-orders', 'id': running.pk}] if running else []}, 'progress'),
            (admin, {'title': 'Renew product liability insurance', 'priority': 'normal', 'due_date': today + timedelta(days=21), 'assignee_ids': ids('Rahul', 'Mehul'),
                     'description': 'Collect three quotes and compare cover limits before the renewal date.'}, None),
            (self.users['Pooja'], {'title': 'Close December attendance and share with payroll', 'priority': 'high', 'due_date': today + timedelta(days=17), 'assignee_ids': ids('Pooja'),
                                   'description': 'Check half days and missing check-outs before the payroll run.'}, None),
            (admin, {'title': 'Finalise Q4 price list for resellers', 'priority': 'normal', 'due_date': today - timedelta(days=4), 'assignee_ids': ids('Nisha'),
                     'description': 'Updated reseller discounts for LabMart and Medico Supplies.'}, 'done'),
            (self.users['Mehul'], {'title': 'Reconcile November bank statement', 'priority': 'normal', 'due_date': today - timedelta(days=6), 'assignee_ids': ids('Kavita'), 'description': 'Match every NEFT entry against the bill payments.'}, 'done'),
            (admin, {'title': 'Review vendor quotations for pH electrodes', 'priority': 'high', 'due_date': today + timedelta(days=4), 'assignee_ids': ids('Rahul', 'Hetal', 'Aditi'),
                     'description': 'Compare Aqua-Sense against the second source. Quality should confirm the electrode spec first.',
                     'links': [{'type': 'procurement-api/vendors', 'id': vendor.pk}] if vendor else []}, None),
        ]
        for user, data, extra in specs:
            task = make_task(user, data)
            if task is None:
                continue
            first_assignee = get_user_model().objects.get(pk=data['assignee_ids'][0])
            if extra == 'done':
                tasks.change_status(task, first_assignee, 'done')
            elif extra == 'progress':
                tasks.change_status(task, first_assignee, 'in_progress')
                tasks.add_comment(task, first_assignee, 'Pulled the scrap log for September to November. Cutting waste is highest on the 1.2 mm sheet.')
            elif extra == 'comment':
                tasks.add_comment(task, first_assignee, 'Called them this morning. They promised dispatch by Thursday and will send the LR number.')
        send_reminders(org)
        self.stdout.write('Assets, documents, tasks and reminders created.')

    # --- time stamps -----------------------------------------------------------
    BACKDATE = [('Sales.SalesQuotation', 'quotation_date'), ('Sales.SalesOrder', 'order_date'), ('Sales.Delivery', 'delivery_date'), ('Sales.SalesInvoice', 'invoice_date'),
                ('Sales.CreditNote', 'credit_date'), ('Sales.SalesReturn', 'return_date'), ('Sales.InvoicePayment', 'payment_date'),
                ('Procurement.PurchaseRequest', 'request_date'), ('Procurement.VendorQuotation', 'quotation_date'), ('Procurement.PurchaseOrder', 'order_date'),
                ('Procurement.GoodsReceipt', 'receipt_date'), ('Procurement.PurchaseReturn', 'return_date'), ('Inventory.StockEntry', 'entry_date'),
                ('Production.WorkOrder', 'planned_start'), ('Finance.Journal', 'journal_date'), ('Finance.Bill', 'bill_date'), ('Finance.BillPayment', 'payment_date'),
                ('HR.PayrollRun', 'pay_date')]
    STAMPS = ('approved_at', 'confirmed_at', 'posted_at', 'issued_at', 'decided_at', 'completed_at', 'submitted_at', 'paid_at', 'released_at')

    def backdate(self):
        """Documents were created by running the story now; give each the date it belongs to, so lists, 'issued on' lines and the activity log read like real history."""
        from datetime import datetime

        from django.apps import apps
        from django.utils.timezone import make_aware

        from Core.models import AuditEntry

        known = {}
        for label, field in self.BACKDATE:
            model = apps.get_model(label)
            names = {f.name for f in model._meta.concrete_fields}
            if field not in names:
                continue
            stamps = [name for name in self.STAMPS if name in names]
            for pk, day, in model.objects.filter(**{'Sales.InvoicePayment': {'invoice__organization': self.org}, 'Finance.BillPayment': {'bill__organization': self.org}}.get(label, {'organization': self.org})).values_list('pk', field):
                if day is None:
                    continue
                day = min(day, self.today)
                when = make_aware(datetime.combine(day, time(10, 0)) + timedelta(minutes=pk % 240))
                known[(label, str(pk))] = when
                changes = {'created_at': when, 'updated_at': when} if 'created_at' in names else {}
                changes.update({name: when + timedelta(hours=1) for name in stamps})
                if changes:
                    model.objects.filter(pk=pk).update(**{k: v for k, v in changes.items() if k in names})
        entries, last, seen = [], None, defaultdict(int)
        for entry in AuditEntry.objects.filter(organization=self.org).order_by('id'):
            key = (entry.model_label, entry.object_id)
            when = known.get(key)
            if when is not None:
                last = when + timedelta(minutes=seen[key] * 7)
                seen[key] += 1
            if last is not None:
                entry.created_at = last
                entries.append(entry)
        AuditEntry.objects.bulk_update(entries, ['created_at'], batch_size=500)
