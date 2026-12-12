from rest_framework import status
from rest_framework.exceptions import NotAuthenticated, PermissionDenied, Throttled
from rest_framework.views import exception_handler as drf_exception_handler


class ServiceError(Exception):
    """Raised by business logic for an expected failure. The message is shown to the
    user as is, so it must never contain internals."""

    def __init__(self, message, status_code=status.HTTP_400_BAD_REQUEST):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def flatten_errors(data):
    """Turns DRF validation errors into one readable string."""
    if isinstance(data, dict):
        parts = []
        for key, value in data.items():
            text = flatten_errors(value)
            parts.append(text if key in ('detail', 'non_field_errors') else f"{key}: {text}")
        return ' '.join(parts)
    if isinstance(data, (list, tuple)):
        return ' '.join(flatten_errors(item) for item in data)
    return str(data)


def custom_exception_handler(exc, context):
    """Framework-level errors (throttling, CSRF, bad auth) use the same JSON structure as every API."""
    response = drf_exception_handler(exc, context)
    if response is None:
        return None

    if isinstance(exc, Throttled):
        error = f"Too many attempts. Try again in {int(exc.wait or 60)} seconds."
    else:
        error = flatten_errors(response.data)

    response.data = {
        "success": False,
        "user_not_logged_in": isinstance(exc, NotAuthenticated),
        "user_unauthorized": isinstance(exc, PermissionDenied),
        "data": None,
        "error": error,
    }
    return response
