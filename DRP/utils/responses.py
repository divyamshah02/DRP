from rest_framework import status
from rest_framework.response import Response


def api_response(success=True, data=None, error=None, status_code=status.HTTP_200_OK,
                 user_not_logged_in=False, user_unauthorized=False):
    """Every API in DRP returns this exact structure."""
    return Response({
        "success": success,
        "user_not_logged_in": user_not_logged_in,
        "user_unauthorized": user_unauthorized,
        "data": data,
        "error": error,
    }, status=status_code)


def api_error(error, status_code=status.HTTP_400_BAD_REQUEST):
    return api_response(success=False, error=error, status_code=status_code)
