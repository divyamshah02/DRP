import logging
from functools import wraps

from django.contrib.auth import logout
from django.shortcuts import redirect, render
from rest_framework import status

from .exceptions import ServiceError
from .permissions import user_has_permission
from .responses import api_response

logger = logging.getLogger(__name__)

SAFE_METHODS = ('GET', 'HEAD', 'OPTIONS')


def handle_exceptions(view_func):
    """Catches any exception so the client always gets the standard JSON structure.
    Expected failures (ServiceError) show their message; anything else is logged and
    shown as a generic error so internals never reach the frontend."""
    @wraps(view_func)
    def _wrapped_view(self, request, *args, **kwargs):
        try:
            return view_func(self, request, *args, **kwargs)
        except ServiceError as ex:
            return api_response(
                success=False,
                error=ex.message,
                status_code=ex.status_code,
                user_unauthorized=ex.status_code == status.HTTP_403_FORBIDDEN,
            )
        except Exception:
            logger.exception("Unhandled error in %s", view_func.__qualname__)
            return api_response(
                success=False,
                error="Something went wrong. Please try again.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
    return _wrapped_view


def authorize(request, permission=None):
    """The checks behind check_authentication, usable from inside a view when the
    permission is only known at runtime. Returns an error Response, or None when allowed.

    Checks that the user is logged in, belongs to an organization that may use the
    platform, and (when `permission` is given: a code or a list of codes, any one is
    enough) holds the permission through the central permission system.

    Expired subscriptions are read-only: anything but GET is refused."""
    from AccessControl.services import get_access_denial, get_access_level, get_user_organization

    user = request.user

    if not user.is_authenticated:
        return api_response(
            success=False,
            error="User not authenticated",
            status_code=status.HTTP_401_UNAUTHORIZED,
            user_not_logged_in=True,
        )

    denial = get_access_denial(request, user)
    if denial:
        return api_response(
            success=False, error=denial,
            status_code=status.HTTP_403_FORBIDDEN, user_unauthorized=True,
        )

    if not user.is_superuser and request.method not in SAFE_METHODS:
        if get_access_level(get_user_organization(user)) == 'read_only':
            return api_response(
                success=False,
                error="This organization's subscription has expired. The account is read-only.",
                status_code=status.HTTP_403_FORBIDDEN, user_unauthorized=True,
            )

    if permission:
        codes = permission if isinstance(permission, (list, tuple, set)) else [permission]
        if not any(user_has_permission(user, code) for code in codes):
            return api_response(
                success=False,
                error="You do not have permission to perform this action.",
                status_code=status.HTTP_403_FORBIDDEN,
                user_unauthorized=True,
            )
    return None


def check_authentication(permission=None):
    """Decorator form of authorize()."""
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(self, request, *args, **kwargs):
            denied = authorize(request, permission)
            if denied is not None:
                return denied
            return view_func(self, request, *args, **kwargs)
        return _wrapped_view
    return decorator


def check_page_authentication(permission=None):
    """Same checks for HTML pages. Visitors who are not signed in (or may not use the
    platform) go to the login page; signed-in users without `permission` see a 403 page."""
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(self, request, *args, **kwargs):
            from AccessControl.services import get_access_denial

            user = request.user
            if not user.is_authenticated:
                return redirect('login-list')

            if get_access_denial(request, user):
                logout(request)
                return redirect('login-list')

            if permission:
                from AccessControl.services import is_platform_admin
                if is_platform_admin(user):  # customer pages need an organization; the console is elsewhere
                    return redirect('dashboard-list')
                codes = permission if isinstance(permission, (list, tuple, set)) else [permission]
                if not any(user_has_permission(user, code) for code in codes):
                    return render(request, 'errors/403.html', status=status.HTTP_403_FORBIDDEN)

            return view_func(self, request, *args, **kwargs)
        return _wrapped_view
    return decorator


def authorize_platform(request):
    """Checks for the platform console: only a DRP platform administrator gets through.
    Returns an error Response, or None when allowed."""
    from AccessControl.services import is_platform_admin

    if not request.user.is_authenticated:
        return api_response(success=False, error="User not authenticated",
                            status_code=status.HTTP_401_UNAUTHORIZED, user_not_logged_in=True)
    if not is_platform_admin(request.user):
        return api_response(success=False, error="This area is for DRP platform administrators.",
                            status_code=status.HTTP_403_FORBIDDEN, user_unauthorized=True)
    return None


def check_platform_admin(view_func):
    @wraps(view_func)
    def _wrapped_view(self, request, *args, **kwargs):
        denied = authorize_platform(request)
        if denied is not None:
            return denied
        return view_func(self, request, *args, **kwargs)
    return _wrapped_view


def check_platform_page(view_func):
    """Page form of check_platform_admin."""
    @wraps(view_func)
    def _wrapped_view(self, request, *args, **kwargs):
        from AccessControl.services import is_platform_admin

        if not request.user.is_authenticated:
            return redirect('login-list')
        if not is_platform_admin(request.user):
            return render(request, 'errors/403.html', status=status.HTTP_403_FORBIDDEN)
        return view_func(self, request, *args, **kwargs)
    return _wrapped_view
