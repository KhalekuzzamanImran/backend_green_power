"""
Custom middleware for Green Power Backend.

Provides request logging, security headers, and other
cross-cutting concerns.
"""

import logging
import time
import uuid
from typing import Callable

from django.http import HttpRequest, HttpResponse

logger = logging.getLogger('apps.core.middleware')


class RequestLoggingMiddleware:
    """
    Middleware for logging HTTP requests and responses.

    Logs request details, timing information, and response status.
    Also adds a unique request ID for request tracing.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        # Generate unique request ID
        request_id = str(uuid.uuid4())
        request.request_id = request_id

        # Get client IP (considering proxies)
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            ip_address = x_forwarded_for.split(',')[0].strip()
        else:
            ip_address = request.META.get('REMOTE_ADDR', 'unknown')

        request.client_ip = ip_address

        # Start timing
        start_time = time.perf_counter()

        # Log incoming request
        logger.info(
            f"Request started",
            extra={
                'request_id': request_id,
                'method': request.method,
                'path': request.path,
                'ip_address': ip_address,
                'user_agent': request.META.get('HTTP_USER_AGENT', 'unknown'),
            }
        )

        # Process request
        response = self.get_response(request)

        # Calculate duration
        duration_ms = (time.perf_counter() - start_time) * 1000

        # Add request ID to response headers
        response['X-Request-ID'] = request_id

        # Log response
        log_level = logging.INFO if response.status_code < 400 else logging.WARNING
        logger.log(
            log_level,
            f"Request completed",
            extra={
                'request_id': request_id,
                'method': request.method,
                'path': request.path,
                'status_code': response.status_code,
                'duration_ms': round(duration_ms, 2),
                'ip_address': ip_address,
            }
        )

        return response


class SecurityHeadersMiddleware:
    """
    Middleware for adding additional security headers.

    Supplements Django's built-in security middleware with
    additional headers for enhanced security.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)

        # Add security headers (some may be redundant with Django settings)
        response['X-Content-Type-Options'] = 'nosniff'
        response['X-Frame-Options'] = 'DENY'
        response['X-XSS-Protection'] = '1; mode=block'
        response['Referrer-Policy'] = 'strict-origin-when-cross-origin'

        # Permissions Policy (formerly Feature-Policy)
        response['Permissions-Policy'] = (
            'accelerometer=(), camera=(), geolocation=(), gyroscope=(), '
            'magnetometer=(), microphone=(), payment=(), usb=()'
        )

        return response


class MaintenanceModeMiddleware:
    """
    Middleware for handling maintenance mode.

    Returns a 503 response when the application is in maintenance mode.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        from django.conf import settings

        # Check if maintenance mode is enabled
        if getattr(settings, 'MAINTENANCE_MODE', False):
            # Allow health check endpoints
            if request.path.startswith('/health'):
                return self.get_response(request)

            # Allow admin if configured
            allowed_ips = getattr(settings, 'MAINTENANCE_MODE_ALLOWED_IPS', [])
            client_ip = getattr(request, 'client_ip', request.META.get('REMOTE_ADDR'))

            if client_ip in allowed_ips:
                return self.get_response(request)

            return HttpResponse(
                '{"error": "Service temporarily unavailable for maintenance"}',
                content_type='application/json',
                status=503,
            )

        return self.get_response(request)
