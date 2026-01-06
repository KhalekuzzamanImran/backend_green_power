"""
Grid Data Service for storing and retrieving MQTT data from MongoDB.

Handles storage of combined MQTT messages in the grid_data collection.
Uses Pydantic for data validation before storage.
"""

import logging
from datetime import datetime
from typing import Any

from apps.core.mongodb import MongoDBManager
from apps.core.schemas import validate_grid_data_input, GridDataOutput

logger = logging.getLogger('apps.core.services.grid_data')

# Collection name
COLLECTION_NAME = 'grid_data'


class GridDataService:
    """
    Service for managing grid data in MongoDB.

    Provides methods for storing combined MQTT messages and
    querying historical data.
    """

    @classmethod
    def get_collection(cls):
        """Get the grid_data collection."""
        db = MongoDBManager.get_database()
        return db[COLLECTION_NAME]

    @classmethod
    async def get_collection_async(cls):
        """Get the grid_data collection (async)."""
        db = await MongoDBManager.get_database_async()
        return db[COLLECTION_NAME]

    @classmethod
    def store_grid_data(
        cls,
        topic: str,
        time_value: str,
        data: dict[str, Any],
        message_count: int = 1,
        metadata: dict[str, Any] | None = None,
        validate: bool = True,
    ) -> str | None:
        """
        Store combined grid data in MongoDB with optional Pydantic validation.

        Args:
            topic: The MQTT topic.
            time_value: The time value from the MQTT message.
            data: The combined message data.
            message_count: Number of messages that were combined.
            metadata: Additional metadata to store.
            validate: Whether to validate data with Pydantic (default: True).

        Returns:
            str: The inserted document ID, or None if failed.
        """
        try:
            # Validate input if requested
            if validate:
                is_valid, validation_result = validate_grid_data_input(
                    topic=topic,
                    time_value=time_value,
                    data=data,
                    message_count=message_count,
                    metadata=metadata,
                )

                if not is_valid:
                    logger.error(
                        f"Grid data validation failed",
                        extra={
                            'topic': topic,
                            'time_value': time_value,
                            'error': validation_result,
                        }
                    )
                    return None

                # Use validated data
                topic = validation_result.topic
                time_value = validation_result.time_value
                data = validation_result.data
                message_count = validation_result.message_count
                metadata = validation_result.metadata

            collection = cls.get_collection()

            # Parse time_value to datetime if possible
            parsed_time = None
            if time_value and time_value != 'unknown':
                try:
                    parsed_time = datetime.strptime(time_value, '%Y%m%d%H%M%S')
                except ValueError:
                    pass

            document = {
                'topic': topic,
                'time_value': time_value,
                'parsed_time': parsed_time,
                'data': data,
                'message_count': message_count,
                'received_at': datetime.utcnow(),
                'metadata': metadata or {},
            }

            result = collection.insert_one(document)

            logger.info(
                f"Grid data stored in MongoDB",
                extra={
                    'document_id': str(result.inserted_id),
                    'topic': topic,
                    'time_value': time_value,
                    'field_count': len(data),
                    'validated': validate,
                }
            )

            return str(result.inserted_id)

        except Exception as e:
            logger.error(
                f"Failed to store grid data in MongoDB",
                extra={
                    'topic': topic,
                    'time_value': time_value,
                    'error': str(e),
                },
                exc_info=True,
            )
            return None

    @classmethod
    async def store_grid_data_async(
        cls,
        topic: str,
        time_value: str,
        data: dict[str, Any],
        message_count: int = 1,
        metadata: dict[str, Any] | None = None,
    ) -> str | None:
        """
        Store combined grid data in MongoDB (async version).

        Args:
            topic: The MQTT topic.
            time_value: The time value from the MQTT message.
            data: The combined message data.
            message_count: Number of messages that were combined.
            metadata: Additional metadata to store.

        Returns:
            str: The inserted document ID, or None if failed.
        """
        try:
            collection = await cls.get_collection_async()

            # Parse time_value to datetime if possible
            parsed_time = None
            if time_value and time_value != 'unknown':
                try:
                    parsed_time = datetime.strptime(time_value, '%Y%m%d%H%M%S')
                except ValueError:
                    pass

            document = {
                'topic': topic,
                'time_value': time_value,
                'parsed_time': parsed_time,
                'data': data,
                'message_count': message_count,
                'received_at': datetime.utcnow(),
                'metadata': metadata or {},
            }

            result = await collection.insert_one(document)

            logger.info(
                f"Grid data stored in MongoDB (async)",
                extra={
                    'document_id': str(result.inserted_id),
                    'topic': topic,
                    'time_value': time_value,
                    'field_count': len(data),
                }
            )

            return str(result.inserted_id)

        except Exception as e:
            logger.error(
                f"Failed to store grid data in MongoDB (async)",
                extra={
                    'topic': topic,
                    'time_value': time_value,
                    'error': str(e),
                },
                exc_info=True,
            )
            return None

    @classmethod
    def get_latest_by_topic(
        cls,
        topic: str,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """
        Get the latest grid data entries for a specific topic.

        Args:
            topic: The MQTT topic to filter by.
            limit: Maximum number of entries to return.

        Returns:
            list: List of grid data documents.
        """
        try:
            collection = cls.get_collection()
            cursor = collection.find(
                {'topic': topic}
            ).sort('received_at', -1).limit(limit)

            results = []
            for doc in cursor:
                doc['_id'] = str(doc['_id'])
                results.append(doc)

            return results

        except Exception as e:
            logger.error(
                f"Failed to get latest grid data",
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
        Get grid data entries within a time range.

        Args:
            topic: Optional topic filter.
            start_time: Start of time range.
            end_time: End of time range.
            limit: Maximum number of entries to return.

        Returns:
            list: List of grid data documents.
        """
        try:
            collection = cls.get_collection()

            query = {}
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
                results.append(doc)

            return results

        except Exception as e:
            logger.error(
                f"Failed to get grid data by time range",
                extra={'topic': topic, 'error': str(e)},
                exc_info=True,
            )
            return []

    @classmethod
    def ensure_indexes(cls) -> None:
        """Create indexes for optimal query performance."""
        try:
            collection = cls.get_collection()

            # Index for topic queries
            collection.create_index('topic')

            # Index for time-based queries
            collection.create_index('received_at')
            collection.create_index('parsed_time')

            # Compound index for topic + time queries
            collection.create_index([('topic', 1), ('received_at', -1)])

            # TTL index to auto-delete old data (optional, 30 days)
            # collection.create_index('received_at', expireAfterSeconds=30*24*60*60)

            logger.info("MongoDB indexes created for grid_data collection")

        except Exception as e:
            logger.error(
                f"Failed to create indexes",
                extra={'error': str(e)},
                exc_info=True,
            )
