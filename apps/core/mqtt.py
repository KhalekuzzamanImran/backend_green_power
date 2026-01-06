"""
MQTT Subscriber Service for Green Power Backend.

Provides MQTT client functionality for subscribing to topics and receiving messages.
Stores combined messages in MongoDB and broadcasts to WebSocket clients in parallel.
Uses Pydantic for data validation before storage and broadcast.
"""

import json
import logging
import signal
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable

import paho.mqtt.client as mqtt
from django.conf import settings

from .schemas import (
    DataType,
    get_data_type_for_topic,
    validate_mqtt_message,
    validate_grid_data_input,
    validate_broadcast_data,
    validate_environment_data_input,
    validate_environment_broadcast_data,
    validate_generator_data_input,
    validate_generator_broadcast_data,
)

logger = logging.getLogger('apps.core.mqtt')

# Thread pool for parallel processing
_executor = ThreadPoolExecutor(max_workers=4)


@dataclass
class MessagePacket:
    """Represents a packet of combined messages for a topic/time combination."""

    topic: str
    time_value: str
    data: dict[str, Any] = field(default_factory=dict)
    message_count: int = 0
    first_received: datetime = field(default_factory=datetime.now)
    last_received: datetime = field(default_factory=datetime.now)

    def merge(self, new_data: dict[str, Any]) -> None:
        """
        Merge new data into the existing packet.

        Args:
            new_data: New message data to merge.
        """
        self.data.update(new_data)
        self.message_count += 1
        self.last_received = datetime.now()

    def to_dict(self) -> dict[str, Any]:
        """Return the combined data as a dictionary."""
        return self.data.copy()


class MessageBuffer:
    """
    Buffer for combining MQTT messages by topic and time.

    Messages with the same topic and 'time' field are combined until
    a message with 'isend' = '1' is received.
    """

    def __init__(self):
        """Initialize the message buffer."""
        # Structure: {topic: {time_value: MessagePacket}}
        self._buffer: dict[str, dict[str, MessagePacket]] = defaultdict(dict)
        self._stats = {
            'total_messages': 0,
            'combined_packets': 0,
        }

    def process_message(
        self,
        topic: str,
        data: dict[str, Any],
    ) -> tuple[bool, MessagePacket | None]:
        """
        Process an incoming message and combine if necessary.

        Args:
            topic: The MQTT topic.
            data: The message payload as a dictionary.

        Returns:
            tuple: (is_complete, combined_packet)
                - is_complete: True if the packet is complete (isend=1)
                - combined_packet: The combined MessagePacket if complete, None otherwise
        """
        self._stats['total_messages'] += 1

        # Extract time and isend fields
        time_value = data.get('time', '')
        isend = str(data.get('isend', '1'))  # Default to '1' if not present

        if not time_value:
            # No time field, treat as standalone message
            logger.warning(
                f"Message without 'time' field received",
                extra={'topic': topic}
            )
            packet = MessagePacket(topic=topic, time_value='unknown')
            packet.merge(data)
            return True, packet

        # Get or create packet for this topic/time combination
        if time_value not in self._buffer[topic]:
            self._buffer[topic][time_value] = MessagePacket(
                topic=topic,
                time_value=time_value,
            )
            logger.debug(
                f"New packet started",
                extra={'topic': topic, 'time': time_value}
            )

        packet = self._buffer[topic][time_value]
        packet.merge(data)

        logger.debug(
            f"Message merged into packet",
            extra={
                'topic': topic,
                'time': time_value,
                'message_count': packet.message_count,
                'isend': isend,
            }
        )

        # Check if this is the last message of the packet
        if isend == '1':
            # Remove from buffer and return completed packet
            completed_packet = self._buffer[topic].pop(time_value)

            # Clean up empty topic dict
            if not self._buffer[topic]:
                del self._buffer[topic]

            self._stats['combined_packets'] += 1

            logger.info(
                f"Packet complete",
                extra={
                    'topic': topic,
                    'time': time_value,
                    'message_count': completed_packet.message_count,
                    'field_count': len(completed_packet.data),
                }
            )

            return True, completed_packet

        return False, None

    def get_pending_count(self) -> int:
        """Get the number of pending (incomplete) packets."""
        return sum(len(times) for times in self._buffer.values())

    def get_stats(self) -> dict[str, Any]:
        """Get buffer statistics."""
        return {
            **self._stats,
            'pending_packets': self.get_pending_count(),
        }

    def clear(self) -> None:
        """Clear all buffered messages."""
        self._buffer.clear()


class MQTTSubscriber:
    """
    MQTT Subscriber client for receiving messages from MQTT broker.

    Handles connection, reconnection, subscription, and message processing.
    Messages are combined by topic and time field until isend=1 is received.
    """

    def __init__(
        self,
        broker: str | None = None,
        port: int | None = None,
        username: str | None = None,
        password: str | None = None,
        topics: list[str] | None = None,
        client_id: str | None = None,
        on_message_callback: Callable | None = None,
        on_packet_complete_callback: Callable | None = None,
    ):
        """
        Initialize MQTT Subscriber.

        Args:
            broker: MQTT broker hostname.
            port: MQTT broker port.
            username: MQTT username for authentication.
            password: MQTT password for authentication.
            topics: List of topics to subscribe to.
            client_id: Unique client identifier.
            on_message_callback: Custom callback for each raw message.
            on_packet_complete_callback: Custom callback when a packet is complete.
        """
        mqtt_settings = getattr(settings, 'MQTT_SETTINGS', {})

        self.broker = broker or mqtt_settings.get('BROKER', 'localhost')
        self.port = port or mqtt_settings.get('PORT', 1883)
        self.username = username or mqtt_settings.get('USERNAME', '')
        self.password = password or mqtt_settings.get('PASSWORD', '')
        self.topics = topics or mqtt_settings.get('TOPICS', [])
        self.client_id = client_id or mqtt_settings.get('CLIENT_ID', 'green_power_subscriber')

        self.on_message_callback = on_message_callback
        self.on_packet_complete_callback = on_packet_complete_callback
        self.client: mqtt.Client | None = None
        self._running = False
        self._reconnect_delay = 1
        self._max_reconnect_delay = 60

        # Message buffer for combining messages
        self._message_buffer = MessageBuffer()

    def _create_client(self) -> mqtt.Client:
        """Create and configure MQTT client."""
        client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=self.client_id,
            protocol=mqtt.MQTTv311,
        )

        # Set authentication if provided
        if self.username and self.password:
            client.username_pw_set(self.username, self.password)

        # Set callbacks
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message
        client.on_subscribe = self._on_subscribe

        # Enable automatic reconnection
        client.reconnect_delay_set(min_delay=1, max_delay=60)

        return client

    def _on_connect(
        self,
        client: mqtt.Client,
        userdata,
        flags,
        reason_code,
        properties=None,
    ):
        """Callback when connected to broker."""
        if reason_code == 0:
            logger.info(
                f"Connected to MQTT broker",
                extra={
                    'broker': self.broker,
                    'port': self.port,
                    'client_id': self.client_id,
                }
            )
            self._reconnect_delay = 1  # Reset reconnect delay on successful connection

            # Subscribe to all topics
            for topic in self.topics:
                client.subscribe(topic, qos=1)
                logger.info(f"Subscribed to topic: {topic}")

            print(f"\n[CONNECTED] Successfully connected to {self.broker}:{self.port}")
            print(f"[SUBSCRIBED] Topics: {', '.join(self.topics)}")
            print(f"[WAITING] Waiting for messages...\n")
        else:
            logger.error(
                f"Failed to connect to MQTT broker",
                extra={
                    'reason_code': reason_code,
                    'broker': self.broker,
                }
            )

    def _on_disconnect(
        self,
        client: mqtt.Client,
        userdata,
        disconnect_flags,
        reason_code,
        properties=None,
    ):
        """Callback when disconnected from broker."""
        logger.warning(
            f"Disconnected from MQTT broker",
            extra={
                'reason_code': reason_code,
                'broker': self.broker,
            }
        )
        print(f"\n[DISCONNECTED] Lost connection to broker (reason: {reason_code})")

    def _on_subscribe(
        self,
        client: mqtt.Client,
        userdata,
        mid,
        reason_codes,
        properties=None,
    ):
        """Callback when subscribed to topic."""
        logger.debug(f"Subscription confirmed, mid: {mid}")

    def _on_message(
        self,
        client: mqtt.Client,
        userdata,
        message: mqtt.MQTTMessage,
    ):
        """Callback when message is received."""
        try:
            topic = message.topic
            payload = message.payload.decode('utf-8')

            # Try to parse as JSON
            try:
                data = json.loads(payload)
            except json.JSONDecodeError:
                logger.warning(
                    f"Non-JSON message received",
                    extra={'topic': topic, 'payload': payload[:100]}
                )
                # Print non-JSON messages directly
                self._print_raw_message(topic, payload, message)
                return

            # Determine data type based on topic
            data_type = get_data_type_for_topic(topic)

            # Route to appropriate handler based on data type
            if data_type == DataType.GRID_DATA:
                self._handle_grid_data(topic, data, message)
            elif data_type == DataType.ENVIRONMENT_DATA:
                self._handle_environment_data(topic, data, message)
            elif data_type == DataType.GENERATOR_DATA:
                self._handle_generator_data(topic, data, message)
            else:
                logger.warning(
                    f"Unknown data type for topic",
                    extra={'topic': topic, 'data_type': data_type}
                )
                print(f"[UNKNOWN] Topic: {topic} | No handler configured")

        except Exception as e:
            logger.error(
                f"Error processing MQTT message",
                extra={
                    'topic': message.topic,
                    'error': str(e),
                },
                exc_info=True,
            )

    def _handle_grid_data(
        self,
        topic: str,
        data: dict[str, Any],
        message: mqtt.MQTTMessage,
    ):
        """Handle grid data messages (with message combining)."""
        # Validate incoming message using Pydantic
        is_valid, validated_or_error = validate_mqtt_message(topic, data)

        if not is_valid:
            logger.warning(
                f"Grid data validation failed",
                extra={
                    'topic': topic,
                    'error': validated_or_error,
                    'raw_data': data,
                }
            )
            print(f"[VALIDATION ERROR] Topic: {topic} | Error: {validated_or_error}")
            validated_data = data
        else:
            validated_data = validated_or_error
            logger.debug(
                f"Grid data validated successfully",
                extra={'topic': topic, 'fields': list(validated_data.keys())}
            )

        # Print fragment info
        time_val = validated_data.get('time', 'N/A')
        isend = validated_data.get('isend', '1')
        validation_status = "OK" if is_valid else "WARN"
        print(f"[GRID] Topic: {topic} | Time: {time_val} | isend: {isend} | Fields: {len(validated_data)} | Validation: {validation_status}")

        # Call raw message callback if provided
        if self.on_message_callback:
            self.on_message_callback(topic, validated_data, message)

        # Process message through buffer (combining logic)
        is_complete, packet = self._message_buffer.process_message(topic, validated_data)

        if is_complete and packet:
            self._process_combined_message(packet)
            if self.on_packet_complete_callback:
                self.on_packet_complete_callback(packet)

    def _handle_environment_data(
        self,
        topic: str,
        data: dict[str, Any],
        message: mqtt.MQTTMessage,
    ):
        """Handle environment data messages (single message, no combining)."""
        print(f"[ENV] Topic: {topic} | Fields: {len(data)}")

        # Process immediately (no combining needed)
        self._process_environment_message(topic, data)

    def _handle_generator_data(
        self,
        topic: str,
        data: dict[str, Any],
        message: mqtt.MQTTMessage,
    ):
        """Handle generator data messages (single message, no combining)."""
        timestamp_ms = data.get('timestamp', 'N/A')
        print(f"[GEN] Topic: {topic} | Timestamp: {timestamp_ms} | Fields: {len(data)}")

        # Process immediately (no combining needed)
        self._process_generator_message(topic, data)

    def _print_raw_message(
        self,
        topic: str,
        payload: str,
        message: mqtt.MQTTMessage,
    ) -> None:
        """Print a raw (non-JSON) message."""
        print(f"\n{'='*70}")
        print(f"[RAW MESSAGE]")
        print(f"{'='*70}")
        print(f"  Topic:     {topic}")
        print(f"  Timestamp: {time.strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"  QoS:       {message.qos}")
        print(f"  Retain:    {message.retain}")
        print(f"{'='*70}")
        print(f"  Payload:")
        print(f"  {payload}")
        print(f"{'='*70}\n")

    def _process_combined_message(self, packet: MessagePacket) -> None:
        """
        Process a combined message packet in parallel.

        1. Validate the combined data using Pydantic
        2. Print the message (immediate)
        3. Store in MongoDB (async via thread pool) - with validation
        4. Broadcast to WebSocket clients (async via thread pool) - with validation
        """
        combined_data = packet.to_dict()
        duration = (packet.last_received - packet.first_received).total_seconds()

        # Validate combined data for storage
        storage_valid, storage_result = validate_grid_data_input(
            topic=packet.topic,
            time_value=packet.time_value,
            data=combined_data,
            message_count=packet.message_count,
        )

        validation_status = "VALID" if storage_valid else "INVALID"

        # Print the combined message immediately
        print(f"\n{'#'*70}")
        print(f"[COMBINED MESSAGE COMPLETE]")
        print(f"{'#'*70}")
        print(f"  Topic:           {packet.topic}")
        print(f"  Time Value:      {packet.time_value}")
        print(f"  Messages Count:  {packet.message_count}")
        print(f"  Total Fields:    {len(combined_data)}")
        print(f"  First Received:  {packet.first_received.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]}")
        print(f"  Last Received:   {packet.last_received.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]}")
        print(f"  Duration:        {duration:.3f} seconds")
        print(f"  Validation:      {validation_status}")
        print(f"{'#'*70}")
        print(f"COMBINED PAYLOAD:")
        print(json.dumps(combined_data, indent=2, ensure_ascii=False))
        print(f"{'#'*70}")

        if not storage_valid:
            logger.error(
                f"Combined message validation failed",
                extra={
                    'topic': packet.topic,
                    'time_value': packet.time_value,
                    'error': storage_result,
                }
            )
            print(f"[VALIDATION ERROR] {storage_result}")
            print(f"[SKIPPED] Skipping storage and broadcast due to validation failure")
            return

        # Process MongoDB storage and WebSocket broadcast in parallel
        print(f"[PROCESSING] Validating, storing to MongoDB and broadcasting to WebSocket...")

        # Submit MongoDB storage task with validated data
        mongo_future = _executor.submit(
            self._store_to_mongodb,
            storage_result.topic,
            storage_result.time_value,
            storage_result.data,
            storage_result.message_count,
            storage_result.metadata,
        )

        # Submit WebSocket broadcast task
        ws_future = _executor.submit(
            self._broadcast_to_websocket,
            storage_result.topic,
            storage_result.time_value,
            storage_result.data,
            storage_result.message_count,
        )

        # Wait for both to complete and get results
        document_id = None
        try:
            document_id = mongo_future.result(timeout=5)
            if document_id:
                print(f"[MONGODB] Stored with ID: {document_id}")
            else:
                print(f"[MONGODB] Storage failed")
        except Exception as e:
            print(f"[MONGODB] Error: {e}")

        try:
            ws_result = ws_future.result(timeout=5)
            if ws_result:
                print(f"[WEBSOCKET] Broadcast successful")
            else:
                print(f"[WEBSOCKET] Broadcast failed or no clients connected")
        except Exception as e:
            print(f"[WEBSOCKET] Error: {e}")

        # Print buffer stats
        stats = self._message_buffer.get_stats()
        print(f"[STATS] Total: {stats['total_messages']} msgs | "
              f"Completed: {stats['combined_packets']} packets | "
              f"Pending: {stats['pending_packets']} packets")
        print(f"\n[WAITING] Waiting for more messages...\n")

    def _process_environment_message(self, topic: str, data: dict[str, Any]) -> None:
        """
        Process environment data message.

        1. Validate with Pydantic
        2. Store in MongoDB (environment_data collection)
        3. Broadcast to WebSocket clients
        """
        print(f"\n{'#'*70}")
        print(f"[ENVIRONMENT DATA]")
        print(f"{'#'*70}")

        # Validate
        is_valid, validation_result = validate_environment_data_input(
            topic=topic,
            data=data,
        )

        if not is_valid:
            logger.error(
                f"Environment data validation failed",
                extra={'topic': topic, 'error': validation_result}
            )
            print(f"  Validation:  INVALID - {validation_result}")
            print(f"{'#'*70}\n")
            return

        print(f"  Topic:       {topic}")
        print(f"  Validation:  VALID")
        print(f"{'#'*70}")
        print(f"PAYLOAD:")
        print(json.dumps(data, indent=2, ensure_ascii=False, default=str))
        print(f"{'#'*70}")

        # Store and broadcast in parallel
        print(f"[PROCESSING] Storing to MongoDB and broadcasting...")

        mongo_future = _executor.submit(
            self._store_environment_to_mongodb,
            topic,
            data,
        )

        ws_future = _executor.submit(
            self._broadcast_environment_to_websocket,
            topic,
            data,
        )

        # Wait for results
        document_id = None
        try:
            document_id = mongo_future.result(timeout=5)
            if document_id:
                print(f"[MONGODB] Stored with ID: {document_id}")
            else:
                print(f"[MONGODB] Storage failed")
        except Exception as e:
            print(f"[MONGODB] Error: {e}")

        try:
            ws_result = ws_future.result(timeout=5)
            if ws_result:
                print(f"[WEBSOCKET] Broadcast successful")
            else:
                print(f"[WEBSOCKET] Broadcast failed")
        except Exception as e:
            print(f"[WEBSOCKET] Error: {e}")

        print(f"\n[WAITING] Waiting for more messages...\n")

    def _process_generator_message(self, topic: str, data: dict[str, Any]) -> None:
        """
        Process generator data message.

        1. Validate with Pydantic
        2. Store in MongoDB (generator_data collection)
        3. Broadcast to WebSocket clients
        """
        print(f"\n{'#'*70}")
        print(f"[GENERATOR DATA]")
        print(f"{'#'*70}")

        # Validate
        is_valid, validation_result = validate_generator_data_input(
            topic=topic,
            data=data,
        )

        if not is_valid:
            logger.error(
                f"Generator data validation failed",
                extra={'topic': topic, 'error': validation_result}
            )
            print(f"  Validation:  INVALID - {validation_result}")
            print(f"{'#'*70}\n")
            return

        timestamp_ms = data.get('timestamp', 0)
        print(f"  Topic:       {topic}")
        print(f"  Timestamp:   {timestamp_ms}")
        print(f"  Validation:  VALID")
        print(f"{'#'*70}")
        print(f"PAYLOAD:")
        print(json.dumps(data, indent=2, ensure_ascii=False, default=str))
        print(f"{'#'*70}")

        # Store and broadcast in parallel
        print(f"[PROCESSING] Storing to MongoDB and broadcasting...")

        mongo_future = _executor.submit(
            self._store_generator_to_mongodb,
            topic,
            data,
        )

        ws_future = _executor.submit(
            self._broadcast_generator_to_websocket,
            topic,
            data,
        )

        # Wait for results
        document_id = None
        try:
            document_id = mongo_future.result(timeout=5)
            if document_id:
                print(f"[MONGODB] Stored with ID: {document_id}")
            else:
                print(f"[MONGODB] Storage failed")
        except Exception as e:
            print(f"[MONGODB] Error: {e}")

        try:
            ws_result = ws_future.result(timeout=5)
            if ws_result:
                print(f"[WEBSOCKET] Broadcast successful")
            else:
                print(f"[WEBSOCKET] Broadcast failed")
        except Exception as e:
            print(f"[WEBSOCKET] Error: {e}")

        print(f"\n[WAITING] Waiting for more messages...\n")

    def _store_environment_to_mongodb(
        self,
        topic: str,
        data: dict[str, Any],
    ) -> str | None:
        """Store environment data to MongoDB."""
        try:
            from apps.core.services.environment_data import EnvironmentDataService

            document_id = EnvironmentDataService.store_environment_data(
                topic=topic,
                data=data,
                validate=False,  # Already validated
            )
            return document_id

        except Exception as e:
            logger.error(
                f"Failed to store environment data to MongoDB",
                extra={'topic': topic, 'error': str(e)},
                exc_info=True,
            )
            return None

    def _store_generator_to_mongodb(
        self,
        topic: str,
        data: dict[str, Any],
    ) -> str | None:
        """Store generator data to MongoDB."""
        try:
            from apps.core.services.generator_data import GeneratorDataService

            document_id = GeneratorDataService.store_generator_data(
                topic=topic,
                data=data,
                validate=False,  # Already validated
            )
            return document_id

        except Exception as e:
            logger.error(
                f"Failed to store generator data to MongoDB",
                extra={'topic': topic, 'error': str(e)},
                exc_info=True,
            )
            return None

    def _broadcast_environment_to_websocket(
        self,
        topic: str,
        data: dict[str, Any],
        document_id: str | None = None,
    ) -> bool:
        """Broadcast environment data to WebSocket clients."""
        try:
            is_valid, broadcast_result = validate_environment_broadcast_data(
                topic=topic,
                data=data,
                document_id=document_id,
            )

            if not is_valid:
                logger.warning(
                    f"Environment broadcast validation failed",
                    extra={'topic': topic, 'error': broadcast_result}
                )
                return False

            from apps.core.consumers import broadcast_environment_data_sync

            broadcast_environment_data_sync(
                topic=broadcast_result.topic,
                data=broadcast_result.data,
                document_id=broadcast_result.document_id,
            )
            return True

        except Exception as e:
            logger.error(
                f"Failed to broadcast environment data",
                extra={'topic': topic, 'error': str(e)},
                exc_info=True,
            )
            return False

    def _broadcast_generator_to_websocket(
        self,
        topic: str,
        data: dict[str, Any],
        document_id: str | None = None,
    ) -> bool:
        """Broadcast generator data to WebSocket clients."""
        try:
            is_valid, broadcast_result = validate_generator_broadcast_data(
                topic=topic,
                data=data,
                document_id=document_id,
            )

            if not is_valid:
                logger.warning(
                    f"Generator broadcast validation failed",
                    extra={'topic': topic, 'error': broadcast_result}
                )
                return False

            from apps.core.consumers import broadcast_generator_data_sync

            broadcast_generator_data_sync(
                topic=broadcast_result.topic,
                data=broadcast_result.data,
                document_id=broadcast_result.document_id,
            )
            return True

        except Exception as e:
            logger.error(
                f"Failed to broadcast generator data",
                extra={'topic': topic, 'error': str(e)},
                exc_info=True,
            )
            return False

    def _store_to_mongodb(
        self,
        topic: str,
        time_value: str,
        data: dict[str, Any],
        message_count: int,
        metadata: dict[str, Any] | None = None,
    ) -> str | None:
        """Store pre-validated combined data to MongoDB."""
        try:
            from apps.core.services.grid_data import GridDataService

            # Data is already validated in _process_combined_message, skip re-validation
            document_id = GridDataService.store_grid_data(
                topic=topic,
                time_value=time_value,
                data=data,
                message_count=message_count,
                metadata=metadata,
                validate=False,  # Skip validation since already validated
            )
            return document_id

        except Exception as e:
            logger.error(
                f"Failed to store to MongoDB",
                extra={
                    'topic': topic,
                    'time_value': time_value,
                    'error': str(e),
                },
                exc_info=True,
            )
            return None

    def _broadcast_to_websocket(
        self,
        topic: str,
        time_value: str,
        data: dict[str, Any],
        message_count: int,
        document_id: str | None = None,
    ) -> bool:
        """Broadcast validated combined data to WebSocket clients."""
        try:
            # Validate broadcast data using Pydantic
            is_valid, broadcast_result = validate_broadcast_data(
                topic=topic,
                time_value=time_value,
                data=data,
                message_count=message_count,
                document_id=document_id,
            )

            if not is_valid:
                logger.warning(
                    f"Broadcast data validation failed",
                    extra={
                        'topic': topic,
                        'time_value': time_value,
                        'error': broadcast_result,
                    }
                )
                return False

            from apps.core.consumers import broadcast_grid_data_sync

            # Use validated data for broadcast
            broadcast_grid_data_sync(
                topic=broadcast_result.topic,
                time_value=broadcast_result.time_value,
                data=broadcast_result.data,
                message_count=broadcast_result.message_count,
                document_id=broadcast_result.document_id,
            )
            return True

        except Exception as e:
            logger.error(
                f"Failed to broadcast to WebSocket",
                extra={
                    'topic': topic,
                    'time_value': time_value,
                    'error': str(e),
                },
                exc_info=True,
            )
            return False

    def connect(self) -> bool:
        """
        Connect to MQTT broker.

        Returns:
            bool: True if connection initiated successfully.
        """
        try:
            self.client = self._create_client()
            self.client.connect(self.broker, self.port, keepalive=60)
            return True
        except Exception as e:
            logger.error(
                f"Failed to connect to MQTT broker",
                extra={
                    'broker': self.broker,
                    'port': self.port,
                    'error': str(e),
                },
                exc_info=True,
            )
            return False

    def start(self):
        """Start the MQTT subscriber loop."""
        self._running = True

        # Setup signal handlers for graceful shutdown
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)

        logger.info(
            f"Starting MQTT Subscriber",
            extra={
                'broker': self.broker,
                'port': self.port,
                'topics': self.topics,
            }
        )

        print(f"\n{'='*70}")
        print(f"MQTT SUBSCRIBER - Message Combiner")
        print(f"{'='*70}")
        print(f"  Broker:    {self.broker}:{self.port}")
        print(f"  Client ID: {self.client_id}")
        print(f"  Topics:    {', '.join(self.topics)}")
        print(f"{'='*70}")
        print(f"\nMessage combining logic:")
        print(f"  - Messages with same topic + time field are combined")
        print(f"  - isend=0: More fragments expected")
        print(f"  - isend=1: Packet complete, print combined message")
        print(f"\nPress Ctrl+C to stop\n")
        print(f"[CONNECTING] Connecting to {self.broker}:{self.port}...")

        while self._running:
            if not self.client or not self.client.is_connected():
                if self.connect():
                    self.client.loop_start()
                else:
                    print(f"[RETRY] Connection failed. Retrying in {self._reconnect_delay}s...")
                    logger.warning(
                        f"Reconnecting in {self._reconnect_delay} seconds..."
                    )
                    time.sleep(self._reconnect_delay)
                    self._reconnect_delay = min(
                        self._reconnect_delay * 2,
                        self._max_reconnect_delay
                    )
                    continue

            time.sleep(1)

    def stop(self):
        """Stop the MQTT subscriber."""
        self._running = False
        if self.client:
            self.client.loop_stop()
            self.client.disconnect()

        # Print final stats
        stats = self._message_buffer.get_stats()
        print(f"\n{'='*70}")
        print(f"[SHUTDOWN] MQTT Subscriber stopped")
        print(f"{'='*70}")
        print(f"  Total messages received: {stats['total_messages']}")
        print(f"  Completed packets:       {stats['combined_packets']}")
        print(f"  Pending packets:         {stats['pending_packets']}")
        print(f"{'='*70}\n")

        logger.info("MQTT Subscriber stopped")

    def _signal_handler(self, signum, frame):
        """Handle shutdown signals."""
        logger.info(f"Received signal {signum}, shutting down...")
        self.stop()
        sys.exit(0)


def run_subscriber():
    """Run the MQTT subscriber with settings from Django configuration."""
    subscriber = MQTTSubscriber()
    subscriber.start()
