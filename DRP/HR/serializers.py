from rest_framework import serializers

from AccessControl.models import Membership
from utils.permissions import user_has_permission

from .models import (
    Asset, AssetCategory, AssetMovement, Attendance, EmergencyContact, Employee, EmployeeDocument, Holiday, HRSettings,
    IdentityType, LeaveRequest, LeaveType, PayrollItem, PayrollLine, PayrollRun, SalaryComponent,
)
from .services import next_employee_code

SALARY_FIELDS = ('basic_salary',)
PERSONAL_FIELDS = ('personal_phone', 'address', 'permanent_address', 'date_of_birth', 'marital_status', 'anniversary_date', 'blood_group',
                   'father_name', 'mother_name', 'spouse_name', 'bank_name', 'bank_account', 'bank_branch', 'bank_code', 'exit_reason', 'notes')


def _person(user):
    return (user.get_full_name() or user.email) if user else None


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------
class LeaveTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = LeaveType
        fields = ('id', 'name', 'annual_days', 'paid', 'active')
        read_only_fields = ('id',)

    def validate_name(self, value):
        value = value.strip()
        clash = LeaveType.objects.filter(organization=self.context['organization'], name__iexact=value)
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError('A leave type with this name already exists.')
        return value

    def validate_annual_days(self, value):
        if value < 0 or value > 366:
            raise serializers.ValidationError('Enter a number of days between 0 and 366.')
        return value


class HolidaySerializer(serializers.ModelSerializer):
    class Meta:
        model = Holiday
        fields = ('id', 'holiday_date', 'name', 'active')
        read_only_fields = ('id',)

    def validate_holiday_date(self, value):
        clash = Holiday.objects.filter(organization=self.context['organization'], holiday_date=value)
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError('There is already a holiday on this date.')
        return value


# ---------------------------------------------------------------------------
# Employees
# ---------------------------------------------------------------------------
class EmployeeSerializer(serializers.ModelSerializer):
    code = serializers.CharField(required=False, allow_blank=True, max_length=30)
    full_name = serializers.CharField(read_only=True)
    type_label = serializers.CharField(source='get_employment_type_display', read_only=True)
    department_name = serializers.CharField(source='department.name', read_only=True, default='')
    branch_name = serializers.CharField(source='branch.name', read_only=True, default='')
    user_email = serializers.CharField(source='user.email', read_only=True, default='')
    reporting_to_name = serializers.SerializerMethodField()

    class Meta:
        model = Employee
        fields = ('id', 'code', 'first_name', 'last_name', 'full_name', 'email', 'phone', 'user', 'user_email', 'department',
                  'department_name', 'branch', 'branch_name', 'designation', 'employment_type', 'type_label', 'hire_date',
                  'end_date', 'reporting_to', 'reporting_to_name', 'basic_salary') + PERSONAL_FIELDS + ('active',)
        read_only_fields = ('id', 'exit_reason')
        extra_kwargs = {'end_date': {'required': False}, 'marital_status': {'required': False, 'allow_blank': True}}

    def get_reporting_to_name(self, obj):
        return obj.reporting_to.full_name if obj.reporting_to_id else ''

    def validate_reporting_to(self, value):
        if value is None:
            return value
        if value.organization_id != self.context['organization'].pk:
            raise serializers.ValidationError('Employee not found.')
        if self.instance is not None and value.pk == self.instance.pk:
            raise serializers.ValidationError('Nobody reports to themselves.')
        walker, guard = value, 0
        while self.instance is not None and walker is not None and guard < 50:      # no loops in the reporting line
            if walker.reporting_to_id == self.instance.pk:
                raise serializers.ValidationError('That would make the reporting line a loop.')
            walker, guard = walker.reporting_to, guard + 1
        return value

    def _can(self, code):
        request = self.context.get('request')
        return request is None or user_has_permission(request.user, code)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not self._can('hr.salary.view'):
            for field in SALARY_FIELDS:
                data.pop(field, None)
        if not self._can('hr.employee.view'):
            for field in PERSONAL_FIELDS + ('user', 'user_email', 'reporting_to'):
                data.pop(field, None)
        return data

    def validate_code(self, value):
        value = value.strip().upper()
        if not value:
            return value
        clash = Employee.objects.filter(organization=self.context['organization'], code__iexact=value)
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError('An employee with this code already exists.')
        return value

    def validate_basic_salary(self, value):
        if not self._can('hr.salary.view'):
            raise serializers.ValidationError('You are not allowed to set salaries.')
        if value < 0:
            raise serializers.ValidationError('The salary cannot be negative.')
        return value

    def _same_organization(self, value, label):
        if value is not None and value.organization_id != self.context['organization'].pk:
            raise serializers.ValidationError(f'{label} not found.')
        return value

    def validate_department(self, value):
        return self._same_organization(value, 'Department')

    def validate_branch(self, value):
        return self._same_organization(value, 'Branch')

    def validate_user(self, value):
        if value is None:
            return value
        organization = self.context['organization']
        if not Membership.objects.filter(organization=organization, user=value).exists():
            raise serializers.ValidationError('That user does not belong to this organization.')
        clash = Employee.objects.filter(organization=organization, user=value)
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError('That user is already linked to another employee.')
        return value

    def validate(self, attrs):
        hire = attrs.get('hire_date', getattr(self.instance, 'hire_date', None))
        end = attrs.get('end_date', getattr(self.instance, 'end_date', None))
        if hire and end and end < hire:
            raise serializers.ValidationError('The last day cannot be before the hire date.')
        return attrs

    def create(self, validated_data):
        if not validated_data.get('code'):
            validated_data['code'] = next_employee_code(validated_data['organization'])
        return super().create(validated_data)

    def update(self, instance, validated_data):
        if 'code' in validated_data and not validated_data['code']:
            validated_data.pop('code')
        return super().update(instance, validated_data)


# ---------------------------------------------------------------------------
# Leave
# ---------------------------------------------------------------------------
class LeaveListSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    employee_name = serializers.CharField(source='employee.full_name', read_only=True)
    employee_code = serializers.CharField(source='employee.code', read_only=True)
    leave_type_name = serializers.CharField(source='leave_type.name', read_only=True)
    decided_by_name = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = LeaveRequest
        fields = ('id', 'number', 'status', 'status_label', 'employee', 'employee_name', 'employee_code', 'leave_type',
                  'leave_type_name', 'start_date', 'end_date', 'days', 'reason', 'decision_note', 'decided_by_name',
                  'decided_at', 'created_by_name', 'created_at')

    def get_decided_by_name(self, obj):
        return _person(obj.decided_by)

    def get_created_by_name(self, obj):
        return _person(obj.created_by)


class LeaveInput(serializers.Serializer):
    employee_id = serializers.IntegerField(required=False)
    leave_type_id = serializers.IntegerField(required=False)
    start_date = serializers.DateField(required=False)
    end_date = serializers.DateField(required=False)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=255)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)


class DecisionInput(serializers.Serializer):
    note = serializers.CharField(required=False, allow_blank=True, max_length=255)


# ---------------------------------------------------------------------------
# Attendance
# ---------------------------------------------------------------------------
class AttendanceEntryInput(serializers.Serializer):
    employee_id = serializers.IntegerField()
    status = serializers.ChoiceField(choices=[c for c, _ in Attendance.STATUS_CHOICES] + ['auto'], required=False, allow_null=True, allow_blank=True)
    check_in = serializers.TimeField(required=False, allow_null=True)
    check_out = serializers.TimeField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=255)


class AttendanceInput(serializers.Serializer):
    date = serializers.DateField()
    entries = AttendanceEntryInput(many=True, max_length=1000)


# ---------------------------------------------------------------------------
# Payroll
# ---------------------------------------------------------------------------
class PayrollItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = PayrollItem
        fields = ('id', 'name', 'kind', 'amount')


class PayslipSerializer(serializers.ModelSerializer):
    items = PayrollItemSerializer(many=True, read_only=True)
    employee_name = serializers.CharField(source='employee.full_name', read_only=True)
    employee_code = serializers.CharField(source='employee.code', read_only=True)
    designation = serializers.CharField(source='employee.designation', read_only=True)
    gross_pay = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    deductions = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)

    class Meta:
        model = PayrollLine
        fields = ('id', 'employee', 'employee_name', 'employee_code', 'designation', 'payable_days', 'absent_days',
                  'basic_salary', 'earnings_total', 'allowances', 'gross_pay', 'absence_deduction', 'deductions_total',
                  'other_deductions', 'deductions', 'net_pay', 'notes', 'items')


class PayrollListSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    period_label = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()
    employee_count = serializers.SerializerMethodField()

    class Meta:
        model = PayrollRun
        fields = ('id', 'number', 'status', 'status_label', 'period_year', 'period_month', 'period_label', 'period_start',
                  'period_end', 'pay_date', 'working_days', 'total_gross', 'total_deductions', 'total_net',
                  'employee_count', 'created_by_name')

    def get_period_label(self, obj):
        return obj.period_start.strftime('%B %Y')

    def get_created_by_name(self, obj):
        return _person(obj.created_by)

    def get_employee_count(self, obj):
        return obj.lines.count()


class PayrollSerializer(PayrollListSerializer):
    lines = PayslipSerializer(many=True, read_only=True)
    approved_by_name = serializers.SerializerMethodField()

    class Meta(PayrollListSerializer.Meta):
        fields = PayrollListSerializer.Meta.fields + ('notes', 'approved_by_name', 'approved_at', 'paid_at', 'paid_method', 'lines')

    def get_approved_by_name(self, obj):
        return _person(obj.approved_by)


class PayslipInput(serializers.Serializer):
    id = serializers.IntegerField()
    allowances = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, min_value=0)
    other_deductions = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, min_value=0)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=255)


class PayrollInput(serializers.Serializer):
    year = serializers.IntegerField(required=False, min_value=2000, max_value=2100)
    month = serializers.IntegerField(required=False, min_value=1, max_value=12)
    pay_date = serializers.DateField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    lines = PayslipInput(many=True, required=False, max_length=2000)


class PayInput(serializers.Serializer):
    payment_date = serializers.DateField(required=False)
    method = serializers.ChoiceField(choices=['bank', 'cash', 'cheque', 'card', 'other'], required=False)



# ---------------------------------------------------------------------------
# Profile extras
# ---------------------------------------------------------------------------
class EmergencyContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = EmergencyContact
        fields = ('id', 'name', 'relationship', 'phone', 'email', 'is_primary')
        read_only_fields = ('id',)


class EmployeeDocumentSerializer(serializers.ModelSerializer):
    identity_type_name = serializers.CharField(source='identity_type.name', read_only=True, default='')
    kind_label = serializers.CharField(source='get_kind_display', read_only=True)
    has_file = serializers.SerializerMethodField()
    download_url = serializers.SerializerMethodField()
    uploaded_by_name = serializers.SerializerMethodField()

    class Meta:
        model = EmployeeDocument
        fields = ('id', 'kind', 'kind_label', 'identity_type', 'identity_type_name', 'title', 'number', 'expiry_date',
                  'original_name', 'has_file', 'download_url', 'uploaded_by_name', 'created_at')

    def get_has_file(self, obj):
        return bool(obj.file)

    def get_download_url(self, obj):
        return f'/hr-api/documents/{obj.pk}/download/' if obj.file else None

    def get_uploaded_by_name(self, obj):
        return _person(obj.uploaded_by)


class EmergencyContactInput(serializers.Serializer):
    name = serializers.CharField(max_length=150, required=False)
    relationship = serializers.CharField(max_length=60, required=False, allow_blank=True)
    phone = serializers.CharField(max_length=30, required=False)
    email = serializers.EmailField(required=False, allow_blank=True)
    is_primary = serializers.BooleanField(required=False)


class ExitInput(serializers.Serializer):
    exit_date = serializers.DateField(required=False)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=255)


class ComponentChoiceInput(serializers.Serializer):
    component_id = serializers.IntegerField()
    enabled = serializers.BooleanField(required=False, default=True)
    value = serializers.DecimalField(max_digits=12, decimal_places=4, required=False, allow_null=True, min_value=0)


class SalaryInput(serializers.Serializer):
    components = ComponentChoiceInput(many=True, max_length=100)


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------
class _NamedSerializer(serializers.ModelSerializer):
    label = 'record'

    def validate_name(self, value):
        value = value.strip()
        clash = self.Meta.model.objects.filter(organization=self.context['organization'], name__iexact=value)
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError(f'A {self.label} with this name already exists.')
        return value


class SalaryComponentSerializer(_NamedSerializer):
    label = 'pay component'
    kind_label = serializers.CharField(source='get_kind_display', read_only=True)
    calculation_label = serializers.CharField(source='get_calculation_display', read_only=True)

    class Meta:
        model = SalaryComponent
        fields = ('id', 'name', 'kind', 'kind_label', 'calculation', 'calculation_label', 'value', 'applies_to_all', 'active')
        read_only_fields = ('id',)

    def validate_value(self, value):
        if value < 0:
            raise serializers.ValidationError('The amount cannot be negative.')
        return value

    def validate(self, attrs):
        kind = attrs.get('kind', getattr(self.instance, 'kind', None))
        calculation = attrs.get('calculation', getattr(self.instance, 'calculation', None))
        value = attrs.get('value', getattr(self.instance, 'value', 0))
        if kind == SalaryComponent.EARNING and calculation == SalaryComponent.PERCENT_GROSS:
            raise serializers.ValidationError('An earning cannot be a percent of gross pay. Use a percent of basic salary or a fixed amount.')
        if calculation != SalaryComponent.FIXED and value > 100:
            raise serializers.ValidationError('A percentage cannot be more than 100.')
        return attrs


class IdentityTypeSerializer(_NamedSerializer):
    label = 'document type'

    class Meta:
        model = IdentityType
        fields = ('id', 'name', 'requires_expiry', 'active')
        read_only_fields = ('id',)


class AssetCategorySerializer(_NamedSerializer):
    label = 'category'
    asset_count = serializers.SerializerMethodField()

    class Meta:
        model = AssetCategory
        fields = ('id', 'name', 'active', 'asset_count')
        read_only_fields = ('id',)

    def get_asset_count(self, obj):
        return obj.assets.count()


class HRSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = HRSettings
        fields = ('work_start', 'work_end', 'half_day_enabled', 'half_day_after', 'late_enabled', 'late_after', 'weekly_off_days',
                  'leave_needs_approval', 'payroll_basis', 'payroll_fixed_days')


class HRSettingsInput(serializers.Serializer):
    work_start = serializers.TimeField(required=False)
    work_end = serializers.TimeField(required=False)
    half_day_enabled = serializers.BooleanField(required=False)
    half_day_after = serializers.TimeField(required=False)
    late_enabled = serializers.BooleanField(required=False)
    late_after = serializers.TimeField(required=False)
    weekly_off_days = serializers.ListField(child=serializers.IntegerField(min_value=0, max_value=6), required=False, max_length=7)
    leave_needs_approval = serializers.BooleanField(required=False)
    payroll_basis = serializers.ChoiceField(choices=[k for k, _ in HRSettings.BASIS_CHOICES], required=False)
    payroll_fixed_days = serializers.IntegerField(required=False, min_value=1, max_value=31)


# ---------------------------------------------------------------------------
# Assets
# ---------------------------------------------------------------------------
class AssetMovementSerializer(serializers.ModelSerializer):
    kind_label = serializers.CharField(source='get_kind_display', read_only=True)
    asset_tag = serializers.CharField(source='asset.number', read_only=True)
    asset_name = serializers.CharField(source='asset.name', read_only=True)
    from_name = serializers.SerializerMethodField()
    to_name = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = AssetMovement
        fields = ('id', 'asset', 'asset_tag', 'asset_name', 'kind', 'kind_label', 'movement_date', 'from_employee', 'from_name',
                  'to_employee', 'to_name', 'condition', 'notes', 'created_by_name', 'created_at')

    def get_from_name(self, obj):
        return obj.from_employee.full_name if obj.from_employee_id else ''

    def get_to_name(self, obj):
        return obj.to_employee.full_name if obj.to_employee_id else ''

    def get_created_by_name(self, obj):
        return _person(obj.created_by)


class AssetListSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    category_name = serializers.CharField(source='category.name', read_only=True, default='')
    holder_name = serializers.SerializerMethodField()
    holder_code = serializers.CharField(source='holder.code', read_only=True, default='')
    warranty_expired = serializers.SerializerMethodField()

    class Meta:
        model = Asset
        fields = ('id', 'number', 'name', 'status', 'status_label', 'category', 'category_name', 'serial_number', 'make_model',
                  'holder', 'holder_name', 'holder_code', 'purchase_date', 'warranty_until', 'warranty_expired')

    def get_holder_name(self, obj):
        return obj.holder.full_name if obj.holder_id else ''

    def get_warranty_expired(self, obj):
        from django.utils import timezone
        return bool(obj.warranty_until and obj.warranty_until < timezone.localdate())


class AssetSerializer(AssetListSerializer):
    movements = AssetMovementSerializer(many=True, read_only=True)
    created_by_name = serializers.SerializerMethodField()

    class Meta(AssetListSerializer.Meta):
        fields = AssetListSerializer.Meta.fields + ('purchase_cost', 'notes', 'created_by_name', 'movements')

    def get_created_by_name(self, obj):
        return _person(obj.created_by)


class AssetInput(serializers.Serializer):
    name = serializers.CharField(required=False, max_length=200)
    category_id = serializers.IntegerField(required=False, allow_null=True)
    serial_number = serializers.CharField(required=False, allow_blank=True, max_length=100)
    make_model = serializers.CharField(required=False, allow_blank=True, max_length=150)
    purchase_date = serializers.DateField(required=False, allow_null=True)
    purchase_cost = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, allow_null=True, min_value=0)
    warranty_until = serializers.DateField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000)


class MovementInput(serializers.Serializer):
    employee_id = serializers.IntegerField(required=False)
    movement_date = serializers.DateField(required=False)
    condition = serializers.CharField(required=False, allow_blank=True, max_length=100)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=255)
