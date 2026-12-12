from django.contrib.auth import authenticate, get_user_model, login, logout
from django.db.models import Q
from utils import events
from rest_framework import status, viewsets
from rest_framework.throttling import ScopedRateThrottle

from AccessControl.models import Membership
from AccessControl.services import apply_scope, get_access_denial, require_organization
from utils.decorators import check_authentication, handle_exceptions
from utils.pagination import paginate
from utils.permissions import user_has_permission
from utils.responses import api_error, api_response

from .serializers import MemberSerializer, MemberWriteSerializer, PreferencesSerializer
from .services import (
    build_me_payload, create_member, deactivate_member, reactivate_member, update_member,
)


class AuthViewSet(viewsets.ViewSet):
    """POST: sign in with email and password."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'login'

    @handle_exceptions
    def create(self, request):
        email = (request.data.get('email') or '').strip().lower()
        password = request.data.get('password') or ''
        if not email or not password:
            return api_error('Email and password are required.')

        user = authenticate(request, email=email, password=password)
        if user is None:
            known = get_user_model().objects.filter(email=email).first()
            if known is not None:
                events.emit('auth.sign_in_failed', user=known)
            return api_error('Invalid email or password.', status.HTTP_401_UNAUTHORIZED)

        denial = get_access_denial(request, user, for_login=True)
        if denial:
            return api_response(success=False, error=denial, status_code=status.HTTP_403_FORBIDDEN,
                                user_unauthorized=True)

        login(request, user)
        events.emit('auth.signed_in', user=user)
        return api_response(data={'user_id': user.pk, 'is_platform_admin': user.is_superuser})


class LogoutViewSet(viewsets.ViewSet):
    """POST: sign out."""

    @handle_exceptions
    def create(self, request):
        if request.user.is_authenticated:
            events.emit('auth.signed_out', user=request.user)
        logout(request)
        return api_response(data={'logged_out': True})


class MeViewSet(viewsets.ViewSet):
    """The signed-in user's own context. GET reads it; POST updates personal preferences."""

    @handle_exceptions
    @check_authentication()
    def list(self, request):
        return api_response(data=build_me_payload(request))

    @handle_exceptions
    @check_authentication()
    def create(self, request):
        serializer = PreferencesSerializer(data=request.data)
        if not serializer.is_valid():
            return api_error(next(iter(serializer.errors.values()))[0])

        user = request.user
        for field, value in serializer.validated_data.items():
            setattr(user, field, value)
        user.save()
        return api_response(data=build_me_payload(request))


class UsersViewSet(viewsets.ViewSet):
    """Users of the signed-in user's organization. The organization always comes from
    the account, never from the request."""

    ORDERING = {'name': 'user__first_name', 'email': 'user__email', 'created': 'created_at'}

    def _members(self, request, code):
        organization = require_organization(request.user)
        queryset = (
            Membership.objects.for_organization(organization)
            .select_related('user', 'department', 'reports_to__user')
            .prefetch_related('branches', 'roles')
        )
        return apply_scope(request.user, queryset, code, owner_field='user', branch_field='branches')

    @handle_exceptions
    @check_authentication('core.user.view')
    def list(self, request):
        queryset = self._members(request, 'core.user.view')
        params = request.query_params

        search = (params.get('search') or '').strip()
        if search:
            queryset = queryset.filter(
                Q(user__email__icontains=search) | Q(user__first_name__icontains=search)
                | Q(user__last_name__icontains=search) | Q(employee_code__icontains=search)
            )
        if params.get('department'):
            queryset = queryset.filter(department_id=params['department'])
        if params.get('branch'):
            queryset = queryset.filter(branches__pk=params['branch'])
        if params.get('role'):
            queryset = queryset.filter(roles__pk=params['role'])
        if params.get('active') in ('true', 'false'):
            queryset = queryset.filter(active=params['active'] == 'true')

        ordering = params.get('ordering', 'name')
        descending = ordering.startswith('-')
        field = self.ORDERING.get(ordering.lstrip('-'), 'user__first_name')
        queryset = queryset.distinct().order_by(f"{'-' if descending else ''}{field}", 'pk')

        data = paginate(request, queryset, lambda rows: MemberSerializer(rows, many=True).data)
        return api_response(data=data)

    @handle_exceptions
    @check_authentication('core.user.view')
    def retrieve(self, request, pk):
        membership = self._members(request, 'core.user.view').filter(pk=pk).first()
        if membership is None:
            return api_error('User not found.', status.HTTP_404_NOT_FOUND)
        return api_response(data=MemberSerializer(membership).data)

    @handle_exceptions
    @check_authentication('core.user.create')
    def create(self, request):
        organization = require_organization(request.user)
        serializer = MemberWriteSerializer(data=request.data)
        if not serializer.is_valid():
            return api_error(next(iter(serializer.errors.values()))[0])

        membership = create_member(organization, request.user, serializer.validated_data)
        return api_response(data=MemberSerializer(membership).data, status_code=status.HTTP_201_CREATED)

    @handle_exceptions
    @check_authentication('core.user.update')
    def update(self, request, pk):
        membership = self._members(request, 'core.user.update').filter(pk=pk).first()
        if membership is None:
            return api_error('User not found.', status.HTTP_404_NOT_FOUND)

        serializer = MemberWriteSerializer(data=request.data, partial=True)
        if not serializer.is_valid():
            return api_error(next(iter(serializer.errors.values()))[0])

        data = serializer.validated_data
        data.pop('email', None)  # the login email cannot be changed here
        active = data.pop('active', None)
        if active is not None and not user_has_permission(request.user, 'core.user.deactivate'):
            return api_response(success=False, error='You do not have permission to change account status.',
                                status_code=status.HTTP_403_FORBIDDEN, user_unauthorized=True)

        membership = update_member(membership, request.user, data)
        if active is True:
            membership = reactivate_member(membership)
        elif active is False:
            membership = deactivate_member(membership, request.user)
        return api_response(data=MemberSerializer(membership).data)

    @handle_exceptions
    @check_authentication('core.user.deactivate')
    def destroy(self, request, pk):
        membership = self._members(request, 'core.user.deactivate').filter(pk=pk).first()
        if membership is None:
            return api_error('User not found.', status.HTTP_404_NOT_FOUND)

        deactivate_member(membership, request.user)
        return api_response(data={'id': membership.pk, 'deactivated': True})
