"""
Generator Data Service for storing and retrieving generator/energy meter data from MongoDB.

Handles storage of generator data in the generator_data collection.
"""

import logging
from datetime import datetime
from typing import Any

from apps.core.mongodb import MongoDBManager
from apps.core.schemas import validate_generator_data_input

logger = logging.getLogger('apps.core.services.generator_data')

# Collection name
COLLECTION_NAME = 'generator_data'


class GeneratorDataService:
    """
    Service for managing generator data in MongoDB.

    Provides methods for storing and querying generator/energy meter data.
    """

    @classmethod
    def get_collection(cls):
        """Get the generator_data collection."""
        db = MongoDBManager.get_database()
        return db[COLLECTION_NAME]

    @classmethod
    async def get_collection_async(cls):
        """Get the generator_data collection (async)."""
        db = await MongoDBManager.get_database_async()
        return db[COLLECTION_NAME]

    @classmethod
    def store_generator_data(
        cls,
        topic: str,
        data: dict[str, Any],
        metadata: dict[str, Any] | None = None,
        validate: bool = True,
    ) -> str | None:
        """
        Store generator data in MongoDB with optional Pydantic validation.

        Args:
            topic: The MQTT topic (e.g., CCCL/PURBACHAL/ENM_01).
            data: The generator data (flat dict with timestamp).
            metadata: Additional metadata to store.
            validate: Whether to validate data with Pydantic (default: True).

        Returns:
            str: The inserted document ID, or None if failed.
        """
        try:
            if validate:
                is_valid, validation_result = validate_generator_data_input(
                    topic=topic,
                    data=data,
                    metadata=metadata,
                )

                if not is_valid:
                    logger.error(
                        f"Generator data validation failed",
                        extra={
                            'topic': topic,
                            'error': validation_result,
                        }
                    )
                    return None

                # Use validated data
                document = {
                    **validation_result,
                    'received_at': datetime.utcnow(),
                }
            else:
                # Store without validation
                timestamp_ms = data.get('timestamp', 0)
                document = {
                    'topic': topic,
                    'timestamp_ms': timestamp_ms,
                    'timestamp': datetime.fromtimestamp(timestamp_ms / 1000) if timestamp_ms else None,
                    'data': data,
                    'metadata': metadata or {},
                    'received_at': datetime.utcnow(),
                }

            collection = cls.get_collection()
            result = collection.insert_one(document)

            logger.info(
                f"Generator data stored in MongoDB",
                extra={
                    'document_id': str(result.inserted_id),
                    'topic': topic,
                    'validated': validate,
                }
            )

            return str(result.inserted_id)

        except Exception as e:
            logger.error(
                f"Failed to store generator data in MongoDB",
                extra={
                    'topic': topic,
                    'error': str(e),
                },
                exc_info=True,
            )
            return None

    @classmethod
    def get_latest(
        cls,
        topic: str | None = None,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """
        Get the latest generator data entries.

        Args:
            topic: Optional topic filter.
            limit: Maximum number of entries to return.

        Returns:
            list: List of generator data documents.
        """
        try:
            collection = cls.get_collection()

            query: dict[str, Any] = {}
            if topic:
                query['topic'] = topic

            cursor = collection.find(query).sort('received_at', -1).limit(limit)

            results = []
            for doc in cursor:
                doc['_id'] = str(doc['_id'])
                if doc.get('timestamp'):
                    doc['timestamp'] = doc['timestamp'].isoformat()
                if doc.get('received_at'):
                    doc['received_at'] = doc['received_at'].isoformat()
                results.append(doc)

            return results

        except Exception as e:
            logger.error(
                f"Failed to get latest generator data",
                extra={'topic': topic, 'error': str(e)},
                exc_info=True,
            )
            return []

    @classmethod
    def get_by_time_range(
        cls,
        topic: str | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """
        Get generator data entries within a time range.

        Args:
            topic: Optional topic filter.
            start_time: Start of time range.
            end_time: End of time range.
            limit: Maximum number of entries to return.

        Returns:
            list: List of generator data documents.
        """
        try:
            collection = cls.get_collection()

            query: dict[str, Any] = {}
            if topic:
                query['topic'] = topic

            if start_time or end_time:
                query['received_at'] = {}
                if start_time:
                    query['received_at']['$gte'] = start_time
                if end_time:
                    query['received_at']['$lte'] = end_time

            cursor = collection.find(query).sort('received_at', -1).limit(limit)

            results = []
            for doc in cursor:
                doc['_id'] = str(doc['_id'])
                if doc.get('timestamp'):
                    doc['timestamp'] = doc['timestamp'].isoformat()
                if doc.get('received_at'):
                    doc['received_at'] = doc['received_at'].isoformat()
                results.append(doc)

            return results

        except Exception as e:
            logger.error(
                f"Failed to get generator data by time range",
                extra={'topic': topic, 'error': str(e)},
                exc_info=True,
            )
            return []

    @classmethod
    def get_stats(cls) -> dict[str, Any]:
        """Get statistics about the generator data collection."""
        try:
            collection = cls.get_collection()

            total_count = collection.count_documents({})

            # Get topics with counts
            pipeline = [
                {'$group': {'_id': '$topic', 'count': {'$sum': 1}}},
                {'$sort': {'count': -1}},
                {'$project': {'topic': '$_id', 'count': 1, '_id': 0}},
            ]
            topics = list(collection.aggregate(pipeline))

            # Get time range
            oldest = collection.find_one({}, sort=[('received_at', 1)])
            newest = collection.find_one({}, sort=[('received_at', -1)])

            return {
                'total_documents': total_count,
                'topics_count': len(topics),
                'oldest_entry': oldest['received_at'].isoformat() if oldest else None,
                'newest_entry': newest['received_at'].isoformat() if newest else None,
                'topics': topics,
            }

        except Exception as e:
            logger.error(
                f"Failed to get generator data stats",
                extra={'error': str(e)},
                exc_info=True,
            )
            return {'error': str(e)}

    @classmethod
    def ensure_indexes(cls) -> None:
        """Create indexes for optimal query performance."""
        try:
            collection = cls.get_collection()

            collection.create_index('topic')
            collection.create_index('received_at')
            collection.create_index('timestamp')
            collection.create_index('timestamp_ms')
            collection.create_index([('topic', 1), ('received_at', -1)])

            logger.info("MongoDB indexes created for generator_data collection")

        except Exception as e:
            logger.error(
                f"Failed to create indexes for generator_data",
                extra={'error': str(e)},
                exc_info=True,
            )
