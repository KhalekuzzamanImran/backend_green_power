"""
WebSocket consumers for Green Power Backend.

Provides real-time data streaming via WebSocket connections.
"""

import json
import logging
from typing import Any

from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.conf import settings

logger = logging.getLogger('apps.core.consumers')

# Group names for different data types
GRID_DATA_GROUP = getattr(settings, 'WEBSOCKET_GRID_DATA_GROUP', 'grid_data_updates')
ENVIRONMENT_DATA_GROUP = getattr(settings, 'WEBSOCKET_ENVIRONMENT_DATA_GROUP', 'environment_data_updates')
GENERATOR_DATA_GROUP = getattr(settings, 'WEBSOCKET_GENERATOR_DATA_GROUP', 'generator_data_updates')
SOLAR_DATA_GROUP = getattr(settings, 'WEBSOCKET_SOLAR_DATA_GROUP', 'solar_data_updates')


class GridDataConsumer(AsyncJsonWebsocketConsumer):
    """
    WebSocket consumer for real-time grid data updates.

    Clients connect to receive live updates when new MQTT data is received.
    """

    async def connect(self):
        """Handle WebSocket connection."""
        # Add to the grid data group
        await self.channel_layer.group_add(
            GRID_DATA_GROUP,
            self.channel_name
        )

        await self.accept()

        logger.info(
            f"WebSocket client connected",
            extra={
                'channel_name': self.channel_name,
                'group': GRID_DATA_GROUP,
            }
        )

        # Send welcome message
        await self.send_json({
            'type': 'connection_established',
            'message': 'Connected to grid data stream',
            'group': GRID_DATA_GROUP,
        })

    async def disconnect(self, close_code):
        """Handle WebSocket disconnection."""
        # Remove from the grid data group
        await self.channel_layer.group_discard(
            GRID_DATA_GROUP,
            self.channel_name
        )

        logger.info(
            f"WebSocket client disconnected",
            extra={
                'channel_name': self.channel_name,
                'close_code': close_code,
            }
        )

    async def receive_json(self, content: dict[str, Any], **kwargs):
        """
        Handle incoming WebSocket messages from clients.

        Currently supports:
        - ping: Respond with pong
        - subscribe: Subscribe to specific topics (future use)
        """
        message_type = content.get('type', '')

        if message_type == 'ping':
            await self.send_json({
                'type': 'pong',
                'timestamp': content.get('timestamp'),
            })
        elif message_type == 'subscribe':
            # Future: handle topic-specific subscriptions
            topics = content.get('topics', [])
            await self.send_json({
                'type': 'subscribed',
                'topics': topics,
            })
        else:
            await self.send_json({
                'type': 'error',
                'message': f'Unknown message type: {message_type}',
            })

    async def grid_data_update(self, event: dict[str, Any]):
        """
        Handle grid data update events from the channel layer.

        This is called when the MQTT subscriber sends data to the group.
        """
        # Send the data to the WebSocket client
        await self.send_json({
            'type': 'grid_data',
            'topic': event.get('topic'),
            'time_value': event.get('time_value'),
            'data': event.get('data'),
            'message_count': event.get('message_count'),
            'timestamp': event.get('timestamp'),
            'document_id': event.get('document_id'),
        })


async def broadcast_grid_data(
    topic: str,
    time_value: str,
    data: dict[str, Any],
    message_count: int = 1,
    document_id: str | None = None,
) -> None:
    """
    Broadcast grid data to all connected WebSocket clients.

    This function is called by the MQTT subscriber when a combined
    message is complete.

    Args:
        topic: The MQTT topic.
        time_value: The time value from the message.
        data: The combined message data.
        message_count: Number of messages that were combined.
        document_id: MongoDB document ID (if stored).
    """
    from channels.layers import get_channel_layer
    from datetime import datetime

    channel_layer = get_channel_layer()

    if channel_layer is None:
        logger.warning("Channel layer not available, cannot broadcast")
        return

    try:
        await channel_layer.group_send(
            GRID_DATA_GROUP,
            {
                'type': 'grid_data_update',
                'topic': topic,
                'time_value': time_value,
                'data': data,
                'message_count': message_count,
                'timestamp': datetime.utcnow().isoformat(),
                'document_id': document_id,
            }
        )

        logger.debug(
            f"Grid data broadcast to WebSocket clients",
            extra={
                'topic': topic,
                'time_value': time_value,
                'group': GRID_DATA_GROUP,
            }
        )

    except Exception as e:
        logger.error(
            f"Failed to broadcast grid data",
            extra={
                'topic': topic,
                'time_value': time_value,
                'error': str(e),
            },
            exc_info=True,
        )


def broadcast_grid_data_sync(
    topic: str,
    time_value: str,
    data: dict[str, Any],
    message_count: int = 1,
    document_id: str | None = None,
) -> None:
    """
    Synchronous wrapper for broadcasting grid data.

    This is used by the MQTT subscriber which runs in a sync context.
    """
    import asyncio
    from channels.layers import get_channel_layer
    from datetime import datetime

    channel_layer = get_channel_layer()

    if channel_layer is None:
        logger.warning("Channel layer not available, cannot broadcast")
        return

    try:
        # Get or create event loop
        try:
            loop = asyncio.get_event_loop()
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

        # Send to group
        async def _send():
            await channel_layer.group_send(
                GRID_DATA_GROUP,
                {
                    'type': 'grid_data_update',
                    'topic': topic,
                    'time_value': time_value,
                    'data': data,
                    'message_count': message_count,
                    'timestamp': datetime.utcnow().isoformat(),
                    'document_id': document_id,
                }
            )

        if loop.is_running():
            # If loop is running, schedule the coroutine
            asyncio.ensure_future(_send())
        else:
            # If no loop running, run until complete
            loop.run_until_complete(_send())

        logger.debug(
            f"Grid data broadcast to WebSocket clients (sync)",
            extra={
                'topic': topic,
                'time_value': time_value,
                'group': GRID_DATA_GROUP,
            }
        )

    except Exception as e:
        logger.error(
            f"Failed to broadcast grid data (sync)",
            extra={
                'topic': topic,
                'time_value': time_value,
                'error': str(e),
            },
            exc_info=True,
        )


# =============================================================================
# ENVIRONMENT DATA BROADCAST FUNCTIONS
# =============================================================================


def broadcast_environment_data_sync(
    topic: str,
    data: dict[str, Any],
    document_id: str | None = None,
) -> None:
    """
    Synchronous wrapper for broadcasting environment data.

    This is used by the MQTT subscriber which runs in a sync context.
    """
    import asyncio
    from channels.layers import get_channel_layer
    from datetime import datetime

    channel_layer = get_channel_layer()

    if channel_layer is None:
        logger.warning("Channel layer not available, cannot broadcast environment data")
        return

    try:
        try:
            loop = asyncio.get_event_loop()
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

        async def _send():
            await channel_layer.group_send(
                ENVIRONMENT_DATA_GROUP,
                {
                    'type': 'environment_data_update',
                    'topic': topic,
                    'data': data,
                    'timestamp': datetime.utcnow().isoformat(),
                    'document_id': document_id,
                }
            )

        if loop.is_running():
            asyncio.ensure_future(_send())
        else:
            loop.run_until_complete(_send())

        logger.debug(
            f"Environment data broadcast to WebSocket clients (sync)",
            extra={
                'topic': topic,
                'group': ENVIRONMENT_DATA_GROUP,
            }
        )

    except Exception as e:
        logger.error(
            f"Failed to broadcast environment data (sync)",
            extra={
                'topic': topic,
                'error': str(e),
            },
            exc_info=True,
        )


# =============================================================================
# GENERATOR DATA BROADCAST FUNCTIONS
# =============================================================================


def broadcast_generator_data_sync(
    topic: str,
    data: dict[str, Any],
    document_id: str | None = None,
) -> None:
    """
    Synchronous wrapper for broadcasting generator data.

    This is used by the MQTT subscriber which runs in a sync context.
    """
    import asyncio
    from channels.layers import get_channel_layer
    from datetime import datetime

    channel_layer = get_channel_layer()

    if channel_layer is None:
        logger.warning("Channel layer not available, cannot broadcast generator data")
        return

    try:
        try:
            loop = asyncio.get_event_loop()
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

        async def _send():
            await channel_layer.group_send(
                GENERATOR_DATA_GROUP,
                {
                    'type': 'generator_data_update',
                    'topic': topic,
                    'data': data,
                    'timestamp': datetime.utcnow().isoformat(),
                    'document_id': document_id,
                }
            )

        if loop.is_running():
            asyncio.ensure_future(_send())
        else:
            loop.run_until_complete(_send())

        logger.debug(
            f"Generator data broadcast to WebSocket clients (sync)",
            extra={
                'topic': topic,
                'group': GENERATOR_DATA_GROUP,
            }
        )

    except Exception as e:
        logger.error(
            f"Failed to broadcast generator data (sync)",
            extra={
                'topic': topic,
                'error': str(e),
            },
            exc_info=True,
        )


# =============================================================================
# SOLAR DATA BROADCAST FUNCTIONS
# =============================================================================


def broadcast_solar_data_sync(
    client_id: str,
    current: list[float],
    power: list[float],
    energy_consumption: list[float],
    document_id: str | None = None,
) -> None:
    """
    Synchronous wrapper for broadcasting solar data.

    This is used by the TCP server which runs in a sync context.
    """
    import asyncio
    from channels.layers import get_channel_layer
    from datetime import datetime

    channel_layer = get_channel_layer()

    if channel_layer is None:
        logger.warning("Channel layer not available, cannot broadcast solar data")
        return

    try:
        try:
            loop = asyncio.get_event_loop()
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

        async def _send():
            await channel_layer.group_send(
                SOLAR_DATA_GROUP,
                {
                    'type': 'solar_data_update',
                    'client_id': client_id,
                    'current': current,
                    'power': power,
                    'energy_consumption': energy_consumption,
                    'timestamp': datetime.utcnow().isoformat(),
                    'document_id': document_id,
                }
            )

        if loop.is_running():
            asyncio.ensure_future(_send())
        else:
            loop.run_until_complete(_send())

        logger.debug(
            f"Solar data broadcast to WebSocket clients (sync)",
            extra={
                'client_id': client_id,
                'group': SOLAR_DATA_GROUP,
            }
        )

    except Exception as e:
        logger.error(
            f"Failed to broadcast solar data (sync)",
            extra={
                'client_id': client_id,
                'error': str(e),
            },
            exc_info=True,
        )


class SolarDataConsumer(AsyncJsonWebsocketConsumer):
    """
    WebSocket consumer for real-time solar data updates.

    Clients connect to receive live updates when new TCP data is received.
    """

    async def connect(self):
        """Handle WebSocket connection."""
        await self.channel_layer.group_add(
            SOLAR_DATA_GROUP,
            self.channel_name
        )

        await self.accept()

        logger.info(
            f"WebSocket client connected to solar data",
            extra={
                'channel_name': self.channel_name,
                'group': SOLAR_DATA_GROUP,
            }
        )

        await self.send_json({
            'type': 'connection_established',
            'message': 'Connected to solar data stream',
            'group': SOLAR_DATA_GROUP,
        })

    async def disconnect(self, close_code):
        """Handle WebSocket disconnection."""
        await self.channel_layer.group_discard(
            SOLAR_DATA_GROUP,
            self.channel_name
        )

        logger.info(
            f"WebSocket client disconnected from solar data",
            extra={
                'channel_name': self.channel_name,
                'close_code': close_code,
            }
        )

    async def receive_json(self, content: dict[str, Any], **kwargs):
        """Handle incoming WebSocket messages from clients."""
        message_type = content.get('type', '')

        if message_type == 'ping':
            await self.send_json({
                'type': 'pong',
                'timestamp': content.get('timestamp'),
            })
        else:
            await self.send_json({
                'type': 'error',
                'message': f'Unknown message type: {message_type}',
            })

    async def solar_data_update(self, event: dict[str, Any]):
        """
        Handle solar data update events from the channel layer.

        This is called when the TCP server sends data to the group.
        """
        await self.send_json({
            'type': 'solar_data',
            'client_id': event.get('client_id'),
            'current': event.get('current'),
            'power': event.get('power'),
            'energy_consumption': event.get('energy_consumption'),
            'timestamp': event.get('timestamp'),
            'document_id': event.get('document_id'),
        })
