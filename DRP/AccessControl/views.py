from django.db.models import Q
from rest_framework import status, viewsets
from rest_framework.decorators import action

from utils.decorators import check_authentication, handle_exceptions
from utils.pagination import paginate
from utils.pagination import paginate
from utils.responses import api_error, api_response

from .constants import SCOPE_CHOICES
from .models import Permission, Role
from .serializers import PermissionSerializer, RoleSerializer, RoleWriteSerializer
from .services import add_standard_roles, get_enabled_module_keys, require_organization, save_role, standard_roles


class PermissionViewSet(viewsets.ViewSet):
    """Catalog of permission codes that can be put into roles (enabled modules only)."""

    @handle_exceptions
    @check_authentication('core.role.view')
    def list(self, request):
        organization = require_organization(request.user)
        permissions = Permission.objects.filter(module_key__in=get_enabled_module_keys(organization))
        return api_response(data={
            'permissions': PermissionSerializer(permissions, many=True).data,
            'scopes': [{'key': key, 'label': label} for key, label in SCOPE_CHOICES],
        })


class RoleViewSet(viewsets.ViewSet):
    @action(detail=False, methods=['get', 'post'], url_path='standard')
    @handle_exceptions
    @check_authentication('core.role.view')
    def standard(self, request):
        """GET: the usual roles for the modules this company uses. POST {keys: [...]}: add the chosen ones."""
        organization = require_organization(request.user)
        if request.method == 'POST':
            from AccessControl.services import has_permission
            if not has_permission(request.user, 'core.role.manage'):
                return api_error('You do not have permission to add roles.', status.HTTP_403_FORBIDDEN)
            keys = request.data.get('keys')
            if not isinstance(keys, list) or not keys:
                return api_error('Choose at least one role to add.')
            created = add_standard_roles(organization, request.user, keys)
            return api_response(data={'created': [r.name for r in created]}, status_code=status.HTTP_201_CREATED)
        rows = standard_roles(organization)
        for row in rows:
            row['permissions'] = len(row['permissions'])
        return api_response(data=rows)

    def _queryset(self, request):
        organization = require_organization(request.user)
        return (
            Role.objects.for_organization(organization)
            .prefetch_related('role_permissions__permission')
        )

    @handle_exceptions
    @check_authentication('core.role.view')
    def list(self, request):
        queryset = self._queryset(request)
        params = request.query_params
        if params.get('active') in ('true', 'false'):
            queryset = queryset.filter(active=params['active'] == 'true')
        search = (params.get('search') or '').strip()
        if search:
            queryset = queryset.filter(Q(name__icontains=search) | Q(description__icontains=search))
        queryset = queryset.order_by('-name' if params.get('ordering') == '-name' else 'name', 'pk')
        return api_response(data=paginate(request, queryset, lambda rows: RoleSerializer(rows, many=True).data))

    @handle_exceptions
    @check_authentication('core.role.view')
    def retrieve(self, request, pk):
        role = self._queryset(request).filter(pk=pk).first()
        if role is None:
            return api_error('Role not found.', status.HTTP_404_NOT_FOUND)
        return api_response(data=RoleSerializer(role).data)

    @handle_exceptions
    @check_authentication('core.role.manage')
    def create(self, request):
        organization = require_organization(request.user)
        serializer = RoleWriteSerializer(data=request.data)
        if not serializer.is_valid():
            return api_error(next(iter(serializer.errors.values()))[0])
        role = save_role(organization, request.user, serializer.validated_data)
        return api_response(data=RoleSerializer(role).data, status_code=status.HTTP_201_CREATED)

    @handle_exceptions
    @check_authentication('core.role.manage')
    def update(self, request, pk):
        role = self._queryset(request).filter(pk=pk).first()
        if role is None:
            return api_error('Role not found.', status.HTTP_404_NOT_FOUND)
        serializer = RoleWriteSerializer(data=request.data, partial=True)
        if not serializer.is_valid():
            return api_error(next(iter(serializer.errors.values()))[0])
        role = save_role(role.organization, request.user, serializer.validated_data, role=role)
        return api_response(data=RoleSerializer(role).data)

    @handle_exceptions
    @check_authentication('core.role.manage')
    def destroy(self, request, pk):
        """A role in use cannot be removed; deactivate it instead (active=false)."""
        role = self._queryset(request).filter(pk=pk).first()
        if role is None:
            return api_error('Role not found.', status.HTTP_404_NOT_FOUND)
        if role.is_system:
            return api_error('System roles cannot be deleted.', status.HTTP_403_FORBIDDEN)
        if role.members.exists():
            return api_error('This role is assigned to users. Remove it from them or deactivate it.')
        role.delete()
        return api_response(data={'id': int(pk), 'deleted': True})
