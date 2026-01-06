"""
MongoDB Connection Manager.

This module provides a robust, thread-safe MongoDB connection manager
with connection pooling, automatic reconnection, and health checking.
"""

import logging
from functools import lru_cache
from typing import Any

from django.conf import settings
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import MongoClient
from pymongo.errors import ConnectionFailure, ServerSelectionTimeoutError

logger = logging.getLogger(__name__)


class MongoDBConnectionError(Exception):
    """Custom exception for MongoDB connection errors."""
    pass


class MongoDBManager:
    """
    Thread-safe MongoDB connection manager with connection pooling.

    Provides both synchronous (PyMongo) and asynchronous (Motor) clients
    for different use cases.
    """

    _sync_client: MongoClient | None = None
    _async_client: AsyncIOMotorClient | None = None

    @classmethod
    def get_connection_options(cls) -> dict[str, Any]:
        """Build MongoDB connection options from settings."""
        mongo_settings = settings.MONGODB_SETTINGS

        options = {
            'maxPoolSize': mongo_settings.get('MAX_POOL_SIZE', 100),
            'minPoolSize': mongo_settings.get('MIN_POOL_SIZE', 10),
            'maxIdleTimeMS': mongo_settings.get('MAX_IDLE_TIME_MS', 30000),
            'connectTimeoutMS': mongo_settings.get('CONNECT_TIMEOUT_MS', 10000),
            'serverSelectionTimeoutMS': mongo_settings.get('SERVER_SELECTION_TIMEOUT_MS', 30000),
            'retryWrites': True,
            'retryReads': True,
        }

        return options

    @classmethod
    def get_sync_client(cls) -> MongoClient:
        """
        Get or create a synchronous MongoDB client.

        Returns:
            MongoClient: A connected MongoDB client instance.

        Raises:
            MongoDBConnectionError: If connection cannot be established.
        """
        if cls._sync_client is None:
            try:
                options = cls.get_connection_options()
                cls._sync_client = MongoClient(
                    settings.MONGODB_URI,
                    **options
                )
                # Verify connection
                cls._sync_client.admin.command('ping')
                logger.info("MongoDB sync client connected successfully")
            except (ConnectionFailure, ServerSelectionTimeoutError) as e:
                logger.error(f"Failed to connect to MongoDB: {e}")
                raise MongoDBConnectionError(f"Cannot connect to MongoDB: {e}")

        return cls._sync_client

    @classmethod
    def get_async_client(cls) -> AsyncIOMotorClient:
        """
        Get or create an asynchronous MongoDB client (Motor).

        Returns:
            AsyncIOMotorClient: An async MongoDB client instance.
        """
        if cls._async_client is None:
            options = cls.get_connection_options()
            cls._async_client = AsyncIOMotorClient(
                settings.MONGODB_URI,
                **options
            )
            logger.info("MongoDB async client created")

        return cls._async_client

    @classmethod
    def get_database(cls, async_mode: bool = False):
        """
        Get the default database.

        Args:
            async_mode: If True, returns async database, otherwise sync.

        Returns:
            Database instance.
        """
        db_name = settings.MONGODB_SETTINGS.get('DB_NAME', 'green_power_nosql')

        if async_mode:
            return cls.get_async_client()[db_name]
        return cls.get_sync_client()[db_name]

    @classmethod
    def get_collection(cls, collection_name: str, async_mode: bool = False):
        """
        Get a collection from the default database.

        Args:
            collection_name: Name of the collection.
            async_mode: If True, returns async collection, otherwise sync.

        Returns:
            Collection instance.
        """
        db = cls.get_database(async_mode=async_mode)
        return db[collection_name]

    @classmethod
    def health_check(cls) -> dict[str, Any]:
        """
        Perform a health check on the MongoDB connection.

        Returns:
            dict: Health check status with details.
        """
        try:
            client = cls.get_sync_client()
            result = client.admin.command('ping')
            server_info = client.server_info()

            return {
                'status': 'healthy',
                'ping': result.get('ok', 0) == 1,
                'version': server_info.get('version', 'unknown'),
                'connection_pool': {
                    'max_pool_size': settings.MONGODB_SETTINGS.get('MAX_POOL_SIZE', 100),
                    'min_pool_size': settings.MONGODB_SETTINGS.get('MIN_POOL_SIZE', 10),
                },
            }
        except Exception as e:
            logger.error(f"MongoDB health check failed: {e}")
            return {
                'status': 'unhealthy',
                'error': str(e),
            }

    @classmethod
    def close_connections(cls) -> None:
        """Close all MongoDB connections."""
        if cls._sync_client:
            cls._sync_client.close()
            cls._sync_client = None
            logger.info("MongoDB sync client closed")

        if cls._async_client:
            cls._async_client.close()
            cls._async_client = None
            logger.info("MongoDB async client closed")


# Convenience functions
@lru_cache(maxsize=1)
def get_mongodb():
    """Get the default MongoDB database (cached)."""
    return MongoDBManager.get_database()


def get_collection(name: str):
    """Get a MongoDB collection by name."""
    return MongoDBManager.get_collection(name)


def get_async_collection(name: str):
    """Get an async MongoDB collection by name."""
    return MongoDBManager.get_collection(name, async_mode=True)
