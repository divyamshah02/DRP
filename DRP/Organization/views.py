from django.conf import settings
from django.db.models import Q
from rest_framework import status, viewsets

from AccessControl.services import get_enabled_module_keys, require_organization
from utils.crud import TenantCrudViewSet
from utils.decorators import check_authentication, handle_exceptions
from utils.pagination import paginate
from utils.permissions import user_has_permission
from utils.responses import api_error, api_response

from .models import Branch, Department, Module, TaxRate
from .serializers import (
    BRANDING_FIELDS, BranchSerializer, DepartmentSerializer, OrganizationInfoSerializer,
    OrganizationSettingsSerializer, TaxRateSerializer,
)


def _ordering(requested, allowed, default='name'):
    """Sort field from the query string, limited to an allowlist ("-name" sorts descending)."""
    requested = requested or default
    field = requested.lstrip('-')
    if field not in allowed:
        field, requested = default, default
    return ('-' if requested.startswith('-') else '') + field


def _first_error(serializer):
    return next(iter(serializer.errors.values()))[0]


def _settings_payload(organization):
    org_settings = organization.settings
    return {
        'organization': OrganizationInfoSerializer(organization).data,
        'settings': OrganizationSettingsSerializer(org_settings).data,
        'choices': {
            'templates': settings.DRP_TEMPLATES,
            'themes': ['light', 'dark'],
            'date_formats': [key for key, _ in org_settings.DATE_FORMAT_CHOICES],
            'number_formats': [{'key': key, 'example': label} for key, label in org_settings.NUMBER_FORMAT_CHOICES],
        },
    }


class OrganizationSettingsViewSet(viewsets.ViewSet):
    """The signed-in user's organization: company details, branding and localization.
    GET reads it; POST saves (there is only ever one, so no id is needed)."""

    @handle_exceptions
    @check_authentication('core.settings.view')
    def list(self, request):
        organization = require_organization(request.user)
        return api_response(data=_settings_payload(organization))

    @handle_exceptions
    @check_authentication('core.settings.update')
    def create(self, request):
        organization = require_organization(request.user)
        incoming = set(request.data.keys())

        if incoming & BRANDING_FIELDS and not user_has_permission(request.user, 'core.branding.update'):
            return api_response(success=False, error='You do not have permission to change branding.',
                                status_code=status.HTTP_403_FORBIDDEN, user_unauthorized=True)

        info = OrganizationInfoSerializer(organization, data=request.data, partial=True)
        org_settings = organization.settings
        form = OrganizationSettingsSerializer(org_settings, data=request.data, partial=True)
        if not info.is_valid():
            return api_error(_first_error(info))
        if not form.is_valid():
            return api_error(_first_error(form))

        info.save()
        remove_logo = str(request.data.get('remove_logo', '')).lower() in ('true', '1')
        if remove_logo and org_settings.logo:
            org_settings.logo.delete(save=False)
            org_settings.logo = ''
            org_settings.save(update_fields=['logo', 'updated_at'])
        form.save()
        return api_response(data=_settings_payload(organization))


class BranchViewSet(viewsets.ViewSet):
    def _queryset(self, request):
        return Branch.objects.for_organization(require_organization(request.user))

    @handle_exceptions
    @check_authentication('core.branch.view')
    def list(self, request):
        queryset = self._queryset(request)
        params = request.query_params
        if params.get('active') in ('true', 'false'):
            queryset = queryset.filter(active=params['active'] == 'true')
        search = (params.get('search') or '').strip()
        if search:
            queryset = queryset.filter(Q(name__icontains=search) | Q(code__icontains=search)
                                       | Q(city__icontains=search))
        queryset = queryset.order_by(_ordering(params.get('ordering'), {'name', 'code', 'city'}), 'pk')
        return api_response(data=paginate(request, queryset, lambda rows: BranchSerializer(rows, many=True).data))

    @handle_exceptions
    @check_authentication('core.branch.view')
    def retrieve(self, request, pk):
        branch = self._queryset(request).filter(pk=pk).first()
        if branch is None:
            return api_error('Branch not found.', status.HTTP_404_NOT_FOUND)
        return api_response(data=BranchSerializer(branch).data)

    @handle_exceptions
    @check_authentication('core.branch.manage')
    def create(self, request):
        organization = require_organization(request.user)
        serializer = BranchSerializer(data=request.data, context={'organization': organization})
        if not serializer.is_valid():
            return api_error(_first_error(serializer))
        branch = serializer.save(organization=organization)
        return api_response(data=BranchSerializer(branch).data, status_code=status.HTTP_201_CREATED)

    @handle_exceptions
    @check_authentication('core.branch.manage')
    def update(self, request, pk):
        branch = self._queryset(request).filter(pk=pk).first()
        if branch is None:
            return api_error('Branch not found.', status.HTTP_404_NOT_FOUND)
        serializer = BranchSerializer(branch, data=request.data, partial=True,
                                      context={'organization': branch.organization})
        if not serializer.is_valid():
            return api_error(_first_error(serializer))
        return api_response(data=BranchSerializer(serializer.save()).data)

    @handle_exceptions
    @check_authentication('core.branch.manage')
    def destroy(self, request, pk):
        """Branches are deactivated, never deleted, so their history stays intact."""
        branch = self._queryset(request).filter(pk=pk).first()
        if branch is None:
            return api_error('Branch not found.', status.HTTP_404_NOT_FOUND)
        branch.active = False
        branch.save(update_fields=['active', 'updated_at'])
        return api_response(data={'id': branch.pk, 'deactivated': True})


class DepartmentViewSet(viewsets.ViewSet):
    def _queryset(self, request):
        return Department.objects.for_organization(require_organization(request.user)).select_related('branch')

    @handle_exceptions
    @check_authentication('core.department.view')
    def list(self, request):
        queryset = self._queryset(request)
        params = request.query_params
        if params.get('branch'):
            queryset = queryset.filter(branch_id=params['branch'])
        if params.get('active') in ('true', 'false'):
            queryset = queryset.filter(active=params['active'] == 'true')
        search = (params.get('search') or '').strip()
        if search:
            queryset = queryset.filter(Q(name__icontains=search) | Q(code__icontains=search))
        queryset = queryset.order_by(_ordering(params.get('ordering'), {'name', 'code'}), 'pk')
        return api_response(data=paginate(request, queryset, lambda rows: DepartmentSerializer(rows, many=True).data))

    @handle_exceptions
    @check_authentication('core.department.view')
    def retrieve(self, request, pk):
        department = self._queryset(request).filter(pk=pk).first()
        if department is None:
            return api_error('Department not found.', status.HTTP_404_NOT_FOUND)
        return api_response(data=DepartmentSerializer(department).data)

    @handle_exceptions
    @check_authentication('core.department.manage')
    def create(self, request):
        organization = require_organization(request.user)
        serializer = DepartmentSerializer(data=request.data, context={'organization': organization})
        if not serializer.is_valid():
            return api_error(_first_error(serializer))
        department = serializer.save(organization=organization)
        return api_response(data=DepartmentSerializer(department).data, status_code=status.HTTP_201_CREATED)

    @handle_exceptions
    @check_authentication('core.department.manage')
    def update(self, request, pk):
        department = self._queryset(request).filter(pk=pk).first()
        if department is None:
            return api_error('Department not found.', status.HTTP_404_NOT_FOUND)
        serializer = DepartmentSerializer(department, data=request.data, partial=True,
                                          context={'organization': department.organization})
        if not serializer.is_valid():
            return api_error(_first_error(serializer))
        return api_response(data=DepartmentSerializer(serializer.save()).data)

    @handle_exceptions
    @check_authentication('core.department.manage')
    def destroy(self, request, pk):
        department = self._queryset(request).filter(pk=pk).first()
        if department is None:
            return api_error('Department not found.', status.HTTP_404_NOT_FOUND)
        department.active = False
        department.save(update_fields=['active', 'updated_at'])
        return api_response(data={'id': department.pk, 'deactivated': True})


class ModuleViewSet(viewsets.ViewSet):
    """Read-only. Modules are switched on and off by the DRP platform administrator."""

    @handle_exceptions
    @check_authentication('core.module.view')
    def list(self, request):
        organization = require_organization(request.user)
        enabled = get_enabled_module_keys(organization)
        modules = Module.objects.filter(active=True).prefetch_related('requires', 'enhanced_by')
        data = [{
            'key': m.key,
            'name': m.name,
            'description': m.description,
            'icon': m.icon,
            'is_core': m.is_core,
            'enabled': m.key in enabled,
            'requires': [r.key for r in m.requires.all()],
            'enhanced_by': [e.key for e in m.enhanced_by.all()],
            'full_workflow_available': all(e.key in enabled for e in m.enhanced_by.all()),
        } for m in modules]
        return api_response(data={'modules': data})


class TaxRateViewSet(TenantCrudViewSet):
    model = TaxRate
    serializer_class = TaxRateSerializer
    view_permission = 'core.tax.view'
    manage_permission = 'core.tax.manage'
    ordering_fields = ('name', 'rate')
    not_found_message = 'Tax rate not found.'
