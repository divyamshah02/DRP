from datetime import date

import mimetypes

from django.http import FileResponse
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser

from AccessControl.services import require_organization
from utils.crud import TenantCrudViewSet
from utils.decorators import authorize, check_authentication, handle_exceptions
from utils.doc_views import DocumentViewSet, first_error
from utils.pagination import paginate
from utils.exceptions import ServiceError
from utils.permissions import user_has_permission
from utils.responses import api_error, api_response

from . import services
from .models import (
    Asset, AssetCategory, AssetMovement, Attendance, EmergencyContact, Employee, EmployeeDocument, Holiday, IdentityType,
    LeaveRequest, LeaveType, PayrollRun, SalaryComponent,
)
from .serializers import (
    AssetCategorySerializer, AssetInput, AssetListSerializer, AssetMovementSerializer, AssetSerializer, AttendanceInput,
    ComponentChoiceInput, DecisionInput, EmergencyContactInput, EmergencyContactSerializer, EmployeeDocumentSerializer,
    EmployeeSerializer, ExitInput, HolidaySerializer, HRSettingsInput, HRSettingsSerializer, IdentityTypeSerializer,
    LeaveInput, LeaveListSerializer, LeaveTypeSerializer, MovementInput, PayInput, PayrollInput, PayrollListSerializer,
    PayrollSerializer, SalaryComponentSerializer, SalaryInput,
)

EMPLOYEE_READERS = ['hr.employee.view', 'hr.attendance.view', 'hr.leave.approve', 'hr.payroll.view']


class EmployeeViewSet(TenantCrudViewSet):
    model = Employee
    serializer_class = EmployeeSerializer
    view_permission = EMPLOYEE_READERS
    manage_permission = 'hr.employee.manage'
    search_fields = ('code', 'first_name', 'last_name', 'email', 'designation')
    ordering_fields = ('first_name', 'code', 'hire_date')
    default_ordering = 'first_name'
    filter_fields = {'department': 'department_id', 'branch': 'branch_id', 'type': 'employment_type'}
    select_related = ('department', 'branch', 'user')
    not_found_message = 'Employee not found.'

    @action(detail=False, methods=['get'], url_path='me')
    @handle_exceptions
    def me(self, request):
        denied = authorize(request)
        if denied:
            return denied
        organization = require_organization(request.user)
        employee = Employee.objects.filter(organization=organization, user=request.user, active=True).first()
        if employee is None:
            return api_error('Your sign-in is not linked to an employee record.', status.HTTP_404_NOT_FOUND)
        return api_response(data={'id': employee.pk, 'code': employee.code, 'full_name': employee.full_name})

    def _employee(self, request, pk, permission):
        denied = authorize(request, permission)
        if denied:
            return None, denied
        employee, organization = self._find(request, pk)
        if employee is None:
            return None, api_error(self.not_found_message, status.HTTP_404_NOT_FOUND)
        return employee, None

    @action(detail=True, methods=['get'], url_path='summary')
    @handle_exceptions
    def summary(self, request, pk):
        employee, error = self._employee(request, pk, EMPLOYEE_READERS)
        if error:
            return error
        organization = employee.organization
        today = timezone.localdate()
        month = services.month_summary(organization, today.year, today.month)
        counts = next((r for r in month['rows'] if r['employee'] == employee.pk), {})
        recent = LeaveRequest.objects.filter(employee=employee).select_related('leave_type', 'employee', 'created_by', 'decided_by')[:6]
        personal = user_has_permission(request.user, 'hr.employee.view')
        data = {
            'year': today.year,
            'leave_balances': services.leave_balances(employee, today.year),
            'attendance': {'working_days': month['working_days'], **{k: counts.get(k, 0) for k in ('present', 'absent', 'half_day', 'leave', 'late')}},
            'recent_leave': LeaveListSerializer(recent, many=True).data,
            'assets': [],
        }
        if user_has_permission(request.user, 'hr.asset.view'):
            data['assets'] = AssetListSerializer(employee.assets.filter(status=Asset.ASSIGNED).select_related('category', 'holder'), many=True).data
        if personal:
            data['missing_fields'] = services.missing_profile_fields(employee)
            data['emergency_contacts'] = EmergencyContactSerializer(employee.emergency_contacts.all(), many=True).data
            data['documents'] = EmployeeDocumentSerializer(employee.documents.select_related('identity_type', 'uploaded_by'), many=True).data
        if user_has_permission(request.user, 'hr.salary.view'):
            data['salary'] = services.salary_structure(employee)
        return api_response(data=data)

    # -- emergency contacts ---------------------------------------------------
    @action(detail=True, methods=['get', 'post'], url_path='emergency-contacts')
    @handle_exceptions
    def emergency_contacts(self, request, pk):
        employee, error = self._employee(request, pk, 'hr.employee.view' if request.method == 'GET' else 'hr.employee.manage')
        if error:
            return error
        if request.method == 'GET':
            return api_response(data=EmergencyContactSerializer(employee.emergency_contacts.all(), many=True).data)
        serializer = EmergencyContactInput(data=request.data)
        if not serializer.is_valid():
            return api_error(first_error(serializer))
        contact = services.save_emergency_contact(employee, dict(serializer.validated_data))
        return api_response(data=EmergencyContactSerializer(contact).data, status_code=status.HTTP_201_CREATED)

    @action(detail=True, methods=['put', 'delete'], url_path=r'emergency-contacts/(?P<contact_id>\d+)')
    @handle_exceptions
    def emergency_contact(self, request, pk, contact_id):
        employee, error = self._employee(request, pk, 'hr.employee.manage')
        if error:
            return error
        contact = employee.emergency_contacts.filter(pk=contact_id).first()
        if contact is None:
            return api_error('Contact not found.', status.HTTP_404_NOT_FOUND)
        if request.method == 'DELETE':
            contact.delete()
            return api_response(data={'id': int(contact_id), 'deleted': True})
        serializer = EmergencyContactInput(data=request.data, partial=True)
        if not serializer.is_valid():
            return api_error(first_error(serializer))
        contact = services.save_emergency_contact(employee, dict(serializer.validated_data), contact)
        return api_response(data=EmergencyContactSerializer(contact).data)

    # -- documents --------------------------------------------------------------
    @action(detail=True, methods=['get', 'post'], url_path='documents', parser_classes=[MultiPartParser, FormParser, JSONParser])
    @handle_exceptions
    def documents(self, request, pk):
        employee, error = self._employee(request, pk, 'hr.employee.view' if request.method == 'GET' else 'hr.employee.manage')
        if error:
            return error
        if request.method == 'GET':
            return api_response(data=EmployeeDocumentSerializer(employee.documents.select_related('identity_type', 'uploaded_by'), many=True).data)
        data = {key: (request.data.get(key) or None) if key in ('identity_type', 'expiry_date') else request.data.get(key, '')
                for key in ('kind', 'identity_type', 'title', 'number', 'expiry_date')}
        if data['identity_type'] is not None:
            try:
                data['identity_type'] = int(data['identity_type'])
            except (TypeError, ValueError):
                return api_error('Choose the type of identity document.')
        if data['expiry_date'] is not None:
            try:
                from datetime import date
                data['expiry_date'] = date.fromisoformat(data['expiry_date'])
            except ValueError:
                return api_error('The expiry date must look like 2026-12-31.')
        document = services.add_document(employee, request.user, data, request.FILES.get('file'))
        return api_response(data=EmployeeDocumentSerializer(document).data, status_code=status.HTTP_201_CREATED)

    # -- salary structure ---------------------------------------------------------
    @action(detail=True, methods=['get', 'put'], url_path='salary')
    @handle_exceptions
    def salary(self, request, pk):
        employee, error = self._employee(request, pk, 'hr.salary.view')
        if error:
            return error
        if request.method == 'PUT':
            denied = authorize(request, 'hr.employee.manage')
            if denied:
                return denied
            serializer = SalaryInput(data=request.data)
            if not serializer.is_valid():
                return api_error(first_error(serializer))
            services.set_employee_components(employee, request.user, [dict(c) for c in serializer.validated_data['components']])
        explicit = {c.component_id: c for c in employee.components.all()}
        catalog = SalaryComponent.objects.filter(organization=employee.organization, active=True)
        return api_response(data={
            'structure': services.salary_structure(employee),
            'components': [{**SalaryComponentSerializer(c).data, 'enabled': (explicit[c.pk].enabled if c.pk in explicit else c.applies_to_all),
                            'custom_value': explicit[c.pk].value if c.pk in explicit else None} for c in catalog],
        })

    # -- leaving ------------------------------------------------------------------------
    @action(detail=True, methods=['post'], url_path='exit')
    @handle_exceptions
    def exit(self, request, pk):
        employee, error = self._employee(request, pk, 'hr.employee.manage')
        if error:
            return error
        serializer = ExitInput(data=request.data)
        if not serializer.is_valid():
            return api_error(first_error(serializer))
        employee = services.mark_exit(employee, request.user, dict(serializer.validated_data))
        return api_response(data=EmployeeSerializer(employee, context={'request': request, 'organization': employee.organization}).data)

    @action(detail=True, methods=['post'], url_path='reinstate')
    @handle_exceptions
    def reinstate(self, request, pk):
        employee, error = self._employee(request, pk, 'hr.employee.manage')
        if error:
            return error
        employee = services.reinstate_employee(employee, request.user)
        return api_response(data=EmployeeSerializer(employee, context={'request': request, 'organization': employee.organization}).data)


class EmployeeDocumentViewSet(viewsets.ViewSet):
    """Downloading and removing one uploaded file. Files are only ever served to people allowed to see employee records."""

    def _document(self, request, pk):
        organization = require_organization(request.user)
        return EmployeeDocument.objects.filter(organization=organization, pk=pk).first()

    @handle_exceptions
    def list(self, request):
        denied = authorize(request, 'hr.employee.view')
        if denied:
            return denied
        documents = EmployeeDocument.objects.filter(organization=require_organization(request.user))
        if request.query_params.get('employee'):
            documents = documents.filter(employee_id=request.query_params['employee'])
        return api_response(data=paginate(request, documents.order_by('-id'), lambda rows: EmployeeDocumentSerializer(rows, many=True).data))

    @action(detail=True, methods=['get'], url_path='download')
    @handle_exceptions
    def download(self, request, pk):
        denied = authorize(request, 'hr.employee.view')
        if denied:
            return denied
        document = self._document(request, pk)
        if document is None or not document.file:
            return api_error('File not found.', status.HTTP_404_NOT_FOUND)
        content_type = mimetypes.guess_type(document.original_name or document.file.name)[0] or 'application/octet-stream'
        inline = content_type.startswith('image/') or content_type == 'application/pdf'
        response = FileResponse(document.file.open('rb'), content_type=content_type, as_attachment=not inline,
                                filename=document.original_name or None)
        response['X-Content-Type-Options'] = 'nosniff'
        response['Cache-Control'] = 'private, max-age=300'
        return response

    @handle_exceptions
    def destroy(self, request, pk):
        denied = authorize(request, 'hr.employee.manage')
        if denied:
            return denied
        document = self._document(request, pk)
        if document is None:
            return api_error('File not found.', status.HTTP_404_NOT_FOUND)
        services.delete_document(document)
        return api_response(data={'id': int(pk), 'deleted': True})


class LeaveTypeViewSet(TenantCrudViewSet):
    model = LeaveType
    serializer_class = LeaveTypeSerializer
    view_permission = ['hr.setup.view', 'hr.leave.view', 'hr.leave.manage']
    manage_permission = 'hr.setup.manage'
    ordering_fields = ('name', 'annual_days')
    not_found_message = 'Leave type not found.'


class HolidayViewSet(TenantCrudViewSet):
    model = Holiday
    serializer_class = HolidaySerializer
    view_permission = ['hr.setup.view', 'hr.leave.view', 'hr.attendance.view']
    manage_permission = 'hr.setup.manage'
    ordering_fields = ('holiday_date', 'name')
    default_ordering = 'holiday_date'
    not_found_message = 'Holiday not found.'

    def get_queryset(self, request, organization):
        queryset = super().get_queryset(request, organization)
        year = request.query_params.get('year')
        return queryset.filter(holiday_date__year=year) if year and year.isdigit() else queryset


class LeaveViewSet(DocumentViewSet):
    model = LeaveRequest
    list_serializer = LeaveListSerializer
    detail_serializer = LeaveListSerializer
    input_serializer = LeaveInput
    permission = 'hr.leave'
    date_field = 'start_date'
    filter_fields = {'status': 'status', 'employee': 'employee_id', 'type': 'leave_type_id'}
    search_fields = ('number', 'employee__first_name', 'employee__last_name', 'employee__code', 'reason')
    select_related = ('employee', 'leave_type', 'decided_by')
    create_service = staticmethod(services.create_leave)
    update_service = staticmethod(services.update_leave)
    not_found_message = 'Leave request not found.'

    @action(detail=True, methods=['post'], url_path='approve')
    @handle_exceptions
    def approve(self, request, pk):
        return self._decide(request, pk, services.approve_leave)

    @action(detail=True, methods=['post'], url_path='reject')
    @handle_exceptions
    def reject(self, request, pk):
        return self._decide(request, pk, services.reject_leave)

    def _decide(self, request, pk, service):
        serializer = DecisionInput(data=request.data)
        if not serializer.is_valid():
            return api_error(first_error(serializer))
        return self._transition(request, pk, 'hr.leave.approve', service, serializer.validated_data.get('note', ''))

    @action(detail=True, methods=['post'], url_path='cancel')
    @handle_exceptions
    def cancel(self, request, pk):
        return self._transition(request, pk, 'hr.leave.manage', services.cancel_leave)


def _day(value, default=None):
    if not value:
        return default
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ServiceError('Dates must look like 2026-12-31.')


class AttendanceViewSet(viewsets.ViewSet):
    """The attendance sheet for one day: GET to read it, POST to save it."""

    @handle_exceptions
    @check_authentication('hr.attendance.view')
    def list(self, request):
        organization = require_organization(request.user)
        return api_response(data=services.day_sheet(organization, _day(request.query_params.get('date'), timezone.localdate())))

    @handle_exceptions
    @check_authentication('hr.attendance.manage')
    def create(self, request):
        organization = require_organization(request.user)
        serializer = AttendanceInput(data=request.data)
        if not serializer.is_valid():
            return api_error(first_error(serializer))
        data = serializer.validated_data
        saved = services.save_day(organization, request.user, data['date'], [dict(e) for e in data['entries']])
        return api_response(data={'saved': saved})

    @action(detail=False, methods=['get'], url_path='summary')
    @handle_exceptions
    def summary(self, request):
        denied = authorize(request, 'hr.attendance.view')
        if denied:
            return denied
        organization = require_organization(request.user)
        today = timezone.localdate()
        try:
            year, month = int(request.query_params.get('year') or today.year), int(request.query_params.get('month') or today.month)
            date(year, month, 1)
        except ValueError:
            return api_error('Choose a valid month.')
        return api_response(data=services.month_summary(organization, year, month))


class PayrollViewSet(DocumentViewSet):
    model = PayrollRun
    list_serializer = PayrollListSerializer
    detail_serializer = PayrollSerializer
    input_serializer = PayrollInput
    permission = 'hr.payroll'
    date_field = 'period_start'
    filter_fields = {'status': 'status', 'year': 'period_year'}
    search_fields = ('number',)
    select_related = ('approved_by',)
    create_service = staticmethod(services.generate_payroll)
    update_service = staticmethod(services.update_payroll)
    not_found_message = 'Payroll run not found.'

    @action(detail=True, methods=['post'], url_path='approve')
    @handle_exceptions
    def approve(self, request, pk):
        return self._transition(request, pk, 'hr.payroll.approve', services.approve_payroll)

    @action(detail=True, methods=['post'], url_path='pay')
    @handle_exceptions
    def pay(self, request, pk):
        serializer = PayInput(data=request.data)
        if not serializer.is_valid():
            return api_error(first_error(serializer))
        return self._transition(request, pk, 'hr.payroll.pay', services.pay_payroll, dict(serializer.validated_data))

    @action(detail=True, methods=['post'], url_path='cancel')
    @handle_exceptions
    def cancel(self, request, pk):
        return self._transition(request, pk, 'hr.payroll.manage', services.cancel_payroll)



# ---------------------------------------------------------------------------
# Setup records
# ---------------------------------------------------------------------------
class SalaryComponentViewSet(TenantCrudViewSet):
    model = SalaryComponent
    serializer_class = SalaryComponentSerializer
    view_permission = ['hr.setup.view', 'hr.employee.view', 'hr.salary.view']
    manage_permission = 'hr.setup.manage'
    ordering_fields = ('name', 'kind')
    filter_fields = {'kind': 'kind'}
    not_found_message = 'Pay component not found.'

    def before_deactivate(self, obj):
        pass


class IdentityTypeViewSet(TenantCrudViewSet):
    model = IdentityType
    serializer_class = IdentityTypeSerializer
    view_permission = ['hr.setup.view', 'hr.employee.view']
    manage_permission = 'hr.setup.manage'
    not_found_message = 'Document type not found.'


class AssetCategoryViewSet(TenantCrudViewSet):
    model = AssetCategory
    serializer_class = AssetCategorySerializer
    view_permission = ['hr.setup.view', 'hr.asset.view']
    manage_permission = 'hr.setup.manage'
    not_found_message = 'Category not found.'


class HRSettingsViewSet(viewsets.ViewSet):
    """The company's attendance, leave and payroll rules. GET reads them, POST saves."""

    @handle_exceptions
    @check_authentication(['hr.setup.view', 'hr.attendance.view', 'hr.payroll.view'])
    def list(self, request):
        organization = require_organization(request.user)
        return api_response(data={'settings': HRSettingsSerializer(services.get_settings(organization)).data,
                                  'choices': {'payroll_basis': [{'value': k, 'label': v} for k, v in services.HRSettings.BASIS_CHOICES]}})

    @handle_exceptions
    @check_authentication('hr.setup.manage')
    def create(self, request):
        organization = require_organization(request.user)
        serializer = HRSettingsInput(data=request.data)
        if not serializer.is_valid():
            return api_error(first_error(serializer))
        config = services.update_settings(organization, dict(serializer.validated_data))
        return api_response(data={'settings': HRSettingsSerializer(config).data})


# ---------------------------------------------------------------------------
# Assets
# ---------------------------------------------------------------------------
class AssetViewSet(DocumentViewSet):
    model = Asset
    list_serializer = AssetListSerializer
    detail_serializer = AssetSerializer
    input_serializer = AssetInput
    permission = 'hr.asset'
    filter_fields = {'status': 'status', 'category': 'category_id', 'employee': 'holder_id'}
    search_fields = ('number', 'name', 'serial_number', 'make_model', 'holder__first_name', 'holder__last_name')
    select_related = ('category', 'holder')
    create_service = staticmethod(services.create_asset)
    update_service = staticmethod(services.update_asset)
    not_found_message = 'Asset not found.'

    def _movement(self, request, pk, service):
        serializer = MovementInput(data=request.data)
        if not serializer.is_valid():
            return api_error(first_error(serializer))
        return self._transition(request, pk, 'hr.asset.assign', service, dict(serializer.validated_data))

    @action(detail=True, methods=['post'], url_path='assign')
    @handle_exceptions
    def assign(self, request, pk):
        return self._movement(request, pk, services.assign_asset)

    @action(detail=True, methods=['post'], url_path='return')
    @handle_exceptions
    def return_(self, request, pk):
        return self._movement(request, pk, services.return_asset)

    @action(detail=True, methods=['post'], url_path='transfer')
    @handle_exceptions
    def transfer(self, request, pk):
        return self._movement(request, pk, services.transfer_asset)

    @action(detail=True, methods=['post'], url_path='repair')
    @handle_exceptions
    def repair(self, request, pk):
        return self._movement(request, pk, services.send_to_repair)

    @action(detail=True, methods=['post'], url_path='repaired')
    @handle_exceptions
    def repaired(self, request, pk):
        return self._movement(request, pk, services.repair_done)

    @action(detail=True, methods=['post'], url_path='retire')
    @handle_exceptions
    def retire(self, request, pk):
        return self._movement(request, pk, services.retire_asset)

    @action(detail=True, methods=['post'], url_path='lost')
    @handle_exceptions
    def lost(self, request, pk):
        return self._movement(request, pk, services.mark_asset_lost)


class AssetMovementViewSet(viewsets.ViewSet):
    """The full log of everything that happened to every asset, newest first."""

    @handle_exceptions
    @check_authentication('hr.asset.view')
    def list(self, request):
        from django.db.models import Q
        organization = require_organization(request.user)
        params = request.query_params
        queryset = AssetMovement.objects.filter(asset__organization=organization).select_related('asset', 'from_employee', 'to_employee', 'created_by')
        if params.get('asset'):
            queryset = queryset.filter(asset_id=params['asset'])
        if params.get('employee'):
            queryset = queryset.filter(Q(from_employee_id=params['employee']) | Q(to_employee_id=params['employee']))
        if params.get('kind'):
            queryset = queryset.filter(kind=params['kind'])
        if params.get('date_from'):
            queryset = queryset.filter(movement_date__gte=params['date_from'])
        if params.get('date_to'):
            queryset = queryset.filter(movement_date__lte=params['date_to'])
        search = (params.get('search') or '').strip()
        if search:
            queryset = queryset.filter(Q(asset__number__icontains=search) | Q(asset__name__icontains=search) | Q(notes__icontains=search)
                                       | Q(from_employee__first_name__icontains=search) | Q(to_employee__first_name__icontains=search))
        return api_response(data=paginate(request, queryset, lambda rows: AssetMovementSerializer(rows, many=True).data))
