"""
Core views for Green Power Backend.

Provides health check and system status endpoints.
"""

import logging
import time
from typing import Any

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .mongodb import MongoDBManager

logger = logging.getLogger('apps.core.views')


class HealthCheckView(APIView):
    """
    Basic health check endpoint.

    Returns a simple status indicating the application is running.
    This endpoint is suitable for load balancer health checks.
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request) -> Response:
        """Return basic health status."""
        return Response(
            {
                'status': 'healthy',
                'timestamp': time.time(),
            },
            status=status.HTTP_200_OK,
        )


class ReadinessCheckView(APIView):
    """
    Readiness check endpoint.

    Verifies that all dependencies are available and the application
    is ready to serve traffic. Returns detailed status of each dependency.
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request) -> Response:
        """Check if application is ready to serve requests."""
        checks: dict[str, dict[str, Any]] = {}
        overall_healthy = True

        # Check PostgreSQL
        postgres_status = self._check_postgres()
        checks['postgres'] = postgres_status
        if postgres_status['status'] != 'healthy':
            overall_healthy = False

        # Check MongoDB
        mongodb_status = self._check_mongodb()
        checks['mongodb'] = mongodb_status
        if mongodb_status['status'] != 'healthy':
            overall_healthy = False

        # Check Redis/Cache
        cache_status = self._check_cache()
        checks['cache'] = cache_status
        if cache_status['status'] != 'healthy':
            overall_healthy = False

        response_status = (
            status.HTTP_200_OK if overall_healthy
            else status.HTTP_503_SERVICE_UNAVAILABLE
        )

        return Response(
            {
                'status': 'healthy' if overall_healthy else 'unhealthy',
                'timestamp': time.time(),
                'checks': checks,
            },
            status=response_status,
        )

    def _check_postgres(self) -> dict[str, Any]:
        """Check PostgreSQL connection."""
        try:
            start = time.perf_counter()
            with connection.cursor() as cursor:
                cursor.execute('SELECT 1')
                cursor.fetchone()
            latency_ms = (time.perf_counter() - start) * 1000

            return {
                'status': 'healthy',
                'latency_ms': round(latency_ms, 2),
            }
        except Exception as e:
            logger.error(f"PostgreSQL health check failed: {e}")
            return {
                'status': 'unhealthy',
                'error': str(e),
            }

    def _check_mongodb(self) -> dict[str, Any]:
        """Check MongoDB connection."""
        try:
            return MongoDBManager.health_check()
        except Exception as e:
            logger.error(f"MongoDB health check failed: {e}")
            return {
                'status': 'unhealthy',
                'error': str(e),
            }

    def _check_cache(self) -> dict[str, Any]:
        """Check cache (Redis) connection."""
        try:
            start = time.perf_counter()
            cache_key = '_health_check_'
            cache.set(cache_key, 'ok', timeout=10)
            value = cache.get(cache_key)
            cache.delete(cache_key)
            latency_ms = (time.perf_counter() - start) * 1000

            if value == 'ok':
                return {
                    'status': 'healthy',
                    'latency_ms': round(latency_ms, 2),
                }
            return {
                'status': 'unhealthy',
                'error': 'Cache read/write failed',
            }
        except Exception as e:
            logger.error(f"Cache health check failed: {e}")
            return {
                'status': 'unhealthy',
                'error': str(e),
            }


class LivenessCheckView(APIView):
    """
    Liveness check endpoint.

    Returns a simple response indicating the application process is alive.
    This endpoint does NOT check dependencies - use ReadinessCheckView for that.
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request) -> Response:
        """Return liveness status."""
        return Response(
            {
                'status': 'alive',
                'timestamp': time.time(),
            },
            status=status.HTTP_200_OK,
        )


class SystemInfoView(APIView):
    """
    System information endpoint.

    Returns non-sensitive system information for debugging.
    Only available in non-production environments.
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request) -> Response:
        """Return system information."""
        # Only expose in development/staging
        if not settings.DEBUG:
            return Response(
                {'error': 'Not available in production'},
                status=status.HTTP_403_FORBIDDEN,
            )

        import django
        import sys

        return Response(
            {
                'python_version': sys.version,
                'django_version': django.__version__,
                'debug_mode': settings.DEBUG,
                'timezone': settings.TIME_ZONE,
            },
            status=status.HTTP_200_OK,
        )
