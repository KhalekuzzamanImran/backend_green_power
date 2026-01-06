"""
Custom exception handling for Green Power Backend.

Provides standardized error responses for the REST API.
"""

import logging
from typing import Any

from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404
from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.views import exception_handler

logger = logging.getLogger('apps.core.exceptions')


class BaseAPIException(APIException):
    """Base exception class for API errors."""

    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    default_detail = 'An unexpected error occurred.'
    default_code = 'internal_error'

    def __init__(
        self,
        detail: str | None = None,
        code: str | None = None,
        extra: dict | None = None,
    ):
        super().__init__(detail=detail, code=code)
        self.extra = extra or {}


class BadRequestError(BaseAPIException):
    """400 Bad Request."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = 'Invalid request.'
    default_code = 'bad_request'


class UnauthorizedError(BaseAPIException):
    """401 Unauthorized."""

    status_code = status.HTTP_401_UNAUTHORIZED
    default_detail = 'Authentication required.'
    default_code = 'unauthorized'


class ForbiddenError(BaseAPIException):
    """403 Forbidden."""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = 'You do not have permission to perform this action.'
    default_code = 'forbidden'


class NotFoundError(BaseAPIException):
    """404 Not Found."""

    status_code = status.HTTP_404_NOT_FOUND
    default_detail = 'Resource not found.'
    default_code = 'not_found'


class ConflictError(BaseAPIException):
    """409 Conflict."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = 'Resource conflict.'
    default_code = 'conflict'


class RateLimitError(BaseAPIException):
    """429 Too Many Requests."""

    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    default_detail = 'Too many requests. Please try again later.'
    default_code = 'rate_limited'


class ServiceUnavailableError(BaseAPIException):
    """503 Service Unavailable."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = 'Service temporarily unavailable.'
    default_code = 'service_unavailable'


def custom_exception_handler(
    exc: Exception,
    context: dict[str, Any],
) -> Response | None:
    """
    Custom exception handler for Django REST Framework.

    Provides consistent error response format across the API.

    Response format:
    {
        "error": {
            "code": "error_code",
            "message": "Human-readable error message",
            "details": {...}  // Optional additional details
        }
    }
    """
    # Get the request for logging
    request = context.get('request')
    request_id = getattr(request, 'request_id', 'unknown') if request else 'unknown'

    # Let DRF handle it first
    response = exception_handler(exc, context)

    # Handle Django's built-in exceptions
    if isinstance(exc, Http404):
        exc = NotFoundError()
        response = exception_handler(exc, context)
    elif isinstance(exc, PermissionDenied):
        exc = ForbiddenError()
        response = exception_handler(exc, context)
    elif isinstance(exc, ValidationError):
        exc = BadRequestError(detail=str(exc))
        response = exception_handler(exc, context)

    # If DRF handled the exception
    if response is not None:
        error_code = getattr(exc, 'default_code', 'error')
        error_detail = response.data

        # Handle different response data formats
        if isinstance(error_detail, dict):
            if 'detail' in error_detail:
                message = error_detail['detail']
                details = {k: v for k, v in error_detail.items() if k != 'detail'}
            else:
                message = 'Validation error'
                details = error_detail
        elif isinstance(error_detail, list):
            message = error_detail[0] if error_detail else 'An error occurred'
            details = {'errors': error_detail}
        else:
            message = str(error_detail)
            details = {}

        # Add extra data from custom exceptions
        if isinstance(exc, BaseAPIException) and exc.extra:
            details.update(exc.extra)

        # Build standardized response
        response.data = {
            'error': {
                'code': error_code,
                'message': message,
                'request_id': request_id,
            }
        }

        if details:
            response.data['error']['details'] = details

        # Log the error
        log_level = logging.WARNING if response.status_code < 500 else logging.ERROR
        logger.log(
            log_level,
            f"API Error: {error_code}",
            extra={
                'request_id': request_id,
                'status_code': response.status_code,
                'error_code': error_code,
                'error_message': message,
                'path': request.path if request else 'unknown',
            },
            exc_info=response.status_code >= 500,
        )

    else:
        # Unhandled exception - log it and return generic error
        logger.exception(
            f"Unhandled exception",
            extra={
                'request_id': request_id,
                'exception_type': type(exc).__name__,
                'exception_message': str(exc),
            }
        )

        response = Response(
            {
                'error': {
                    'code': 'internal_error',
                    'message': 'An unexpected error occurred.',
                    'request_id': request_id,
                }
            },
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    return response
