import os
import uuid
from datetime import time

from django.conf import settings
from django.db import models
from django.db.models import Q

from utils.document_models import ZERO, Document
from utils.models import TenantModel, TimeStampedModel


class LeaveType(TenantModel):
    name = models.CharField(max_length=100)
    annual_days = models.DecimalField(max_digits=5, decimal_places=1, default=ZERO, help_text='Days a year. 0 means no limit.')
    paid = models.BooleanField(default=True, help_text='Unpaid leave is deducted from salary.')
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']
        constraints = [models.UniqueConstraint(fields=['organization', 'name'], name='uniq_leave_type_name')]

    def __str__(self):
        return self.name


class Holiday(TenantModel):
    holiday_date = models.DateField()
    name = models.CharField(max_length=150)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['holiday_date']
        constraints = [models.UniqueConstraint(fields=['organization', 'holiday_date'], name='uniq_holiday_date')]

    def __str__(self):
        return f'{self.holiday_date} {self.name}'


class Employee(TenantModel):
    FULL_TIME, PART_TIME, CONTRACT, INTERN = 'full_time', 'part_time', 'contract', 'intern'
    TYPE_CHOICES = [(FULL_TIME, 'Full time'), (PART_TIME, 'Part time'), (CONTRACT, 'Contract'), (INTERN, 'Intern')]

    code = models.CharField(max_length=30)
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
                             help_text='The sign-in this person uses, when they have one.')
    department = models.ForeignKey('Organization.Department', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    branch = models.ForeignKey('Organization.Branch', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    designation = models.CharField(max_length=100, blank=True)
    employment_type = models.CharField(max_length=12, choices=TYPE_CHOICES, default=FULL_TIME)
    hire_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    basic_salary = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO, help_text='Monthly.')
    reporting_to = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL, related_name='reports')
    personal_phone = models.CharField(max_length=30, blank=True)
    address = models.CharField(max_length=255, blank=True, help_text='Current address.')
    permanent_address = models.CharField(max_length=255, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    marital_status = models.CharField(max_length=10, blank=True, choices=[
        ('single', 'Single'), ('married', 'Married'), ('divorced', 'Divorced'), ('widowed', 'Widowed')])
    anniversary_date = models.DateField(null=True, blank=True)
    blood_group = models.CharField(max_length=5, blank=True)
    father_name = models.CharField(max_length=150, blank=True)
    mother_name = models.CharField(max_length=150, blank=True)
    spouse_name = models.CharField(max_length=150, blank=True)
    bank_name = models.CharField(max_length=100, blank=True)
    bank_account = models.CharField(max_length=50, blank=True)
    bank_branch = models.CharField(max_length=100, blank=True)
    bank_code = models.CharField(max_length=30, blank=True, help_text='Routing, sort, SWIFT or branch code, whichever the bank uses.')
    exit_reason = models.CharField(max_length=255, blank=True)
    notes = models.TextField(blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['first_name', 'last_name']
        constraints = [
            models.UniqueConstraint(fields=['organization', 'code'], name='uniq_employee_code'),
            models.UniqueConstraint(fields=['organization', 'user'], condition=Q(user__isnull=False), name='uniq_employee_user'),
        ]

    @property
    def full_name(self):
        return f'{self.first_name} {self.last_name}'.strip()

    def __str__(self):
        return f'{self.code} {self.full_name}'


class LeaveRequest(Document):
    PENDING, APPROVED, REJECTED, CANCELLED = 'pending', 'approved', 'rejected', 'cancelled'
    STATUS_CHOICES = [(PENDING, 'Pending'), (APPROVED, 'Approved'), (REJECTED, 'Rejected'), (CANCELLED, 'Cancelled')]

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='leave_requests')
    leave_type = models.ForeignKey(LeaveType, on_delete=models.PROTECT, related_name='requests')
    start_date = models.DateField()
    end_date = models.DateField()
    days = models.DecimalField(max_digits=5, decimal_places=1)
    reason = models.CharField(max_length=255, blank=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['-id']
        constraints = [models.UniqueConstraint(fields=['organization', 'number'], name='uniq_leave_number')]

    def __str__(self):
        return self.number


class Attendance(TenantModel):
    PRESENT, ABSENT, HALF_DAY, LEAVE = 'present', 'absent', 'half_day', 'leave'
    STATUS_CHOICES = [(PRESENT, 'Present'), (ABSENT, 'Absent'), (HALF_DAY, 'Half day'), (LEAVE, 'On leave')]

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='attendance')
    work_date = models.DateField()
    status = models.CharField(max_length=10, choices=STATUS_CHOICES)
    check_in = models.TimeField(null=True, blank=True)
    check_out = models.TimeField(null=True, blank=True)
    is_late = models.BooleanField(default=False)
    notes = models.CharField(max_length=255, blank=True)
    leave_request = models.ForeignKey(LeaveRequest, null=True, blank=True, on_delete=models.SET_NULL, related_name='attendance')

    class Meta:
        ordering = ['work_date', 'employee_id']
        constraints = [models.UniqueConstraint(fields=['employee', 'work_date'], name='uniq_attendance_day')]


class PayrollRun(Document):
    DRAFT, APPROVED, PAID, CANCELLED = 'draft', 'approved', 'paid', 'cancelled'
    STATUS_CHOICES = [(DRAFT, 'Draft'), (APPROVED, 'Approved'), (PAID, 'Paid'), (CANCELLED, 'Cancelled')]

    period_year = models.PositiveSmallIntegerField()
    period_month = models.PositiveSmallIntegerField()
    period_start = models.DateField()
    period_end = models.DateField()
    pay_date = models.DateField(null=True, blank=True)
    working_days = models.PositiveSmallIntegerField(default=0)
    total_gross = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)
    total_deductions = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)
    total_net = models.DecimalField(max_digits=16, decimal_places=2, default=ZERO)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    approved_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    paid_method = models.CharField(max_length=10, blank=True)

    class Meta:
        ordering = ['-period_year', '-period_month', '-id']
        constraints = [
            models.UniqueConstraint(fields=['organization', 'number'], name='uniq_payroll_number'),
            models.UniqueConstraint(fields=['organization', 'period_year', 'period_month'], condition=~Q(status='cancelled'),
                                    name='uniq_payroll_period'),
        ]

    def __str__(self):
        return self.number


class PayrollLine(models.Model):
    run = models.ForeignKey(PayrollRun, on_delete=models.CASCADE, related_name='lines')
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='payslips')
    payable_days = models.DecimalField(max_digits=5, decimal_places=1, default=ZERO)
    absent_days = models.DecimalField(max_digits=5, decimal_places=1, default=ZERO)
    basic_salary = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    earnings_total = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO, help_text='Earnings from salary components.')
    allowances = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO, help_text='Extra pay added by hand.')
    absence_deduction = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    deductions_total = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO, help_text='Deductions from salary components, such as tax.')
    other_deductions = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO, help_text='Extra deductions made by hand.')
    net_pay = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    notes = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['employee__first_name', 'employee__last_name', 'id']

    @property
    def gross_pay(self):
        return self.basic_salary + self.earnings_total + self.allowances

    @property
    def deductions(self):
        return self.absence_deduction + self.deductions_total + self.other_deductions


class PayrollItem(models.Model):
    """One salary component on a payslip, frozen at the amount it had when payroll was run."""

    line = models.ForeignKey(PayrollLine, on_delete=models.CASCADE, related_name='items')
    component = models.ForeignKey('SalaryComponent', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=10)
    amount = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        ordering = ['kind', 'id']


# ---------------------------------------------------------------------------
# Settings and dynamic setup
# ---------------------------------------------------------------------------
class HRSettings(TimeStampedModel):
    """How this company runs attendance, leave and payroll. Every value can be changed by the company admin."""

    BASIS_CHOICES = [('working_days', 'Working days in the month'), ('calendar_days', 'Calendar days in the month'),
                     ('fixed_days', 'A fixed number of days')]

    organization = models.OneToOneField('Organization.Organization', on_delete=models.CASCADE, related_name='hr_settings')
    work_start = models.TimeField(default=time(9, 0))
    work_end = models.TimeField(default=time(17, 0))
    half_day_enabled = models.BooleanField(default=True, help_text='Count a late arrival or early departure as a half day.')
    half_day_after = models.TimeField(default=time(12, 0), help_text='Arriving after this time (or leaving before it) is a half day.')
    late_enabled = models.BooleanField(default=False, help_text='Flag people who arrive after the late time.')
    late_after = models.TimeField(default=time(9, 30))
    weekly_off_days = models.JSONField(default=list, blank=True, help_text='Weekdays nobody works, 0 = Monday ... 6 = Sunday.')
    leave_needs_approval = models.BooleanField(default=True)
    payroll_basis = models.CharField(max_length=15, choices=BASIS_CHOICES, default='working_days')
    payroll_fixed_days = models.PositiveSmallIntegerField(default=30)

    class Meta:
        verbose_name_plural = 'HR settings'

    def __str__(self):
        return f'{self.organization} HR settings'


class SalaryComponent(TenantModel):
    """A kind of pay or deduction a company uses: housing allowance, income tax, pension, loan repayment..."""

    EARNING, DEDUCTION = 'earning', 'deduction'
    KIND_CHOICES = [(EARNING, 'Earning'), (DEDUCTION, 'Deduction')]
    FIXED, PERCENT_BASIC, PERCENT_GROSS = 'fixed', 'percent_basic', 'percent_gross'
    CALC_CHOICES = [(FIXED, 'Fixed amount a month'), (PERCENT_BASIC, 'Percent of basic salary'), (PERCENT_GROSS, 'Percent of gross pay')]

    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=10, choices=KIND_CHOICES)
    calculation = models.CharField(max_length=15, choices=CALC_CHOICES, default=FIXED)
    value = models.DecimalField(max_digits=12, decimal_places=4, default=ZERO, help_text='The amount, or the percent.')
    applies_to_all = models.BooleanField(default=False, help_text='Give it to every employee unless excluded.')
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['kind', 'name']
        constraints = [models.UniqueConstraint(fields=['organization', 'name'], name='uniq_salary_component_name')]

    def __str__(self):
        return self.name


class EmployeeComponent(models.Model):
    """An employee's own use of a component: a different amount, or opted out."""

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='components')
    component = models.ForeignKey(SalaryComponent, on_delete=models.CASCADE, related_name='employee_components')
    value = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True, help_text="Empty uses the component's own value.")
    enabled = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['employee', 'component'], name='uniq_employee_component')]


class IdentityType(TenantModel):
    """A kind of identity document the company records: national ID, passport, work permit, tax number..."""

    name = models.CharField(max_length=100)
    requires_expiry = models.BooleanField(default=False)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']
        constraints = [models.UniqueConstraint(fields=['organization', 'name'], name='uniq_identity_type_name')]

    def __str__(self):
        return self.name


def _document_path(instance, filename):
    extension = os.path.splitext(filename)[1].lower()
    return f'hr_documents/{instance.organization_id}/{uuid.uuid4().hex}{extension}'


class EmployeeDocument(TenantModel):
    IDENTITY, PHOTO, CV, BANK_PROOF, OTHER = 'identity', 'photo', 'cv', 'bank_proof', 'other'
    KIND_CHOICES = [(IDENTITY, 'Identity document'), (PHOTO, 'Photo'), (CV, 'CV or resume'), (BANK_PROOF, 'Bank proof'), (OTHER, 'Other')]

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='documents')
    kind = models.CharField(max_length=12, choices=KIND_CHOICES)
    identity_type = models.ForeignKey(IdentityType, null=True, blank=True, on_delete=models.PROTECT, related_name='documents')
    title = models.CharField(max_length=150, blank=True)
    number = models.CharField(max_length=80, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    file = models.FileField(upload_to=_document_path, blank=True)
    original_name = models.CharField(max_length=255, blank=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')

    class Meta:
        ordering = ['kind', '-id']


class EmergencyContact(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='emergency_contacts')
    name = models.CharField(max_length=150)
    relationship = models.CharField(max_length=60, blank=True)
    phone = models.CharField(max_length=30)
    email = models.EmailField(blank=True)
    is_primary = models.BooleanField(default=False)

    class Meta:
        ordering = ['-is_primary', 'id']


# ---------------------------------------------------------------------------
# Assets
# ---------------------------------------------------------------------------
class AssetCategory(TenantModel):
    name = models.CharField(max_length=100)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'Asset categories'
        constraints = [models.UniqueConstraint(fields=['organization', 'name'], name='uniq_asset_category_name')]

    def __str__(self):
        return self.name


class Asset(Document):
    """Something the company owns and lends out: a laptop, a phone, a vehicle. `number` is its asset tag."""

    AVAILABLE, ASSIGNED, IN_REPAIR, RETIRED, LOST = 'available', 'assigned', 'in_repair', 'retired', 'lost'
    STATUS_CHOICES = [(AVAILABLE, 'Available'), (ASSIGNED, 'Assigned'), (IN_REPAIR, 'In repair'), (RETIRED, 'Retired'), (LOST, 'Lost')]

    name = models.CharField(max_length=200)
    category = models.ForeignKey(AssetCategory, null=True, blank=True, on_delete=models.PROTECT, related_name='assets')
    serial_number = models.CharField(max_length=100, blank=True)
    make_model = models.CharField(max_length=150, blank=True)
    purchase_date = models.DateField(null=True, blank=True)
    purchase_cost = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    warranty_until = models.DateField(null=True, blank=True)
    holder = models.ForeignKey(Employee, null=True, blank=True, on_delete=models.PROTECT, related_name='assets')

    class Meta:
        ordering = ['-id']
        constraints = [models.UniqueConstraint(fields=['organization', 'number'], name='uniq_asset_tag')]

    def __str__(self):
        return f'{self.number} {self.name}'


class AssetMovement(models.Model):
    """The log of everything that happened to an asset. Rows are only ever added."""

    ADDED, ASSIGNED, RETURNED, TRANSFERRED, REPAIR_OUT, REPAIR_BACK, RETIRED, LOST = (
        'added', 'assigned', 'returned', 'transferred', 'repair_out', 'repair_back', 'retired', 'lost')
    KIND_CHOICES = [(ADDED, 'Added'), (ASSIGNED, 'Assigned'), (RETURNED, 'Returned'), (TRANSFERRED, 'Transferred'),
                    (REPAIR_OUT, 'Sent for repair'), (REPAIR_BACK, 'Back from repair'), (RETIRED, 'Retired'), (LOST, 'Marked lost')]

    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name='movements')
    kind = models.CharField(max_length=12, choices=KIND_CHOICES)
    movement_date = models.DateField()
    from_employee = models.ForeignKey(Employee, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    to_employee = models.ForeignKey(Employee, null=True, blank=True, on_delete=models.PROTECT, related_name='+')
    condition = models.CharField(max_length=100, blank=True)
    notes = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-movement_date', '-id']
