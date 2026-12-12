from datetime import date, time, timedelta
from decimal import Decimal

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from AccessControl.services import save_role
from Finance import services as books
from Finance.models import Journal
from HR import services
from HR.models import (
    Asset, AssetCategory, Attendance, Employee, EmployeeDocument, Holiday, IdentityType, LeaveRequest, LeaveType, PayrollRun,
    SalaryComponent,
)
from Organization.models import Department
from Organization.services import create_organization, set_module_enabled
from UserDetail.services import create_member
from utils.exceptions import ServiceError

PASSWORD = 'Str0ng-Pass-123!'
D = Decimal

# A fixed month with 21 working days: December 2026 starts on a Tuesday and has 23, less two holidays below.
YEAR, MONTH = 2026, 12


class HRCase(TestCase):
    def setUp(self):
        cache.clear()
        self.org, self.admin = create_organization(name='Acme', slug='acme', admin_email='admin@acme.test',
                                                   admin_password=PASSWORD, module_keys=['hr', 'finance'])
        self.annual = LeaveType.objects.create(organization=self.org, name='Annual', annual_days=D('10'), paid=True)
        self.unpaid = LeaveType.objects.create(organization=self.org, name='Unpaid', annual_days=D('0'), paid=False)
        Holiday.objects.create(organization=self.org, holiday_date=date(2026, 12, 25), name='Christmas')
        Holiday.objects.create(organization=self.org, holiday_date=date(2026, 12, 24), name='Eve')
        self.asha = self.employee('Asha', 'Rao', '2100.00', date(2025, 1, 1))
        self.ben = self.employee('Ben', 'Cole', '4200.00', date(2025, 6, 1))

    def employee(self, first, last, salary, hired, **extra):
        return Employee.objects.create(organization=self.org, code=services.next_employee_code(self.org), first_name=first,
                                       last_name=last, hire_date=hired, basic_salary=D(salary), **extra)

    def mark(self, employee, day, status):
        Attendance.objects.create(organization=self.org, employee=employee, work_date=day, status=status)


class WorkingDayTests(HRCase):
    def test_weekends_and_holidays_are_not_working_days(self):
        days = services.working_dates(self.org, date(2026, 12, 21), date(2026, 12, 27))     # Mon-Sun, 24th and 25th are holidays
        self.assertEqual(days, [date(2026, 12, 21), date(2026, 12, 22), date(2026, 12, 23)])
        self.assertEqual(len(services.working_dates(self.org, date(2026, 12, 1), date(2026, 12, 31))), 21)


class LeaveTests(HRCase):
    def request(self, employee=None, start=date(2026, 12, 7), end=date(2026, 12, 9), leave_type=None):
        return services.create_leave(self.org, self.admin, {
            'employee_id': (employee or self.asha).pk, 'leave_type_id': (leave_type or self.annual).pk,
            'start_date': start, 'end_date': end, 'reason': 'Family'})

    def test_days_exclude_weekends_and_holidays(self):
        leave = self.request(start=date(2026, 12, 23), end=date(2026, 12, 28))        # Wed, (Thu, Fri holidays), (weekend), Mon
        self.assertEqual(leave.days, D('2'))

    def test_overlaps_and_allowances_are_refused(self):
        self.request()
        with self.assertRaises(ServiceError):
            self.request(start=date(2026, 12, 9), end=date(2026, 12, 10))
        with self.assertRaises(ServiceError):
            self.request(start=date(2026, 12, 14), end=date(2026, 12, 31))            # more than the 10 days a year left
        with self.assertRaises(ServiceError):
            self.request(start=date(2026, 12, 26), end=date(2026, 12, 27))            # a weekend only
        with self.assertRaises(ServiceError):
            self.request(start=date(2026, 12, 30), end=date(2027, 1, 2))              # crosses a year

    def test_approving_marks_attendance_and_cancelling_clears_it(self):
        leave = self.request()
        services.approve_leave(leave, self.admin, 'Enjoy')
        self.assertEqual(Attendance.objects.filter(employee=self.asha, status=Attendance.LEAVE).count(), 3)
        balance = next(b for b in services.leave_balances(self.asha, 2026) if b['name'] == 'Annual')
        self.assertEqual((balance['used'], balance['remaining']), (D('3'), D('7')))
        services.cancel_leave(leave, self.admin)
        self.assertFalse(Attendance.objects.filter(employee=self.asha).exists())
        leave.refresh_from_db()
        self.assertEqual(leave.status, LeaveRequest.CANCELLED)

    def test_people_cannot_approve_their_own_leave(self):
        linked = Employee.objects.get(pk=self.asha.pk)
        linked.user = self.admin
        linked.save()
        leave = self.request()
        with self.assertRaises(ServiceError):
            services.approve_leave(leave, self.admin)

    def test_rejected_requests_leave_no_trace(self):
        leave = services.reject_leave(self.request(), self.admin, 'Busy week')
        self.assertEqual((leave.status, leave.decision_note), (LeaveRequest.REJECTED, 'Busy week'))
        self.assertFalse(Attendance.objects.exists())
        self.request()                                                                 # the same days can be requested again


class AttendanceTests(HRCase):
    def test_saving_a_day_and_the_month_summary(self):
        day = date(2026, 12, 2)
        entries = [{'employee_id': self.asha.pk, 'status': 'present', 'check_in': time(9), 'check_out': time(17)},
                   {'employee_id': self.ben.pk, 'status': 'absent'}]
        self.assertEqual(services.save_day(self.org, self.admin, day, entries), 2)
        sheet = services.day_sheet(self.org, day)
        self.assertEqual({r['name']: r['status'] for r in sheet['rows']}, {'Asha Rao': 'present', 'Ben Cole': 'absent'})
        summary = services.month_summary(self.org, 2026, 12)
        self.assertEqual(summary['working_days'], 21)
        self.assertEqual({r['name']: (r['present'], r['absent']) for r in summary['rows']}, {'Asha Rao': (1, 0), 'Ben Cole': (0, 1)})

    def test_future_days_and_bad_times_are_refused(self):
        with self.assertRaises(ServiceError):
            services.save_day(self.org, self.admin, timezone.localdate() + timedelta(days=1), [])
        with self.assertRaises(ServiceError):
            services.save_day(self.org, self.admin, date(2026, 12, 2), [
                {'employee_id': self.asha.pk, 'status': 'present', 'check_in': time(17), 'check_out': time(9)}])

    def test_days_on_approved_leave_are_protected(self):
        leave = services.create_leave(self.org, self.admin, {'employee_id': self.asha.pk, 'leave_type_id': self.annual.pk,
                                                             'start_date': date(2026, 12, 7), 'end_date': date(2026, 12, 7)})
        services.approve_leave(leave, self.admin)
        with self.assertRaises(ServiceError):
            services.save_day(self.org, self.admin, date(2026, 12, 7), [{'employee_id': self.asha.pk, 'status': 'present'}])
        with self.assertRaises(ServiceError):
            services.save_day(self.org, self.admin, date(2026, 12, 8), [{'employee_id': self.asha.pk, 'status': 'leave'}])

    def test_people_not_yet_hired_are_not_on_the_sheet(self):
        self.employee('Cara', 'New', '1000', date(2026, 12, 15))
        self.assertEqual(len(services.day_sheet(self.org, date(2026, 12, 2))['rows']), 2)
        self.assertEqual(len(services.day_sheet(self.org, date(2026, 12, 16))['rows']), 3)


class PayrollTests(HRCase):
    def run_for_december(self):
        return services.generate_payroll(self.org, self.admin, {'year': YEAR, 'month': MONTH})

    def test_pay_follows_salary_and_absences(self):
        self.mark(self.asha, date(2026, 12, 2), Attendance.ABSENT)
        self.mark(self.asha, date(2026, 12, 3), Attendance.HALF_DAY)
        leave = services.create_leave(self.org, self.admin, {'employee_id': self.ben.pk, 'leave_type_id': self.unpaid.pk,
                                                             'start_date': date(2026, 12, 7), 'end_date': date(2026, 12, 8)})
        services.approve_leave(leave, self.admin)
        run = self.run_for_december()
        lines = {l.employee.first_name: l for l in run.lines.all()}
        self.assertEqual(run.working_days, 21)
        self.assertEqual((lines['Asha'].absent_days, lines['Asha'].absence_deduction, lines['Asha'].net_pay), (D('1.5'), D('150.00'), D('1950.00')))
        self.assertEqual((lines['Ben'].absent_days, lines['Ben'].absence_deduction, lines['Ben'].net_pay), (D('2'), D('400.00'), D('3800.00')))
        self.assertEqual((run.total_gross, run.total_deductions, run.total_net), (D('6300.00'), D('550.00'), D('5750.00')))

    def test_paid_leave_is_not_deducted_and_new_hires_are_prorated(self):
        paid = services.create_leave(self.org, self.admin, {'employee_id': self.asha.pk, 'leave_type_id': self.annual.pk,
                                                            'start_date': date(2026, 12, 7), 'end_date': date(2026, 12, 8)})
        services.approve_leave(paid, self.admin)
        self.employee('Cara', 'New', '2100.00', date(2026, 12, 15))                    # 11 of 21 working days
        lines = {l.employee.first_name: l for l in self.run_for_december().lines.all()}
        self.assertEqual(lines['Asha'].absence_deduction, D('0.00'))
        self.assertEqual((lines['Cara'].payable_days, lines['Cara'].basic_salary), (D('11'), D('1100.00')))

    def test_one_run_per_month_and_empty_months_are_refused(self):
        self.run_for_december()
        with self.assertRaises(ServiceError):
            self.run_for_december()
        with self.assertRaises(ServiceError):
            services.generate_payroll(self.org, self.admin, {'year': 2020, 'month': 1})

    def test_adjusting_payslips_then_approving_and_paying_posts_to_finance(self):
        run = self.run_for_december()
        asha = run.lines.get(employee=self.asha)
        services.update_payroll(run, self.admin, {'lines': [{'id': asha.pk, 'allowances': D('100'), 'other_deductions': D('50'), 'notes': 'Bonus'}]})
        run.refresh_from_db()
        self.assertEqual((run.total_gross, run.total_deductions, run.total_net), (D('6400.00'), D('50.00'), D('6350.00')))
        with self.assertRaises(ServiceError):
            services.update_payroll(run, self.admin, {'lines': [{'id': asha.pk, 'other_deductions': D('99999')}]})

        services.approve_payroll(run, self.admin)
        self.assertEqual(books.account_balance(self.org, '6100'), D('6400'))
        self.assertEqual((books.account_balance(self.org, '2200'), books.account_balance(self.org, '2210')), (D('6350'), D('50')))
        with self.assertRaises(ServiceError):
            services.update_payroll(run, self.admin, {'notes': 'late'})

        services.pay_payroll(run, self.admin, {'method': 'bank'})
        self.assertEqual((books.account_balance(self.org, '2200'), books.account_balance(self.org, '1010')), (D('0'), D('-6350')))
        with self.assertRaises(ServiceError):
            services.cancel_payroll(run, self.admin)
        trial = books.trial_balance(self.org)
        self.assertEqual(trial['total_debit'], trial['total_credit'])

    def test_cancelling_an_approved_run_reverses_the_books(self):
        run = services.approve_payroll(self.run_for_december(), self.admin)
        services.cancel_payroll(run, self.admin)
        self.assertEqual((books.account_balance(self.org, '6100'), books.account_balance(self.org, '2200')), (D('0'), D('0')))
        self.assertEqual(self.run_for_december().status, PayrollRun.DRAFT)              # the month can be run again

    def test_nothing_is_posted_without_finance(self):
        set_module_enabled(self.org, 'finance', False)
        services.approve_payroll(self.run_for_december(), self.admin)
        self.assertFalse(Journal.objects.filter(organization=self.org).exists())


class ApiTests(HRCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.login('admin@acme.test')

    def login(self, email, client=None):
        cache.clear()
        client = client or self.client
        reply = client.post('/user-api/auth/', {'email': email, 'password': PASSWORD}, format='json', HTTP_HOST='acme.localhost')
        self.assertEqual(reply.status_code, 200, reply.content)

    def member(self, email, permissions):
        role = save_role(self.org, self.admin, {'name': f'Role {email}', 'permissions': permissions})
        return create_member(self.org, self.admin, {'email': email, 'password': PASSWORD, 'all_branches': True, 'role_ids': [role.pk]})

    def test_employee_crud_codes_and_validation(self):
        department = Department.objects.create(organization=self.org, name='Ops', code='OPS')
        created = self.client.post('/hr-api/employees/', {'first_name': 'Dev', 'hire_date': '2026-01-05', 'basic_salary': '3000',
                                                          'department': department.pk, 'designation': 'Planner'}, format='json')
        self.assertEqual(created.status_code, 201, created.content)
        data = created.json()['data']
        self.assertEqual((data['code'], data['department_name'], data['basic_salary']), ('E-00003', 'Ops', '3000.00'))
        bad = self.client.post('/hr-api/employees/', {'first_name': 'X', 'hire_date': '2026-05-01', 'end_date': '2026-04-01'}, format='json')
        self.assertEqual(bad.status_code, 400)
        other, _ = create_organization(name='Globex', slug='globex', admin_email='g@globex.test', admin_password=PASSWORD, module_keys=['hr'])
        foreign = Department.objects.create(organization=other, name='Foreign', code='F')
        self.assertEqual(self.client.post('/hr-api/employees/', {'first_name': 'Y', 'hire_date': '2026-01-01', 'department': foreign.pk}, format='json').status_code, 400)
        self.assertEqual(self.client.delete(f"/hr-api/employees/{data['id']}/").status_code, 200)

    def test_user_links_must_be_unique_and_in_the_organization(self):
        member = self.member('linked@acme.test', [{'code': 'hr.leave.view', 'scope': 'own'}])
        reply = self.client.put(f'/hr-api/employees/{self.asha.pk}/', {'user': member.user_id}, format='json')
        self.assertEqual(reply.status_code, 200, reply.content)
        again = self.client.put(f'/hr-api/employees/{self.ben.pk}/', {'user': member.user_id}, format='json')
        self.assertEqual(again.status_code, 400)

    def test_salaries_and_personal_details_are_hidden_without_permission(self):
        Employee.objects.filter(pk=self.asha.pk).update(bank_name='First Bank')
        self.member('clerk@acme.test', [{'code': 'hr.employee.view'}])
        self.member('timekeeper@acme.test', [{'code': 'hr.attendance.view'}, {'code': 'hr.attendance.manage'}])
        clerk, keeper = APIClient(), APIClient()
        self.login('clerk@acme.test', clerk)
        row = clerk.get(f'/hr-api/employees/{self.asha.pk}/').json()['data']
        self.assertNotIn('basic_salary', row)
        self.assertEqual(row['bank_name'], 'First Bank')
        self.assertEqual(clerk.put(f'/hr-api/employees/{self.asha.pk}/', {'basic_salary': '9'}, format='json').status_code, 403)
        self.login('timekeeper@acme.test', keeper)
        row = keeper.get(f'/hr-api/employees/{self.asha.pk}/').json()['data']
        self.assertNotIn('basic_salary', row)
        self.assertNotIn('bank_name', row)

    def test_leave_self_service_is_limited_to_the_own_employee(self):
        member = self.member('asha@acme.test', [{'code': 'hr.leave.view', 'scope': 'own'}, {'code': 'hr.leave.manage', 'scope': 'own'}])
        Employee.objects.filter(pk=self.asha.pk).update(user=member.user)
        me = APIClient()
        self.login('asha@acme.test', me)
        self.assertEqual(me.get('/hr-api/employees/me/').json()['data']['code'], self.asha.code)
        body = {'leave_type_id': self.annual.pk, 'start_date': '2026-12-07', 'end_date': '2026-12-07'}
        self.assertEqual(me.post('/hr-api/leave/', {**body, 'employee_id': self.ben.pk}, format='json').status_code, 403)
        mine = me.post('/hr-api/leave/', {**body, 'employee_id': self.asha.pk}, format='json')
        self.assertEqual(mine.status_code, 201, mine.content)
        self.assertEqual(me.post(f"/hr-api/leave/{mine.json()['data']['id']}/approve/").status_code, 403)
        self.assertEqual(me.get('/hr-api/employees/').status_code, 403)
        self.assertEqual(me.get('/hr-api/leave/').json()['data']['count'], 1)

        approved = self.client.post(f"/hr-api/leave/{mine.json()['data']['id']}/approve/", {'note': 'ok'}, format='json')
        self.assertEqual(approved.status_code, 200, approved.content)
        self.assertEqual(approved.json()['data']['status'], 'approved')

    def test_attendance_and_payroll_endpoints(self):
        saved = self.client.post('/hr-api/attendance/', {'date': '2026-12-02', 'entries': [
            {'employee_id': self.asha.pk, 'status': 'present', 'check_in': '09:00:00'}, {'employee_id': self.ben.pk, 'status': 'absent'}]}, format='json')
        self.assertEqual(saved.status_code, 200, saved.content)
        sheet = self.client.get('/hr-api/attendance/?date=2026-12-02').json()['data']
        self.assertEqual(len(sheet['rows']), 2)
        self.assertEqual(self.client.get('/hr-api/attendance/summary/?year=2026&month=12').json()['data']['working_days'], 21)
        self.assertEqual(self.client.get('/hr-api/attendance/?date=nonsense').status_code, 400)

        run = self.client.post('/hr-api/payroll/', {'year': 2026, 'month': 12}, format='json')
        self.assertEqual(run.status_code, 201, run.content)
        run_id = run.json()['data']['id']
        line = run.json()['data']['lines'][0]
        edited = self.client.put(f'/hr-api/payroll/{run_id}/', {'lines': [{'id': line['id'], 'allowances': '25'}]}, format='json')
        self.assertEqual(edited.status_code, 200, edited.content)
        self.assertEqual(self.client.post(f'/hr-api/payroll/{run_id}/approve/').status_code, 200)
        paid = self.client.post(f'/hr-api/payroll/{run_id}/pay/', {'method': 'bank'}, format='json')
        self.assertEqual(paid.status_code, 200, paid.content)
        self.assertEqual(paid.json()['data']['status'], 'paid')

    def test_payroll_needs_its_own_permissions(self):
        self.member('hr@acme.test', [{'code': 'hr.payroll.view'}, {'code': 'hr.payroll.manage'}])
        hr = APIClient()
        self.login('hr@acme.test', hr)
        run = hr.post('/hr-api/payroll/', {'year': 2026, 'month': 12}, format='json')
        self.assertEqual(run.status_code, 201, run.content)
        self.assertEqual(hr.post(f"/hr-api/payroll/{run.json()['data']['id']}/approve/").status_code, 403)

    def test_module_off_blocks_the_api(self):
        set_module_enabled(self.org, 'hr', False)
        self.assertEqual(self.client.get('/hr-api/employees/').status_code, 403)



class SettingsTests(HRCase):
    def test_defaults_and_validation(self):
        config = services.get_settings(self.org)
        self.assertEqual((config.half_day_enabled, config.half_day_after, list(config.weekly_off_days)), (True, time(12, 0), [5, 6]))
        with self.assertRaises(ServiceError):
            services.update_settings(self.org, {'half_day_after': time(8, 0)})                  # before the working day starts
        with self.assertRaises(ServiceError):
            services.update_settings(self.org, {'weekly_off_days': [0, 1, 2, 3, 4, 5, 6]})
        with self.assertRaises(ServiceError):
            services.update_settings(self.org, {'work_end': time(8, 0)})
        services.update_settings(self.org, {'half_day_after': time(13, 30), 'payroll_basis': 'fixed_days', 'payroll_fixed_days': 30})
        self.assertEqual(services.get_settings(self.org).half_day_after, time(13, 30))

    def test_weekly_off_days_change_what_a_working_day_is(self):
        services.update_settings(self.org, {'weekly_off_days': [4, 5]})                          # Friday and Saturday off, Sunday works
        days = services.working_dates(self.org, date(2026, 12, 21), date(2026, 12, 27))
        self.assertEqual(days[-1], date(2026, 12, 27))
        self.assertNotIn(date(2026, 12, 25), days)

    def test_half_day_rule_decides_the_status_and_can_be_switched_off(self):
        day = date(2026, 12, 2)
        entries = [{'employee_id': self.asha.pk, 'status': 'auto', 'check_in': time(9, 5), 'check_out': time(17, 0)},
                   {'employee_id': self.ben.pk, 'status': 'auto', 'check_in': time(13, 0), 'check_out': time(17, 0)}]
        services.save_day(self.org, self.admin, day, entries)
        self.assertEqual({a.employee.first_name: a.status for a in Attendance.objects.filter(work_date=day)}, {'Asha': 'present', 'Ben': 'half_day'})

        services.update_settings(self.org, {'half_day_after': time(14, 0)})                      # the company moves its cut-off
        services.save_day(self.org, self.admin, day, entries)
        self.assertEqual(Attendance.objects.get(employee=self.ben, work_date=day).status, 'present')

        services.update_settings(self.org, {'half_day_enabled': False})
        services.save_day(self.org, self.admin, day, [{'employee_id': self.ben.pk, 'status': 'auto', 'check_in': time(15, 0)}])
        self.assertEqual(Attendance.objects.get(employee=self.ben, work_date=day).status, 'present')

    def test_leaving_early_is_a_half_day_and_lateness_is_flagged(self):
        services.update_settings(self.org, {'late_enabled': True, 'late_after': time(9, 30)})
        day = date(2026, 12, 3)
        services.save_day(self.org, self.admin, day, [
            {'employee_id': self.asha.pk, 'status': 'auto', 'check_in': time(9, 0), 'check_out': time(11, 0)},
            {'employee_id': self.ben.pk, 'status': 'auto', 'check_in': time(10, 0), 'check_out': time(17, 0)}])
        rows = {a.employee.first_name: a for a in Attendance.objects.filter(work_date=day)}
        self.assertEqual((rows['Asha'].status, rows['Asha'].is_late), ('half_day', False))
        self.assertEqual((rows['Ben'].status, rows['Ben'].is_late), ('present', True))
        with self.assertRaises(ServiceError):
            services.save_day(self.org, self.admin, day, [{'employee_id': self.asha.pk, 'status': 'auto'}])    # no clock time to go on

    def test_leave_can_skip_approval(self):
        services.update_settings(self.org, {'leave_needs_approval': False})
        leave = services.create_leave(self.org, self.admin, {'employee_id': self.asha.pk, 'leave_type_id': self.annual.pk,
                                                             'start_date': date(2026, 12, 7), 'end_date': date(2026, 12, 7)})
        self.assertEqual(leave.status, LeaveRequest.APPROVED)
        self.assertTrue(Attendance.objects.filter(employee=self.asha, status='leave').exists())


class ComponentPayrollTests(HRCase):
    def components(self):
        self.housing = SalaryComponent.objects.create(organization=self.org, name='Housing', kind='earning', calculation='percent_basic',
                                                      value=D('10'), applies_to_all=True)
        self.meal = SalaryComponent.objects.create(organization=self.org, name='Meal allowance', kind='earning', calculation='fixed', value=D('100'))
        self.tax = SalaryComponent.objects.create(organization=self.org, name='Income tax', kind='deduction', calculation='percent_gross',
                                                  value=D('5'), applies_to_all=True)
        self.pension = SalaryComponent.objects.create(organization=self.org, name='Pension', kind='deduction', calculation='percent_basic',
                                                      value=D('3'), applies_to_all=True)

    def lines(self):
        run = services.generate_payroll(self.org, self.admin, {'year': YEAR, 'month': MONTH})
        return run, {l.employee.first_name: l for l in run.lines.all()}

    def test_components_flow_into_the_payslip(self):
        self.components()
        run, lines = self.lines()
        asha = lines['Asha']                                              # basic 2100: housing 210, gross 2310, tax 115.50, pension 63
        self.assertEqual((asha.earnings_total, asha.deductions_total, asha.net_pay), (D('210.00'), D('178.50'), D('2131.50')))
        self.assertEqual({i.name: i.amount for i in asha.items.all()}, {'Housing': D('210.00'), 'Income tax': D('115.50'), 'Pension': D('63.00')})
        self.assertEqual((run.total_gross, run.total_deductions), (D('6930.00'), D('535.50')))

    def test_employees_can_opt_in_opt_out_and_have_their_own_amount(self):
        self.components()
        services.set_employee_components(self.asha, self.admin, [
            {'component_id': self.meal.pk, 'enabled': True, 'value': None},
            {'component_id': self.tax.pk, 'enabled': False}, {'component_id': self.housing.pk, 'enabled': True, 'value': D('20')}])
        lines = self.lines()[1]
        self.assertEqual({i.name: i.amount for i in lines['Asha'].items.all()}, {'Meal allowance': D('100.00'), 'Housing': D('420.00'), 'Pension': D('63.00')})
        self.assertEqual(lines['Ben'].items.count(), 3)
        structure = services.salary_structure(self.ben)
        self.assertEqual((structure['gross'], structure['net']), (D('4620.00'), D('4263.00')))
        with self.assertRaises(ServiceError):
            services.set_employee_components(self.asha, self.admin, [{'component_id': 99999}])

    def test_fixed_amounts_are_prorated_and_deductions_never_exceed_pay(self):
        self.employee('Cara', 'New', '2100.00', date(2026, 12, 15))                     # 11 of 21 days
        meal = SalaryComponent.objects.create(organization=self.org, name='Meal', kind='earning', calculation='fixed', value=D('210'), applies_to_all=True)
        SalaryComponent.objects.create(organization=self.org, name='Loan repayment', kind='deduction', calculation='fixed', value=D('99999'), applies_to_all=True)
        lines = self.lines()[1]
        cara = lines['Cara']
        self.assertEqual({i.name: i.amount for i in cara.items.filter(kind='earning')}, {'Meal': D('110.00')})
        self.assertEqual(cara.net_pay, D('0.00'))                                       # the loan took everything it could, not more
        self.assertEqual(lines['Asha'].net_pay, D('0.00'))

    def test_manual_adjustments_sit_on_top_of_components(self):
        self.components()
        run, lines = self.lines()
        services.update_payroll(run, self.admin, {'lines': [{'id': lines['Ben'].pk, 'allowances': D('50'), 'other_deductions': D('20')}]})
        ben = run.lines.get(employee=self.ben)
        self.assertEqual(ben.net_pay, ben.basic_salary + ben.earnings_total + D('50') - ben.deductions_total - D('20'))

    def test_the_day_rate_basis_is_the_companys_choice(self):
        self.mark(self.asha, date(2026, 12, 2), Attendance.ABSENT)
        services.update_settings(self.org, {'payroll_basis': 'fixed_days', 'payroll_fixed_days': 30})
        asha = self.lines()[1]['Asha']
        self.assertEqual(asha.absence_deduction, D('70.00'))                            # 2100 / 30
        services.cancel_payroll(PayrollRun.objects.get(), self.admin)
        services.update_settings(self.org, {'payroll_basis': 'calendar_days'})
        self.assertEqual(self.lines()[1]['Asha'].absence_deduction, (D('2100') / 31).quantize(D('0.01')))


class EmployeeProfileTests(HRCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        cache.clear()
        self.client.post('/user-api/auth/', {'email': 'admin@acme.test', 'password': PASSWORD}, format='json', HTTP_HOST='acme.localhost')

    def test_exit_needs_assets_back_and_cancels_future_leave(self):
        laptop = services.create_asset(self.org, self.admin, {'name': 'Laptop'})
        services.assign_asset(laptop, self.admin, {'employee_id': self.asha.pk})
        with self.assertRaises(ServiceError):
            services.mark_exit(self.asha, self.admin, {'exit_date': date(2026, 12, 11), 'reason': 'Resigned'})
        services.return_asset(laptop, self.admin, {})
        leave = services.create_leave(self.org, self.admin, {'employee_id': self.asha.pk, 'leave_type_id': self.annual.pk,
                                                             'start_date': date(2026, 12, 14), 'end_date': date(2026, 12, 15)})
        services.approve_leave(leave, self.admin)
        left = services.mark_exit(self.asha, self.admin, {'exit_date': date(2026, 12, 11), 'reason': 'Resigned'})
        leave.refresh_from_db()
        self.assertEqual((left.active, left.end_date, left.exit_reason, leave.status), (False, date(2026, 12, 11), 'Resigned', LeaveRequest.CANCELLED))
        self.assertFalse(Attendance.objects.filter(leave_request=leave).exists())
        with self.assertRaises(ServiceError):
            services.mark_exit(left, self.admin, {})
        run = services.generate_payroll(self.org, self.admin, {'year': 2026, 'month': 12})
        self.assertEqual(run.lines.get(employee=self.asha).payable_days, D('9'))        # paid up to the last day only
        services.reinstate_employee(left, self.admin)
        left.refresh_from_db()
        self.assertEqual((left.active, left.end_date), (True, None))

    def test_the_reminder_lists_what_is_still_empty(self):
        missing = services.missing_profile_fields(self.asha)
        self.assertIn('Emergency contact', missing)
        self.assertIn('Photo', missing)
        services.save_emergency_contact(self.asha, {'name': 'Mia', 'phone': '555-1', 'relationship': 'Sister', 'is_primary': True})
        self.assertNotIn('Emergency contact', services.missing_profile_fields(self.asha))
        with self.assertRaises(ServiceError):
            services.save_emergency_contact(self.asha, {'name': 'No phone'})
        services.save_emergency_contact(self.asha, {'name': 'Joe', 'phone': '555-2', 'is_primary': True})
        self.assertEqual(list(self.asha.emergency_contacts.filter(is_primary=True).values_list('name', flat=True)), ['Joe'])

    def test_emergency_contacts_and_profile_fields_through_the_api(self):
        reply = self.client.put(f'/hr-api/employees/{self.asha.pk}/', {
            'personal_phone': '555-0100', 'date_of_birth': '1990-04-02', 'marital_status': 'married', 'blood_group': 'O+',
            'spouse_name': 'Sam', 'bank_branch': 'Main', 'bank_code': 'XYZ1', 'permanent_address': '1 Long Road', 'reporting_to': self.ben.pk}, format='json')
        self.assertEqual(reply.status_code, 200, reply.content)
        self.assertEqual(reply.json()['data']['reporting_to_name'], 'Ben Cole')
        loop = self.client.put(f'/hr-api/employees/{self.ben.pk}/', {'reporting_to': self.asha.pk}, format='json')
        self.assertEqual(loop.status_code, 400)
        self.assertEqual(self.client.put(f'/hr-api/employees/{self.ben.pk}/', {'reporting_to': self.ben.pk}, format='json').status_code, 400)
        made = self.client.post(f'/hr-api/employees/{self.asha.pk}/emergency-contacts/', {'name': 'Mia', 'phone': '555-1', 'is_primary': True}, format='json')
        self.assertEqual(made.status_code, 201, made.content)
        contact_id = made.json()['data']['id']
        self.assertEqual(self.client.put(f'/hr-api/employees/{self.asha.pk}/emergency-contacts/{contact_id}/', {'phone': '555-9'}, format='json').json()['data']['phone'], '555-9')
        summary = self.client.get(f'/hr-api/employees/{self.asha.pk}/summary/').json()['data']
        self.assertEqual(len(summary['emergency_contacts']), 1)
        self.assertNotIn('Emergency contact', summary['missing_fields'])
        self.assertEqual(D(str(summary['salary']['basic'])), D('2100'))
        self.assertEqual(self.client.delete(f'/hr-api/employees/{self.asha.pk}/emergency-contacts/{contact_id}/').status_code, 200)

    def test_documents_are_typed_validated_and_only_served_to_the_right_people(self):
        passport = IdentityType.objects.create(organization=self.org, name='Passport', requires_expiry=True)
        url = f'/hr-api/employees/{self.asha.pk}/documents/'
        no_expiry = self.client.post(url, {'kind': 'identity', 'identity_type': passport.pk, 'number': 'P123'}, format='multipart')
        self.assertEqual(no_expiry.status_code, 400)
        ok = self.client.post(url, {'kind': 'identity', 'identity_type': passport.pk, 'number': 'P123', 'expiry_date': '2030-01-01',
                                    'file': SimpleUploadedFile('scan.pdf', b'%PDF-1.4 test', content_type='application/pdf')}, format='multipart')
        self.assertEqual(ok.status_code, 201, ok.content)
        document_id = ok.json()['data']['id']
        self.assertEqual(ok.json()['data']['identity_type_name'], 'Passport')
        self.assertNotIn('file', ok.json()['data'])
        self.assertEqual(self.client.get(f'/hr-api/documents/{document_id}/download/').status_code, 200)

        for name, content in (('virus.exe', b'MZ'), ('big.pdf', b'x' * (5 * 1024 * 1024 + 1))):
            bad = self.client.post(url, {'kind': 'cv', 'file': SimpleUploadedFile(name, content)}, format='multipart')
            self.assertEqual(bad.status_code, 400, name)
        self.assertEqual(self.client.post(url, {'kind': 'photo', 'file': SimpleUploadedFile('me.pdf', b'x')}, format='multipart').status_code, 400)
        first = self.client.post(url, {'kind': 'photo', 'file': SimpleUploadedFile('a.png', b'png')}, format='multipart')
        second = self.client.post(url, {'kind': 'photo', 'file': SimpleUploadedFile('b.png', b'png')}, format='multipart')
        self.assertEqual((first.status_code, second.status_code), (201, 201))
        self.assertEqual(EmployeeDocument.objects.filter(employee=self.asha, kind='photo').count(), 1)       # a new photo replaces the old one

        outsider, _ = create_organization(name='Globex', slug='globex', admin_email='g@globex.test', admin_password=PASSWORD, module_keys=['hr'])
        other = APIClient()
        cache.clear()
        other.post('/user-api/auth/', {'email': 'g@globex.test', 'password': PASSWORD}, format='json', HTTP_HOST='globex.localhost')
        self.assertEqual(other.get(f'/hr-api/documents/{document_id}/download/').status_code, 404)
        self.assertEqual(APIClient().get(f'/hr-api/documents/{document_id}/download/').status_code, 401)
        self.assertEqual(self.client.delete(f'/hr-api/documents/{document_id}/').status_code, 200)
        self.assertFalse(EmployeeDocument.objects.filter(pk=document_id).exists())

    def test_salary_endpoints_follow_the_salary_permission(self):
        housing = SalaryComponent.objects.create(organization=self.org, name='Housing', kind='earning', calculation='percent_basic', value=D('10'))
        role = save_role(self.org, self.admin, {'name': 'Clerk', 'permissions': [{'code': 'hr.employee.view'}, {'code': 'hr.employee.manage'}]})
        create_member(self.org, self.admin, {'email': 'clerk@acme.test', 'password': PASSWORD, 'all_branches': True, 'role_ids': [role.pk]})
        clerk = APIClient()
        cache.clear()
        clerk.post('/user-api/auth/', {'email': 'clerk@acme.test', 'password': PASSWORD}, format='json', HTTP_HOST='acme.localhost')
        self.assertEqual(clerk.get(f'/hr-api/employees/{self.asha.pk}/salary/').status_code, 403)
        self.assertNotIn('salary', clerk.get(f'/hr-api/employees/{self.asha.pk}/summary/').json()['data'])
        saved = self.client.put(f'/hr-api/employees/{self.asha.pk}/salary/', {'components': [{'component_id': housing.pk, 'enabled': True, 'value': '15'}]}, format='json')
        self.assertEqual(saved.status_code, 200, saved.content)
        self.assertEqual(D(str(saved.json()['data']['structure']['gross'])), D('2415'))
        self.assertEqual(self.client.put(f'/hr-api/employees/{self.asha.pk}/salary/', {'components': [{'component_id': housing.pk}, {'component_id': housing.pk}]}, format='json').status_code, 400)

    def test_component_rules(self):
        bad = self.client.post('/hr-api/components/', {'name': 'Bonus', 'kind': 'earning', 'calculation': 'percent_gross', 'value': '5'}, format='json')
        self.assertEqual(bad.status_code, 400)
        over = self.client.post('/hr-api/components/', {'name': 'Tax', 'kind': 'deduction', 'calculation': 'percent_gross', 'value': '150'}, format='json')
        self.assertEqual(over.status_code, 400)
        fine = self.client.post('/hr-api/components/', {'name': 'Tax', 'kind': 'deduction', 'calculation': 'percent_gross', 'value': '12.5', 'applies_to_all': True}, format='json')
        self.assertEqual(fine.status_code, 201, fine.content)
        self.assertEqual(self.client.post('/hr-api/components/', {'name': 'tax', 'kind': 'deduction', 'value': '1'}, format='json').status_code, 400)

    def test_settings_api(self):
        reply = self.client.post('/hr-api/settings/', {'half_day_after': '13:00', 'half_day_enabled': False, 'weekly_off_days': [6]}, format='json')
        self.assertEqual(reply.status_code, 200, reply.content)
        self.assertEqual(reply.json()['data']['settings']['weekly_off_days'], [6])
        self.assertFalse(self.client.get('/hr-api/settings/').json()['data']['settings']['half_day_enabled'])
        self.assertEqual(self.client.post('/hr-api/settings/', {'half_day_after': '07:00', 'half_day_enabled': True}, format='json').status_code, 400)


class AssetTests(HRCase):
    def setUp(self):
        super().setUp()
        self.laptops = AssetCategory.objects.create(organization=self.org, name='Laptop')
        self.laptop = services.create_asset(self.org, self.admin, {'name': 'MacBook Pro', 'category_id': self.laptops.pk, 'serial_number': 'SN-1',
                                                                    'purchase_cost': D('1999'), 'purchase_date': date(2026, 1, 5)})

    def kinds(self, asset=None):
        return [m.kind for m in (asset or self.laptop).movements.order_by('id')]

    def test_new_assets_get_a_tag_and_a_first_log_entry(self):
        self.assertEqual((self.laptop.number, self.laptop.status), ('AST-00001', Asset.AVAILABLE))
        self.assertEqual(self.kinds(), ['added'])
        with self.assertRaises(ServiceError):
            services.create_asset(self.org, self.admin, {'name': 'Duplicate', 'serial_number': 'sn-1'})

    def test_the_full_life_of_an_asset_is_logged(self):
        services.assign_asset(self.laptop, self.admin, {'employee_id': self.asha.pk, 'condition': 'New'})
        self.laptop.refresh_from_db()
        self.assertEqual((self.laptop.status, self.laptop.holder_id), (Asset.ASSIGNED, self.asha.pk))
        services.transfer_asset(self.laptop, self.admin, {'employee_id': self.ben.pk, 'notes': 'Project move'})
        services.return_asset(self.laptop, self.admin, {'condition': 'Scratched lid'})
        services.send_to_repair(self.laptop, self.admin, {'notes': 'New screen'})
        services.repair_done(self.laptop, self.admin, {})
        services.assign_asset(self.laptop, self.admin, {'employee_id': self.ben.pk})
        services.mark_asset_lost(self.laptop, self.admin, {'notes': 'Stolen'})
        self.laptop.refresh_from_db()
        self.assertEqual((self.laptop.status, self.laptop.holder_id), (Asset.LOST, None))
        self.assertEqual(self.kinds(), ['added', 'assigned', 'transferred', 'returned', 'repair_out', 'repair_back', 'assigned', 'lost'])
        transfer = self.laptop.movements.get(kind='transferred')
        self.assertEqual((transfer.from_employee, transfer.to_employee), (self.asha, self.ben))

    def test_invalid_moves_are_refused(self):
        with self.assertRaises(ServiceError):
            services.return_asset(self.laptop, self.admin, {})                                  # nothing to return
        services.assign_asset(self.laptop, self.admin, {'employee_id': self.asha.pk})
        for action, data in ((services.assign_asset, {'employee_id': self.ben.pk}), (services.transfer_asset, {'employee_id': self.asha.pk}),
                             (services.retire_asset, {}), (services.repair_done, {})):
            with self.assertRaises(ServiceError):
                action(self.laptop, self.admin, data)
        with self.assertRaises(ServiceError):
            services.assign_asset(self.laptop, self.admin, {'employee_id': 99999})
        services.return_asset(self.laptop, self.admin, {})
        with self.assertRaises(ServiceError):
            services.return_asset(self.laptop, self.admin, {'movement_date': timezone.localdate() + timedelta(days=1)})
        services.retire_asset(self.laptop, self.admin, {})
        with self.assertRaises(ServiceError):
            services.assign_asset(self.laptop, self.admin, {'employee_id': self.asha.pk})

    def test_api_flow_permissions_and_log(self):
        client = APIClient()
        cache.clear()
        client.post('/user-api/auth/', {'email': 'admin@acme.test', 'password': PASSWORD}, format='json', HTTP_HOST='acme.localhost')
        created = client.post('/hr-api/assets/', {'name': 'iPhone', 'category_id': self.laptops.pk, 'purchase_cost': '800'}, format='json')
        self.assertEqual(created.status_code, 201, created.content)
        asset_id = created.json()['data']['id']
        given = client.post(f'/hr-api/assets/{asset_id}/assign/', {'employee_id': self.asha.pk, 'condition': 'Good'}, format='json')
        self.assertEqual(given.status_code, 200, given.content)
        self.assertEqual(given.json()['data']['holder_name'], 'Asha Rao')
        self.assertEqual(client.get(f'/hr-api/assets/?employee={self.asha.pk}').json()['data']['count'], 1)
        summary = client.get(f'/hr-api/employees/{self.asha.pk}/summary/').json()['data']
        self.assertEqual([a['name'] for a in summary['assets']], ['iPhone'])
        returned = client.post(f'/hr-api/assets/{asset_id}/return/', {}, format='json')
        self.assertEqual(returned.json()['data']['status'], 'available')
        log = client.get(f'/hr-api/asset-movements/?employee={self.asha.pk}').json()['data']
        self.assertEqual([m['kind'] for m in log['results']], ['returned', 'assigned'])
        self.assertEqual(client.get('/hr-api/asset-movements/?kind=added').json()['data']['count'], 2)

        role = save_role(self.org, self.admin, {'name': 'Viewer', 'permissions': [{'code': 'hr.asset.view'}]})
        create_member(self.org, self.admin, {'email': 'viewer@acme.test', 'password': PASSWORD, 'all_branches': True, 'role_ids': [role.pk]})
        viewer = APIClient()
        cache.clear()
        viewer.post('/user-api/auth/', {'email': 'viewer@acme.test', 'password': PASSWORD}, format='json', HTTP_HOST='acme.localhost')
        self.assertEqual(viewer.get('/hr-api/assets/').status_code, 200)
        self.assertEqual(viewer.post(f'/hr-api/assets/{asset_id}/assign/', {'employee_id': self.ben.pk}, format='json').status_code, 403)
        self.assertEqual(viewer.post('/hr-api/assets/', {'name': 'x'}, format='json').status_code, 403)

    def test_other_organizations_assets_are_invisible(self):
        other, other_admin = create_organization(name='Globex', slug='globex', admin_email='g@globex.test', admin_password=PASSWORD, module_keys=['hr'])
        theirs = services.create_asset(other, other_admin, {'name': 'Their laptop'})
        client = APIClient()
        cache.clear()
        client.post('/user-api/auth/', {'email': 'admin@acme.test', 'password': PASSWORD}, format='json', HTTP_HOST='acme.localhost')
        self.assertEqual(client.get(f'/hr-api/assets/{theirs.pk}/').status_code, 404)
        self.assertEqual(client.post(f'/hr-api/assets/{theirs.pk}/assign/', {'employee_id': self.asha.pk}, format='json').status_code, 404)
        self.assertEqual(client.get(f'/hr-api/asset-movements/?asset={theirs.pk}').json()['data']['count'], 0)
