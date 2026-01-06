"""
MQTT Subscriber Service for Green Power Backend.

Provides MQTT client functionality for subscribing to topics and receiving messages.
"""

import json
import logging
import signal
import sys
import time
from typing import Callable

import paho.mqtt.client as mqtt
from django.conf import settings

logger = logging.getLogger('apps.core.mqtt')


class MQTTSubscriber:
    """
    MQTT Subscriber client for receiving messages from MQTT broker.

    Handles connection, reconnection, subscription, and message processing.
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
            on_message_callback: Custom callback for message handling.
        """
        mqtt_settings = getattr(settings, 'MQTT_SETTINGS', {})

        self.broker = broker or mqtt_settings.get('BROKER', 'localhost')
        self.port = port or mqtt_settings.get('PORT', 1883)
        self.username = username or mqtt_settings.get('USERNAME', '')
        self.password = password or mqtt_settings.get('PASSWORD', '')
        self.topics = topics or mqtt_settings.get('TOPICS', [])
        self.client_id = client_id or mqtt_settings.get('CLIENT_ID', 'green_power_subscriber')

        self.on_message_callback = on_message_callback
        self.client: mqtt.Client | None = None
        self._running = False
        self._reconnect_delay = 1
        self._max_reconnect_delay = 60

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
                payload_display = json.dumps(data, indent=2)
            except json.JSONDecodeError:
                data = payload
                payload_display = payload

            # Log the message
            logger.info(
                f"Message received",
                extra={
                    'topic': topic,
                    'payload_size': len(message.payload),
                    'qos': message.qos,
                    'retain': message.retain,
                }
            )

            # Print the message
            print(f"\n{'='*60}")
            print(f"TOPIC: {topic}")
            print(f"TIMESTAMP: {time.strftime('%Y-%m-%d %H:%M:%S')}")
            print(f"QoS: {message.qos} | Retain: {message.retain}")
            print(f"{'='*60}")
            print(f"PAYLOAD:")
            print(payload_display)
            print(f"{'='*60}\n")

            # Call custom callback if provided
            if self.on_message_callback:
                self.on_message_callback(topic, data, message)

        except Exception as e:
            logger.error(
                f"Error processing MQTT message",
                extra={
                    'topic': message.topic,
                    'error': str(e),
                },
                exc_info=True,
            )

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

        print(f"\nMQTT Subscriber Starting...")
        print(f"Broker: {self.broker}:{self.port}")
        print(f"Topics: {', '.join(self.topics)}")
        print(f"Press Ctrl+C to stop\n")

        while self._running:
            if not self.client or not self.client.is_connected():
                if self.connect():
                    self.client.loop_start()
                else:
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
            logger.info("MQTT Subscriber stopped")
            print("\nMQTT Subscriber stopped.")

    def _signal_handler(self, signum, frame):
        """Handle shutdown signals."""
        logger.info(f"Received signal {signum}, shutting down...")
        self.stop()
        sys.exit(0)


def run_subscriber():
    """Run the MQTT subscriber with settings from Django configuration."""
    subscriber = MQTTSubscriber()
    subscriber.start()
