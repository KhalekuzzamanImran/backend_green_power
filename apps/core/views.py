"""
Core views for Green Power Backend.

Provides health check, system status, and grid data endpoints.
"""

import logging
import time
from datetime import datetime
from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from django.conf import settings
from django.core.cache import cache
from django.db import connection
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .mongodb import MongoDBManager
from .services.grid_data import GridDataService
from .services.environment_data import EnvironmentDataService
from .services.generator_data import GeneratorDataService
from .services.solar_data import SolarDataService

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


# =============================================================================
# GRID DATA API VIEWS
# =============================================================================


class GridDataListView(APIView):
    """
    List grid data with filtering and pagination.

    Supports filtering by topic, time range, and pagination.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id='grid_data_list',
        summary='List grid data history',
        description='Retrieve grid data with optional filtering by topic and time range.',
        parameters=[
            OpenApiParameter(
                name='topic',
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                description='Filter by MQTT topic',
                required=False,
            ),
            OpenApiParameter(
                name='start_time',
                type=OpenApiTypes.DATETIME,
                location=OpenApiParameter.QUERY,
                description='Start of time range (ISO 8601 format)',
                required=False,
            ),
            OpenApiParameter(
                name='end_time',
                type=OpenApiTypes.DATETIME,
                location=OpenApiParameter.QUERY,
                description='End of time range (ISO 8601 format)',
                required=False,
            ),
            OpenApiParameter(
                name='limit',
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                description='Maximum number of results (default: 50, max: 500)',
                required=False,
            ),
            OpenApiParameter(
                name='offset',
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                description='Number of results to skip (for pagination)',
                required=False,
            ),
        ],
        responses={
            200: {
                'description': 'List of grid data entries',
                'content': {
                    'application/json': {
                        'example': {
                            'count': 100,
                            'limit': 50,
                            'offset': 0,
                            'results': [
                                {
                                    '_id': '507f1f77bcf86cd799439011',
                                    'topic': 'MQTT_DAY_DATA',
                                    'time_value': '20260106000000',
                                    'parsed_time': '2026-01-06T00:00:00Z',
                                    'data': {'id': '123', 'value': 42.5},
                                    'message_count': 1,
                                    'received_at': '2026-01-06T12:38:38.214Z',
                                }
                            ],
                        }
                    }
                },
            },
        },
        tags=['Grid Data'],
    )
    def get(self, request) -> Response:
        """List grid data with filtering."""
        # Parse query parameters
        topic = request.query_params.get('topic')
        start_time_str = request.query_params.get('start_time')
        end_time_str = request.query_params.get('end_time')
        limit = min(int(request.query_params.get('limit', 50)), 500)
        offset = int(request.query_params.get('offset', 0))

        # Parse datetime parameters
        start_time = None
        end_time = None

        if start_time_str:
            try:
                start_time = datetime.fromisoformat(start_time_str.replace('Z', '+00:00'))
            except ValueError:
                return Response(
                    {'error': 'Invalid start_time format. Use ISO 8601.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        if end_time_str:
            try:
                end_time = datetime.fromisoformat(end_time_str.replace('Z', '+00:00'))
            except ValueError:
                return Response(
                    {'error': 'Invalid end_time format. Use ISO 8601.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        try:
            collection = GridDataService.get_collection()

            # Build query
            query: dict[str, Any] = {}
            if topic:
                query['topic'] = topic
            if start_time or end_time:
                query['received_at'] = {}
                if start_time:
                    query['received_at']['$gte'] = start_time
                if end_time:
                    query['received_at']['$lte'] = end_time

            # Get total count
            total_count = collection.count_documents(query)

            # Get paginated results
            cursor = (
                collection.find(query)
                .sort('received_at', -1)
                .skip(offset)
                .limit(limit)
            )

            results = []
            for doc in cursor:
                doc['_id'] = str(doc['_id'])
                # Convert datetime objects to ISO strings
                if doc.get('parsed_time'):
                    doc['parsed_time'] = doc['parsed_time'].isoformat()
                if doc.get('received_at'):
                    doc['received_at'] = doc['received_at'].isoformat()
                results.append(doc)

            return Response(
                {
                    'count': total_count,
                    'limit': limit,
                    'offset': offset,
                    'results': results,
                },
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            logger.error(f"Failed to list grid data: {e}", exc_info=True)
            return Response(
                {'error': 'Failed to retrieve grid data'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class GridDataDetailView(APIView):
    """
    Retrieve a single grid data entry by ID.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id='grid_data_detail',
        summary='Get grid data by ID',
        description='Retrieve a single grid data entry by its MongoDB document ID.',
        parameters=[
            OpenApiParameter(
                name='id',
                type=OpenApiTypes.STR,
                location=OpenApiParameter.PATH,
                description='MongoDB document ID',
                required=True,
            ),
        ],
        responses={
            200: {
                'description': 'Grid data entry',
                'content': {
                    'application/json': {
                        'example': {
                            '_id': '507f1f77bcf86cd799439011',
                            'topic': 'MQTT_DAY_DATA',
                            'time_value': '20260106000000',
                            'parsed_time': '2026-01-06T00:00:00Z',
                            'data': {'id': '123', 'value': 42.5},
                            'message_count': 1,
                            'received_at': '2026-01-06T12:38:38.214Z',
                        }
                    }
                },
            },
            404: {'description': 'Grid data not found'},
        },
        tags=['Grid Data'],
    )
    def get(self, request, id: str) -> Response:
        """Get a single grid data entry."""
        try:
            object_id = ObjectId(id)
        except InvalidId:
            return Response(
                {'error': 'Invalid document ID format'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            collection = GridDataService.get_collection()
            doc = collection.find_one({'_id': object_id})

            if not doc:
                return Response(
                    {'error': 'Grid data not found'},
                    status=status.HTTP_404_NOT_FOUND,
                )

            doc['_id'] = str(doc['_id'])
            if doc.get('parsed_time'):
                doc['parsed_time'] = doc['parsed_time'].isoformat()
            if doc.get('received_at'):
                doc['received_at'] = doc['received_at'].isoformat()

            return Response(doc, status=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f"Failed to get grid data: {e}", exc_info=True)
            return Response(
                {'error': 'Failed to retrieve grid data'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class GridDataLatestView(APIView):
    """
    Get the latest grid data entries, optionally filtered by topic.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id='grid_data_latest',
        summary='Get latest grid data',
        description='Retrieve the most recent grid data entries, optionally filtered by topic.',
        parameters=[
            OpenApiParameter(
                name='topic',
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                description='Filter by MQTT topic',
                required=False,
            ),
            OpenApiParameter(
                name='limit',
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                description='Number of entries to return (default: 10, max: 100)',
                required=False,
            ),
        ],
        responses={
            200: {
                'description': 'Latest grid data entries',
                'content': {
                    'application/json': {
                        'example': {
                            'results': [
                                {
                                    '_id': '507f1f77bcf86cd799439011',
                                    'topic': 'MQTT_DAY_DATA',
                                    'time_value': '20260106000000',
                                    'data': {'id': '123', 'value': 42.5},
                                    'received_at': '2026-01-06T12:38:38.214Z',
                                }
                            ]
                        }
                    }
                },
            },
        },
        tags=['Grid Data'],
    )
    def get(self, request) -> Response:
        """Get latest grid data entries."""
        topic = request.query_params.get('topic')
        limit = min(int(request.query_params.get('limit', 10)), 100)

        try:
            collection = GridDataService.get_collection()

            query: dict[str, Any] = {}
            if topic:
                query['topic'] = topic

            cursor = collection.find(query).sort('received_at', -1).limit(limit)

            results = []
            for doc in cursor:
                doc['_id'] = str(doc['_id'])
                if doc.get('parsed_time'):
                    doc['parsed_time'] = doc['parsed_time'].isoformat()
                if doc.get('received_at'):
                    doc['received_at'] = doc['received_at'].isoformat()
                results.append(doc)

            return Response({'results': results}, status=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f"Failed to get latest grid data: {e}", exc_info=True)
            return Response(
                {'error': 'Failed to retrieve grid data'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class GridDataTopicsView(APIView):
    """
    Get list of all available topics with counts.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id='grid_data_topics',
        summary='List available topics',
        description='Get a list of all MQTT topics with document counts.',
        responses={
            200: {
                'description': 'List of topics with counts',
                'content': {
                    'application/json': {
                        'example': {
                            'topics': [
                                {'topic': 'MQTT_DAY_DATA', 'count': 150},
                                {'topic': 'MQTT_ENY_FRZ', 'count': 75},
                            ]
                        }
                    }
                },
            },
        },
        tags=['Grid Data'],
    )
    def get(self, request) -> Response:
        """Get list of topics."""
        try:
            collection = GridDataService.get_collection()

            # Aggregate to get unique topics with counts
            pipeline = [
                {'$group': {'_id': '$topic', 'count': {'$sum': 1}}},
                {'$sort': {'count': -1}},
                {'$project': {'topic': '$_id', 'count': 1, '_id': 0}},
            ]

            results = list(collection.aggregate(pipeline))

            return Response({'topics': results}, status=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f"Failed to get topics: {e}", exc_info=True)
            return Response(
                {'error': 'Failed to retrieve topics'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class GridDataStatsView(APIView):
    """
    Get statistics about grid data collection.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id='grid_data_stats',
        summary='Get grid data statistics',
        description='Get overall statistics about the grid data collection.',
        responses={
            200: {
                'description': 'Grid data statistics',
                'content': {
                    'application/json': {
                        'example': {
                            'total_documents': 1000,
                            'topics_count': 5,
                            'oldest_entry': '2026-01-01T00:00:00Z',
                            'newest_entry': '2026-01-06T12:38:38Z',
                            'topics': [
                                {'topic': 'MQTT_DAY_DATA', 'count': 500},
                                {'topic': 'MQTT_ENY_FRZ', 'count': 300},
                            ],
                        }
                    }
                },
            },
        },
        tags=['Grid Data'],
    )
    def get(self, request) -> Response:
        """Get grid data statistics."""
        try:
            collection = GridDataService.get_collection()

            # Total documents
            total_count = collection.count_documents({})

            # Get topics with counts
            topics_pipeline = [
                {'$group': {'_id': '$topic', 'count': {'$sum': 1}}},
                {'$sort': {'count': -1}},
                {'$project': {'topic': '$_id', 'count': 1, '_id': 0}},
            ]
            topics = list(collection.aggregate(topics_pipeline))

            # Get time range
            oldest = collection.find_one({}, sort=[('received_at', 1)])
            newest = collection.find_one({}, sort=[('received_at', -1)])

            stats = {
                'total_documents': total_count,
                'topics_count': len(topics),
                'oldest_entry': oldest['received_at'].isoformat() if oldest else None,
                'newest_entry': newest['received_at'].isoformat() if newest else None,
                'topics': topics,
            }

            return Response(stats, status=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f"Failed to get stats: {e}", exc_info=True)
            return Response(
                {'error': 'Failed to retrieve statistics'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class GridDataByTopicView(APIView):
    """
    Get grid data filtered by a specific topic.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id='grid_data_by_topic',
        summary='Get grid data by topic',
        description='Retrieve grid data for a specific MQTT topic.',
        parameters=[
            OpenApiParameter(
                name='topic',
                type=OpenApiTypes.STR,
                location=OpenApiParameter.PATH,
                description='MQTT topic name (e.g., MQTT_RT_DATA)',
                required=True,
            ),
            OpenApiParameter(
                name='limit',
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                description='Maximum number of results (default: 50, max: 500)',
                required=False,
            ),
            OpenApiParameter(
                name='offset',
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                description='Number of results to skip (for pagination)',
                required=False,
            ),
        ],
        responses={200: {'description': 'Grid data entries for the topic'}},
        tags=['Grid Data'],
    )
    def get(self, request, topic: str) -> Response:
        """Get grid data by topic."""
        limit = min(int(request.query_params.get('limit', 50)), 500)
        offset = int(request.query_params.get('offset', 0))

        try:
            collection = GridDataService.get_collection()

            query = {'topic': topic}
            total_count = collection.count_documents(query)

            cursor = (
                collection.find(query)
                .sort('received_at', -1)
                .skip(offset)
                .limit(limit)
            )

            results = []
            for doc in cursor:
                doc['_id'] = str(doc['_id'])
                if doc.get('parsed_time'):
                    doc['parsed_time'] = doc['parsed_time'].isoformat()
                if doc.get('received_at'):
                    doc['received_at'] = doc['received_at'].isoformat()
                results.append(doc)

            return Response(
                {
                    'topic': topic,
                    'count': total_count,
                    'limit': limit,
                    'offset': offset,
                    'results': results,
                },
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            logger.error(f"Failed to get grid data by topic: {e}", exc_info=True)
            return Response(
                {'error': 'Failed to retrieve grid data'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


# =============================================================================
# ENVIRONMENT DATA API VIEWS
# =============================================================================


class EnvironmentDataListView(APIView):
    """
    List environment data with filtering and pagination.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id='environment_data_list',
        summary='List environment data',
        description='Retrieve environment sensor data with optional filtering.',
        parameters=[
            OpenApiParameter(
                name='topic',
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                description='Filter by MQTT topic',
                required=False,
            ),
            OpenApiParameter(
                name='limit',
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                description='Maximum number of results (default: 50, max: 500)',
                required=False,
            ),
            OpenApiParameter(
                name='offset',
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                description='Number of results to skip',
                required=False,
            ),
        ],
        responses={200: {'description': 'List of environment data entries'}},
        tags=['Environment Data'],
    )
    def get(self, request) -> Response:
        """List environment data."""
        topic = request.query_params.get('topic')
        limit = min(int(request.query_params.get('limit', 50)), 500)
        offset = int(request.query_params.get('offset', 0))

        try:
            collection = EnvironmentDataService.get_collection()

            query: dict[str, Any] = {}
            if topic:
                query['topic'] = topic

            total_count = collection.count_documents(query)

            cursor = (
                collection.find(query)
                .sort('received_at', -1)
                .skip(offset)
                .limit(limit)
            )

            results = []
            for doc in cursor:
                doc['_id'] = str(doc['_id'])
                if doc.get('timestamp'):
                    doc['timestamp'] = doc['timestamp'].isoformat()
                if doc.get('received_at'):
                    doc['received_at'] = doc['received_at'].isoformat()
                results.append(doc)

            return Response(
                {
                    'count': total_count,
                    'limit': limit,
                    'offset': offset,
                    'results': results,
                },
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            logger.error(f"Failed to list environment data: {e}", exc_info=True)
            return Response(
                {'error': 'Failed to retrieve environment data'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class EnvironmentDataLatestView(APIView):
    """
    Get the latest environment data entries.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id='environment_data_latest',
        summary='Get latest environment data',
        description='Retrieve the most recent environment sensor data.',
        parameters=[
            OpenApiParameter(
                name='limit',
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                description='Number of entries (default: 10, max: 100)',
                required=False,
            ),
        ],
        responses={200: {'description': 'Latest environment data entries'}},
        tags=['Environment Data'],
    )
    def get(self, request) -> Response:
        """Get latest environment data."""
        limit = min(int(request.query_params.get('limit', 10)), 100)

        try:
            results = EnvironmentDataService.get_latest(limit=limit)
            return Response({'results': results}, status=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f"Failed to get latest environment data: {e}", exc_info=True)
            return Response(
                {'error': 'Failed to retrieve environment data'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class EnvironmentDataStatsView(APIView):
    """
    Get statistics about environment data collection.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id='environment_data_stats',
        summary='Get environment data statistics',
        description='Get overall statistics about the environment data collection.',
        responses={200: {'description': 'Environment data statistics'}},
        tags=['Environment Data'],
    )
    def get(self, request) -> Response:
        """Get environment data statistics."""
        try:
            stats = EnvironmentDataService.get_stats()
            return Response(stats, status=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f"Failed to get environment stats: {e}", exc_info=True)
            return Response(
                {'error': 'Failed to retrieve statistics'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


# =============================================================================
# GENERATOR DATA API VIEWS
# =============================================================================


class GeneratorDataListView(APIView):
    """
    List generator data with filtering and pagination.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id='generator_data_list',
        summary='List generator data',
        description='Retrieve generator/energy meter data with optional filtering.',
        parameters=[
            OpenApiParameter(
                name='topic',
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                description='Filter by MQTT topic',
                required=False,
            ),
            OpenApiParameter(
                name='limit',
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                description='Maximum number of results (default: 50, max: 500)',
                required=False,
            ),
            OpenApiParameter(
                name='offset',
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                description='Number of results to skip',
                required=False,
            ),
        ],
        responses={200: {'description': 'List of generator data entries'}},
        tags=['Generator Data'],
    )
    def get(self, request) -> Response:
        """List generator data."""
        topic = request.query_params.get('topic')
        limit = min(int(request.query_params.get('limit', 50)), 500)
        offset = int(request.query_params.get('offset', 0))

        try:
            collection = GeneratorDataService.get_collection()

            query: dict[str, Any] = {}
            if topic:
                query['topic'] = topic

            total_count = collection.count_documents(query)

            cursor = (
                collection.find(query)
                .sort('received_at', -1)
                .skip(offset)
                .limit(limit)
            )

            results = []
            for doc in cursor:
                doc['_id'] = str(doc['_id'])
                if doc.get('timestamp'):
                    doc['timestamp'] = doc['timestamp'].isoformat()
                if doc.get('received_at'):
                    doc['received_at'] = doc['received_at'].isoformat()
                results.append(doc)

            return Response(
                {
                    'count': total_count,
                    'limit': limit,
                    'offset': offset,
                    'results': results,
                },
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            logger.error(f"Failed to list generator data: {e}", exc_info=True)
            return Response(
                {'error': 'Failed to retrieve generator data'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class GeneratorDataLatestView(APIView):
    """
    Get the latest generator data entries.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id='generator_data_latest',
        summary='Get latest generator data',
        description='Retrieve the most recent generator/energy meter data.',
        parameters=[
            OpenApiParameter(
                name='limit',
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                description='Number of entries (default: 10, max: 100)',
                required=False,
            ),
        ],
        responses={200: {'description': 'Latest generator data entries'}},
        tags=['Generator Data'],
    )
    def get(self, request) -> Response:
        """Get latest generator data."""
        limit = min(int(request.query_params.get('limit', 10)), 100)

        try:
            results = GeneratorDataService.get_latest(limit=limit)
            return Response({'results': results}, status=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f"Failed to get latest generator data: {e}", exc_info=True)
            return Response(
                {'error': 'Failed to retrieve generator data'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class GeneratorDataStatsView(APIView):
    """
    Get statistics about generator data collection.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id='generator_data_stats',
        summary='Get generator data statistics',
        description='Get overall statistics about the generator data collection.',
        responses={200: {'description': 'Generator data statistics'}},
        tags=['Generator Data'],
    )
    def get(self, request) -> Response:
        """Get generator data statistics."""
        try:
            stats = GeneratorDataService.get_stats()
            return Response(stats, status=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f"Failed to get generator stats: {e}", exc_info=True)
            return Response(
                {'error': 'Failed to retrieve statistics'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


# =============================================================================
# SOLAR DATA ENDPOINTS (TCP Server Data)
# =============================================================================


class SolarDataListView(APIView):
    """
    List solar data with filtering and pagination.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id='solar_data_list',
        summary='List solar data',
        description='Retrieve solar/inverter data with optional filtering.',
        parameters=[
            OpenApiParameter(
                name='client_id',
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                description='Filter by client ID (IP:port)',
                required=False,
            ),
            OpenApiParameter(
                name='collection',
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                description='Collection to query: solar_data, today_solar_data, or current_month_solar_data',
                required=False,
            ),
            OpenApiParameter(
                name='limit',
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                description='Maximum number of results (default: 50, max: 500)',
                required=False,
            ),
        ],
        responses={200: {'description': 'List of solar data entries'}},
        tags=['Solar Data'],
    )
    def get(self, request) -> Response:
        """List solar data."""
        client_id = request.query_params.get('client_id')
        collection = request.query_params.get('collection', 'solar_data')
        limit = min(int(request.query_params.get('limit', 50)), 500)

        # Validate collection name
        valid_collections = ['solar_data', 'today_solar_data', 'current_month_solar_data']
        if collection not in valid_collections:
            return Response(
                {'error': f'Invalid collection. Must be one of: {valid_collections}'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            results = SolarDataService.get_latest(
                client_id=client_id,
                limit=limit,
                collection_name=collection,
            )

            return Response(
                {
                    'count': len(results),
                    'collection': collection,
                    'results': results,
                },
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            logger.error(f"Failed to list solar data: {e}", exc_info=True)
            return Response(
                {'error': 'Failed to retrieve solar data'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class SolarDataLatestView(APIView):
    """
    Get the latest solar data entries.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id='solar_data_latest',
        summary='Get latest solar data',
        description='Retrieve the most recent solar/inverter data.',
        parameters=[
            OpenApiParameter(
                name='client_id',
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                description='Filter by client ID (IP:port)',
                required=False,
            ),
            OpenApiParameter(
                name='limit',
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                description='Number of entries (default: 10, max: 100)',
                required=False,
            ),
        ],
        responses={200: {'description': 'Latest solar data entries'}},
        tags=['Solar Data'],
    )
    def get(self, request) -> Response:
        """Get latest solar data."""
        client_id = request.query_params.get('client_id')
        limit = min(int(request.query_params.get('limit', 10)), 100)

        try:
            results = SolarDataService.get_latest(
                client_id=client_id,
                limit=limit,
            )
            return Response({'results': results}, status=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f"Failed to get latest solar data: {e}", exc_info=True)
            return Response(
                {'error': 'Failed to retrieve solar data'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class SolarDataTodayView(APIView):
    """
    Get today's solar data (from TTL collection).
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id='solar_data_today',
        summary='Get today solar data',
        description='Retrieve solar data from the last 24 hours (TTL collection).',
        parameters=[
            OpenApiParameter(
                name='client_id',
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                description='Filter by client ID (IP:port)',
                required=False,
            ),
            OpenApiParameter(
                name='limit',
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                description='Number of entries (default: 100, max: 500)',
                required=False,
            ),
        ],
        responses={200: {'description': 'Today solar data entries'}},
        tags=['Solar Data'],
    )
    def get(self, request) -> Response:
        """Get today's solar data."""
        client_id = request.query_params.get('client_id')
        limit = min(int(request.query_params.get('limit', 100)), 500)

        try:
            results = SolarDataService.get_today_data(
                client_id=client_id,
                limit=limit,
            )
            return Response(
                {
                    'count': len(results),
                    'collection': 'today_solar_data',
                    'results': results,
                },
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            logger.error(f"Failed to get today's solar data: {e}", exc_info=True)
            return Response(
                {'error': 'Failed to retrieve solar data'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class SolarDataMonthView(APIView):
    """
    Get current month's solar data (from TTL collection).
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id='solar_data_month',
        summary='Get current month solar data',
        description='Retrieve solar data from the last 30 days (TTL collection).',
        parameters=[
            OpenApiParameter(
                name='client_id',
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                description='Filter by client ID (IP:port)',
                required=False,
            ),
            OpenApiParameter(
                name='limit',
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                description='Number of entries (default: 100, max: 500)',
                required=False,
            ),
        ],
        responses={200: {'description': 'Current month solar data entries'}},
        tags=['Solar Data'],
    )
    def get(self, request) -> Response:
        """Get current month's solar data."""
        client_id = request.query_params.get('client_id')
        limit = min(int(request.query_params.get('limit', 100)), 500)

        try:
            results = SolarDataService.get_month_data(
                client_id=client_id,
                limit=limit,
            )
            return Response(
                {
                    'count': len(results),
                    'collection': 'current_month_solar_data',
                    'results': results,
                },
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            logger.error(f"Failed to get month's solar data: {e}", exc_info=True)
            return Response(
                {'error': 'Failed to retrieve solar data'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class SolarDataStatsView(APIView):
    """
    Get statistics about solar data collections.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id='solar_data_stats',
        summary='Get solar data statistics',
        description='Get overall statistics about all solar data collections.',
        responses={200: {'description': 'Solar data statistics'}},
        tags=['Solar Data'],
    )
    def get(self, request) -> Response:
        """Get solar data statistics for all collections."""
        try:
            stats = SolarDataService.get_all_stats()
            return Response(stats, status=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f"Failed to get solar stats: {e}", exc_info=True)
            return Response(
                {'error': 'Failed to retrieve statistics'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
