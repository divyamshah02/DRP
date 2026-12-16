from django.db.models import Q
from rest_framework import status, viewsets
from rest_framework.decorators import action

from Organization.models import Organization
from utils.decorators import check_platform_admin, handle_exceptions
from utils.pagination import paginate
from utils.responses import api_error, api_response

from . import pricing, services
from .serializers import (
    ActiveSerializer, AdministratorSerializer, CustomerCreateSerializer, ModuleToggleSerializer,
    OrganizationUpdateSerializer, PasswordSerializer, PricingSaveSerializer, SubscriptionUpdateSerializer,
)


def _first_error(serializer):
    value = next(iter(serializer.errors.values()))
    while isinstance(value, (list, dict)):
        value = value[0] if isinstance(value, list) else next(iter(value.values()))
    field = next(iter(serializer.errors.keys()))
    message = str(value)
    return message if field in ('non_field_errors', 'detail') or message.lower().startswith(field) else f'{field.replace("_", " ").capitalize()}: {message}'


def _valid(serializer_class, request, partial=False):
    serializer = serializer_class(data=request.data, partial=partial)
    if not serializer.is_valid():
        return None, api_error(_first_error(serializer))
    return dict(serializer.validated_data), None


class PlatformOrganizationViewSet(viewsets.ViewSet):
    """Customer organizations, for DRP platform administrators only."""

    def _get(self, pk):
        return services.organizations_queryset().filter(pk=pk).first()

    @handle_exceptions
    @check_platform_admin
    def list(self, request):
        params = request.query_params
        queryset = services.organizations_queryset()
        search = (params.get('search') or '').strip()
        if search:
            queryset = queryset.filter(Q(name__icontains=search) | Q(slug__icontains=search) | Q(email__icontains=search))
        if params.get('status'):
            queryset = queryset.filter(services.effective_status_q(params['status'], 'subscription__'))
        if params.get('active') in ('true', 'false'):
            queryset = queryset.filter(active=params['active'] == 'true')
        ordering = {'name': 'name', 'created': 'created_at'}.get((params.get('ordering') or 'name').lstrip('-'), 'name')
        if (params.get('ordering') or '').startswith('-'):
            ordering = '-' + ordering
        queryset = queryset.order_by(ordering, 'pk')
        return api_response(data=paginate(request, queryset, services.serialize_organizations))

    @handle_exceptions
    @check_platform_admin
    def retrieve(self, request, pk):
        organization = self._get(pk)
        if organization is None:
            return api_error('Organization not found.', status.HTTP_404_NOT_FOUND)
        return api_response(data=services.organization_detail(organization))

    @handle_exceptions
    @check_platform_admin
    def create(self, request):
        data, error = _valid(CustomerCreateSerializer, request)
        if error:
            return error
        organization = services.create_customer(data)
        return api_response(data=services.organization_detail(self._get(organization.pk)), status_code=status.HTTP_201_CREATED)

    @handle_exceptions
    @check_platform_admin
    def update(self, request, pk):
        organization = Organization.objects.filter(pk=pk).first()
        if organization is None:
            return api_error('Organization not found.', status.HTTP_404_NOT_FOUND)
        data, error = _valid(OrganizationUpdateSerializer, request, partial=True)
        if error:
            return error
        services.update_organization(organization, data)
        return api_response(data=services.organization_detail(self._get(pk)))

    @action(detail=True, methods=['put'], url_path='subscription')
    @handle_exceptions
    @check_platform_admin
    def subscription(self, request, pk):
        organization = Organization.objects.filter(pk=pk).first()
        if organization is None:
            return api_error('Organization not found.', status.HTTP_404_NOT_FOUND)
        data, error = _valid(SubscriptionUpdateSerializer, request, partial=True)
        if error:
            return error
        services.update_subscription(organization, data)
        return api_response(data=services.organization_detail(self._get(pk)))

    @action(detail=True, methods=['put'], url_path=r'modules/(?P<module_key>[a-z0-9_-]+)')
    @handle_exceptions
    @check_platform_admin
    def module(self, request, pk, module_key):
        organization = Organization.objects.filter(pk=pk).first()
        if organization is None:
            return api_error('Organization not found.', status.HTTP_404_NOT_FOUND)
        data, error = _valid(ModuleToggleSerializer, request)
        if error:
            return error
        services.set_module(organization, module_key, data['enabled'])
        return api_response(data=services.organization_detail(self._get(pk)))

    @action(detail=True, methods=['get'], url_path='users')
    @handle_exceptions
    @check_platform_admin
    def users(self, request, pk):
        organization = Organization.objects.filter(pk=pk).first()
        if organization is None:
            return api_error('Organization not found.', status.HTTP_404_NOT_FOUND)
        return api_response(data=services.list_members(organization))

    @action(detail=True, methods=['post'], url_path='administrators')
    @handle_exceptions
    @check_platform_admin
    def administrators(self, request, pk):
        organization = Organization.objects.filter(pk=pk).first()
        if organization is None:
            return api_error('Organization not found.', status.HTTP_404_NOT_FOUND)
        data, error = _valid(AdministratorSerializer, request)
        if error:
            return error
        services.add_administrator(organization, data)
        return api_response(data=services.list_members(organization), status_code=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path=r'users/(?P<user_id>\d+)/password')
    @handle_exceptions
    @check_platform_admin
    def user_password(self, request, pk, user_id):
        organization = Organization.objects.filter(pk=pk).first()
        if organization is None:
            return api_error('Organization not found.', status.HTTP_404_NOT_FOUND)
        data, error = _valid(PasswordSerializer, request)
        if error:
            return error
        services.set_member_password(organization, user_id, data['password'])
        return api_response(data={'ok': True})

    @action(detail=True, methods=['post'], url_path=r'users/(?P<user_id>\d+)/active')
    @handle_exceptions
    @check_platform_admin
    def user_active(self, request, pk, user_id):
        organization = Organization.objects.filter(pk=pk).first()
        if organization is None:
            return api_error('Organization not found.', status.HTTP_404_NOT_FOUND)
        data, error = _valid(ActiveSerializer, request)
        if error:
            return error
        services.set_member_active(organization, user_id, data['active'])
        return api_response(data=services.list_members(organization))


class PlatformModuleViewSet(viewsets.ViewSet):
    """The module catalog, to choose from when creating a customer."""

    @handle_exceptions
    @check_platform_admin
    def list(self, request):
        return api_response(data=services.module_states())


class PlatformSummaryViewSet(viewsets.ViewSet):

    @handle_exceptions
    @check_platform_admin
    def list(self, request):
        return api_response(data=services.summary())


class PlatformPricingViewSet(viewsets.ViewSet):
    """The price list behind the price calculator: module prices, bundles, GST, maintenance and hosting."""

    @handle_exceptions
    @check_platform_admin
    def list(self, request):
        return api_response(data=pricing.catalogue())

    @handle_exceptions
    @check_platform_admin
    def create(self, request):
        data, error = _valid(PricingSaveSerializer, request)
        if error:
            return error
        return api_response(data=pricing.save_catalogue(data))
