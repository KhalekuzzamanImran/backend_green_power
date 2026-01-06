"""
Solar Data Service for storing and retrieving solar/inverter data from MongoDB.

Handles storage of data from TCP server in multiple collections:
- solar_data: Permanent storage
- today_solar_data: TTL 24 hours
- current_month_solar_data: TTL 30 days
"""

import logging
from datetime import datetime
from typing import Any

import pymongo

from apps.core.mongodb import MongoDBManager
from apps.core.schemas import validate_solar_data_input

logger = logging.getLogger('apps.core.services.solar_data')

# Collection names
COLLECTION_SOLAR_DATA = 'solar_data'
COLLECTION_TODAY_DATA = 'today_solar_data'
COLLECTION_MONTH_DATA = 'current_month_solar_data'


class SolarDataService:
    """
    Service for managing solar/inverter data in MongoDB.

    Provides methods for storing and querying solar data from TCP server.
    Data is stored in three collections with different retention policies.
    """

    @classmethod
    def get_collection(cls, collection_name: str = COLLECTION_SOLAR_DATA):
        """Get a solar data collection."""
        db = MongoDBManager.get_database()
        return db[collection_name]

    @classmethod
    async def get_collection_async(cls, collection_name: str = COLLECTION_SOLAR_DATA):
        """Get a solar data collection (async)."""
        db = await MongoDBManager.get_database_async()
        return db[collection_name]

    @classmethod
    def store_solar_data(
        cls,
        client_id: str,
        current: list[float],
        power: list[float],
        energy_consumption: list[float],
        metadata: dict[str, Any] | None = None,
        validate: bool = True,
    ) -> str | None:
        """
        Store solar data in all MongoDB collections with optional Pydantic validation.

        Args:
            client_id: The client identifier (IP:port).
            current: Current readings list.
            power: Power readings list.
            energy_consumption: Energy consumption readings list.
            metadata: Additional metadata to store.
            validate: Whether to validate data with Pydantic (default: True).

        Returns:
            str: The inserted document ID from solar_data collection, or None if failed.
        """
        try:
            now = datetime.utcnow()

            if validate:
                is_valid, validation_result = validate_solar_data_input(
                    client_id=client_id,
                    current=current,
                    power=power,
                    energy_consumption=energy_consumption,
                    metadata=metadata,
                )

                if not is_valid:
                    logger.error(
                        f"Solar data validation failed",
                        extra={
                            'client_id': client_id,
                            'error': validation_result,
                        }
                    )
                    return None

                document = {
                    **validation_result,
                    'timestamp': now,
                }
            else:
                document = {
                    'client_id': client_id,
                    'current': current,
                    'power': power,
                    'energy_consumption': energy_consumption,
                    'metadata': metadata or {},
                    'timestamp': now,
                }

            # Insert into all three collections
            main_collection = cls.get_collection(COLLECTION_SOLAR_DATA)
            today_collection = cls.get_collection(COLLECTION_TODAY_DATA)
            month_collection = cls.get_collection(COLLECTION_MONTH_DATA)

            # Insert into main collection
            result = main_collection.insert_one(document.copy())
            document_id = str(result.inserted_id)

            # Insert into TTL collections (copies)
            today_collection.insert_one(document.copy())
            month_collection.insert_one(document.copy())

            logger.info(
                f"Solar data stored in all MongoDB collections",
                extra={
                    'document_id': document_id,
                    'client_id': client_id,
                    'validated': validate,
                }
            )

            return document_id

        except Exception as e:
            logger.error(
                f"Failed to store solar data in MongoDB",
                extra={
                    'client_id': client_id,
                    'error': str(e),
                },
                exc_info=True,
            )
            return None

    @classmethod
    def get_latest(
        cls,
        client_id: str | None = None,
        limit: int = 10,
        collection_name: str = COLLECTION_SOLAR_DATA,
    ) -> list[dict[str, Any]]:
        """
        Get the latest solar data entries.

        Args:
            client_id: Optional client ID filter.
            limit: Maximum number of entries to return.
            collection_name: Which collection to query.

        Returns:
            list: List of solar data documents.
        """
        try:
            collection = cls.get_collection(collection_name)

            query: dict[str, Any] = {}
            if client_id:
                query['client_id'] = client_id

            cursor = collection.find(query).sort('timestamp', -1).limit(limit)

            results = []
            for doc in cursor:
                doc['_id'] = str(doc['_id'])
                if doc.get('timestamp'):
                    doc['timestamp'] = doc['timestamp'].isoformat()
                results.append(doc)

            return results

        except Exception as e:
            logger.error(
                f"Failed to get latest solar data",
                extra={'client_id': client_id, 'error': str(e)},
                exc_info=True,
            )
            return []

    @classmethod
    def get_by_time_range(
        cls,
        client_id: str | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        limit: int = 100,
        collection_name: str = COLLECTION_SOLAR_DATA,
    ) -> list[dict[str, Any]]:
        """
        Get solar data entries within a time range.

        Args:
            client_id: Optional client ID filter.
            start_time: Start of time range.
            end_time: End of time range.
            limit: Maximum number of entries to return.
            collection_name: Which collection to query.

        Returns:
            list: List of solar data documents.
        """
        try:
            collection = cls.get_collection(collection_name)

            query: dict[str, Any] = {}
            if client_id:
                query['client_id'] = client_id

            if start_time or end_time:
                query['timestamp'] = {}
                if start_time:
                    query['timestamp']['$gte'] = start_time
                if end_time:
                    query['timestamp']['$lte'] = end_time

            cursor = collection.find(query).sort('timestamp', -1).limit(limit)

            results = []
            for doc in cursor:
                doc['_id'] = str(doc['_id'])
                if doc.get('timestamp'):
                    doc['timestamp'] = doc['timestamp'].isoformat()
                results.append(doc)

            return results

        except Exception as e:
            logger.error(
                f"Failed to get solar data by time range",
                extra={'client_id': client_id, 'error': str(e)},
                exc_info=True,
            )
            return []

    @classmethod
    def get_today_data(
        cls,
        client_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Get today's solar data (from TTL collection)."""
        return cls.get_latest(
            client_id=client_id,
            limit=limit,
            collection_name=COLLECTION_TODAY_DATA,
        )

    @classmethod
    def get_month_data(
        cls,
        client_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Get current month's solar data (from TTL collection)."""
        return cls.get_latest(
            client_id=client_id,
            limit=limit,
            collection_name=COLLECTION_MONTH_DATA,
        )

    @classmethod
    def get_stats(cls, collection_name: str = COLLECTION_SOLAR_DATA) -> dict[str, Any]:
        """Get statistics about a solar data collection."""
        try:
            collection = cls.get_collection(collection_name)

            total_count = collection.count_documents({})

            # Get clients with counts
            pipeline = [
                {'$group': {'_id': '$client_id', 'count': {'$sum': 1}}},
                {'$sort': {'count': -1}},
                {'$project': {'client_id': '$_id', 'count': 1, '_id': 0}},
            ]
            clients = list(collection.aggregate(pipeline))

            # Get time range
            oldest = collection.find_one({}, sort=[('timestamp', 1)])
            newest = collection.find_one({}, sort=[('timestamp', -1)])

            return {
                'collection': collection_name,
                'total_documents': total_count,
                'clients_count': len(clients),
                'oldest_entry': oldest['timestamp'].isoformat() if oldest else None,
                'newest_entry': newest['timestamp'].isoformat() if newest else None,
                'clients': clients,
            }

        except Exception as e:
            logger.error(
                f"Failed to get solar data stats",
                extra={'collection': collection_name, 'error': str(e)},
                exc_info=True,
            )
            return {'error': str(e)}

    @classmethod
    def get_all_stats(cls) -> dict[str, Any]:
        """Get statistics for all solar data collections."""
        return {
            'solar_data': cls.get_stats(COLLECTION_SOLAR_DATA),
            'today_solar_data': cls.get_stats(COLLECTION_TODAY_DATA),
            'current_month_solar_data': cls.get_stats(COLLECTION_MONTH_DATA),
        }

    @classmethod
    def ensure_indexes(cls) -> None:
        """Create indexes for optimal query performance."""
        try:
            # Main collection indexes
            main_collection = cls.get_collection(COLLECTION_SOLAR_DATA)
            main_collection.create_index('client_id')
            main_collection.create_index('timestamp')
            main_collection.create_index([
                ('timestamp', pymongo.DESCENDING),
                ('client_id', pymongo.ASCENDING)
            ])

            # Today collection with TTL (24 hours)
            today_collection = cls.get_collection(COLLECTION_TODAY_DATA)
            today_collection.create_index('client_id')
            try:
                today_collection.create_index(
                    'timestamp',
                    expireAfterSeconds=86400  # 24 hours
                )
            except pymongo.errors.OperationFailure:
                # Index may already exist with different options
                logger.warning("TTL index for today_solar_data may already exist")

            # Month collection with TTL (30 days)
            month_collection = cls.get_collection(COLLECTION_MONTH_DATA)
            month_collection.create_index('client_id')
            try:
                month_collection.create_index(
                    'timestamp',
                    expireAfterSeconds=2592000  # 30 days
                )
            except pymongo.errors.OperationFailure:
                logger.warning("TTL index for current_month_solar_data may already exist")

            logger.info("MongoDB indexes created for solar_data collections")

        except Exception as e:
            logger.error(
                f"Failed to create indexes for solar_data",
                extra={'error': str(e)},
                exc_info=True,
            )
