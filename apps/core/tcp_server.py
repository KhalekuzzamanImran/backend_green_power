"""
TCP Socket Server for Green Power Backend.

Provides TCP server functionality for receiving solar/inverter data from devices.
Stores data in MongoDB via SolarDataService and broadcasts to WebSocket clients.
"""

import itertools
import logging
import signal
import socket
import struct
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from django.conf import settings

from apps.core.services.solar_data import SolarDataService
from apps.core.schemas import validate_solar_data_input

logger = logging.getLogger('apps.core.tcp_server')

# Default constants (can be overridden via Django settings)
DEFAULT_HOST = '0.0.0.0'
DEFAULT_PORT = 6000
DEFAULT_HEARTBEAT_PACKET = b'GWCCCL0001'
DEFAULT_RESPONSE_PACKETS = [
    bytes.fromhex("01 26 00 00 00 06 01 03 0B B7 00 0A".replace(" ", "")),
    bytes.fromhex("01 6E 00 00 00 06 01 03 0B ED 00 06".replace(" ", "")),
    bytes.fromhex("01 B6 00 00 00 06 01 03 0C 83 00 08".replace(" ", "")),
]
RECV_BUFFER_SIZE = 1024
CLIENT_TIMEOUT = 120  # seconds

# Thread pool for broadcast operations
_broadcast_executor = ThreadPoolExecutor(max_workers=2)


class TCPSocketServer:
    """
    TCP Socket Server for receiving solar/inverter data.

    Handles client connections, processes binary responses, and stores
    data in MongoDB with optional WebSocket broadcasting.
    """

    def __init__(
        self,
        host: str | None = None,
        port: int | None = None,
        heartbeat_packet: bytes | None = None,
        response_packets: list[bytes] | None = None,
    ):
        """
        Initialize the TCP server.

        Args:
            host: Host address to bind to (default: 0.0.0.0).
            port: Port number to listen on (default: 6000).
            heartbeat_packet: Expected heartbeat packet from clients.
            response_packets: List of response packets to cycle through.
        """
        # Get settings from Django settings or use defaults
        self.host = host or getattr(settings, 'TCP_SERVER_HOST', DEFAULT_HOST)
        self.port = port or getattr(settings, 'TCP_SERVER_PORT', DEFAULT_PORT)
        self.heartbeat_packet = heartbeat_packet or getattr(
            settings, 'TCP_SERVER_HEARTBEAT', DEFAULT_HEARTBEAT_PACKET
        )
        self.response_packets = response_packets or getattr(
            settings, 'TCP_SERVER_RESPONSES', DEFAULT_RESPONSE_PACKETS
        )

        # Response packet cycling
        self.response_cycle = itertools.cycle(enumerate(self.response_packets))
        self.cycle_lock = threading.Lock()

        # Server state
        self._running = False
        self._server_socket: socket.socket | None = None

        # Ensure indexes are created
        self._ensure_indexes()

        logger.info(
            f"TCP server initialized",
            extra={
                'host': self.host,
                'port': self.port,
                'heartbeat_length': len(self.heartbeat_packet),
                'response_count': len(self.response_packets),
            }
        )

    def _ensure_indexes(self) -> None:
        """Ensure MongoDB indexes are created."""
        try:
            SolarDataService.ensure_indexes()
        except Exception as e:
            logger.warning(
                f"Failed to ensure indexes (may not have MongoDB connection yet)",
                extra={'error': str(e)}
            )

    def _process_response(self, index: int, hex_response: str) -> list[float]:
        """
        Process the hex response and extract float values.

        Args:
            index: The response packet index (determines parsing).
            hex_response: The hex string response from the device.

        Returns:
            list: Extracted float values, or empty list on error.
        """
        if "0103" not in hex_response:
            logger.debug(f"Response missing '0103' marker: {hex_response[:50]}...")
            return []

        try:
            _, payload = hex_response.split("0103", 1)
            payload = payload[2:]  # Remove split residue (byte count)

            # Determine chunk size based on response index
            # index 2 uses 64-bit values (16 hex chars), others use 32-bit (8 hex chars)
            chunk_size = 16 if index == 2 else 8

            if len(payload) % chunk_size != 0:
                logger.warning(
                    f"Invalid payload length",
                    extra={
                        'payload_length': len(payload),
                        'expected_multiple_of': chunk_size,
                    }
                )
                return []

            chunks = [
                payload[i:i + chunk_size]
                for i in range(0, len(payload), chunk_size)
            ]

            converted_values = []
            for chunk in chunks:
                try:
                    # 32-bit float for index 0,1; 64-bit int for index 2
                    if chunk_size == 8:
                        value = struct.unpack('!f', bytes.fromhex(chunk))[0]
                    else:
                        value = struct.unpack('!q', bytes.fromhex(chunk))[0]
                    converted_values.append(float(value))
                except (struct.error, ValueError) as e:
                    logger.warning(
                        f"Data unpacking error",
                        extra={'chunk': chunk, 'error': str(e)}
                    )

            return converted_values

        except Exception as e:
            logger.error(
                f"Response processing error",
                extra={'hex_response': hex_response[:100], 'error': str(e)},
                exc_info=True,
            )
            return []

    def _store_data(self, data: dict[str, list[float]], client_id: str) -> str | None:
        """
        Store accumulated data in MongoDB.

        Args:
            data: Dict with response_0, response_1, response_2 keys.
            client_id: The client identifier (IP:port).

        Returns:
            Document ID if stored successfully, None otherwise.
        """
        if len(data) != 3:
            logger.warning(
                f"Incomplete data, skipping storage",
                extra={'client_id': client_id, 'data_keys': list(data.keys())}
            )
            return None

        current = data.get("response_0", [])
        power = data.get("response_1", [])
        energy_consumption = data.get("response_2", [])

        # Validate before storage
        is_valid, validation_result = validate_solar_data_input(
            client_id=client_id,
            current=current,
            power=power,
            energy_consumption=energy_consumption,
        )

        if not is_valid:
            logger.error(
                f"Solar data validation failed",
                extra={'client_id': client_id, 'error': validation_result}
            )
            return None

        # Store using service
        document_id = SolarDataService.store_solar_data(
            client_id=client_id,
            current=current,
            power=power,
            energy_consumption=energy_consumption,
            validate=False,  # Already validated above
        )

        if document_id:
            # Broadcast to WebSocket clients
            self._broadcast_to_websocket(
                client_id=client_id,
                current=current,
                power=power,
                energy_consumption=energy_consumption,
                document_id=document_id,
            )

        return document_id

    def _broadcast_to_websocket(
        self,
        client_id: str,
        current: list[float],
        power: list[float],
        energy_consumption: list[float],
        document_id: str,
    ) -> None:
        """Broadcast solar data to WebSocket clients."""
        try:
            _broadcast_executor.submit(
                self._do_broadcast,
                client_id,
                current,
                power,
                energy_consumption,
                document_id,
            )
        except Exception as e:
            logger.error(
                f"Failed to submit broadcast task",
                extra={'client_id': client_id, 'error': str(e)}
            )

    def _do_broadcast(
        self,
        client_id: str,
        current: list[float],
        power: list[float],
        energy_consumption: list[float],
        document_id: str,
    ) -> None:
        """Execute the WebSocket broadcast."""
        try:
            from apps.core.consumers import broadcast_solar_data_sync
            broadcast_solar_data_sync(
                client_id=client_id,
                current=current,
                power=power,
                energy_consumption=energy_consumption,
                document_id=document_id,
            )
        except ImportError:
            logger.debug("WebSocket broadcast not available (consumers not imported)")
        except Exception as e:
            logger.error(
                f"WebSocket broadcast failed",
                extra={'client_id': client_id, 'error': str(e)}
            )

    def handle_client(
        self,
        client_socket: socket.socket,
        addr: tuple[str, int],
    ) -> None:
        """
        Handle a single client connection.

        Args:
            client_socket: The client socket.
            addr: Client address tuple (ip, port).
        """
        client_id = f"{addr[0]}:{addr[1]}"
        accumulated_data: dict[str, list[float]] = {}

        logger.info(
            f"Client connected",
            extra={'client_id': client_id}
        )

        with client_socket:
            client_socket.settimeout(CLIENT_TIMEOUT)

            try:
                while self._running:
                    data = client_socket.recv(RECV_BUFFER_SIZE)
                    if not data:
                        logger.info(
                            f"Client disconnected (empty data)",
                            extra={'client_id': client_id}
                        )
                        break

                    logger.debug(
                        f"Data received",
                        extra={'client_id': client_id, 'data': data}
                    )

                    if data == self.heartbeat_packet:
                        # Get next response packet atomically
                        with self.cycle_lock:
                            index, response_packet = next(self.response_cycle)

                        # Send response
                        logger.debug(
                            f"Sending response",
                            extra={'client_id': client_id, 'response_index': index}
                        )
                        client_socket.sendall(response_packet)

                        # Wait for client response
                        try:
                            response = client_socket.recv(RECV_BUFFER_SIZE)
                            if not response:
                                logger.warning(
                                    f"Client disconnected after response",
                                    extra={'client_id': client_id}
                                )
                                break

                            hex_response = response.hex().upper()
                            logger.debug(
                                f"Response received",
                                extra={
                                    'client_id': client_id,
                                    'response_index': index,
                                    'hex_length': len(hex_response),
                                }
                            )

                            values = self._process_response(index, hex_response)
                            if values:
                                accumulated_data[f"response_{index}"] = values

                                # When all 3 responses received, store data
                                if len(accumulated_data) == 3:
                                    doc_id = self._store_data(accumulated_data, client_id)
                                    if doc_id:
                                        logger.info(
                                            f"Solar data stored",
                                            extra={
                                                'client_id': client_id,
                                                'document_id': doc_id,
                                            }
                                        )
                                    accumulated_data = {}

                        except socket.timeout:
                            logger.warning(
                                f"Timeout waiting for client response",
                                extra={'client_id': client_id}
                            )
                            break
                        except socket.error as e:
                            logger.warning(
                                f"Socket error waiting for response",
                                extra={'client_id': client_id, 'error': str(e)}
                            )
                            break
                    else:
                        logger.warning(
                            f"Unrecognized packet",
                            extra={'client_id': client_id, 'data': data}
                        )

            except socket.timeout:
                logger.warning(
                    f"Client timeout ({CLIENT_TIMEOUT}s inactivity)",
                    extra={'client_id': client_id}
                )
            except (socket.error, ConnectionResetError, BrokenPipeError) as e:
                logger.warning(
                    f"Connection lost",
                    extra={'client_id': client_id, 'error': str(e)}
                )
            except Exception as e:
                logger.error(
                    f"Error handling client",
                    extra={'client_id': client_id, 'error': str(e)},
                    exc_info=True,
                )

        logger.info(
            f"Client handler finished",
            extra={'client_id': client_id}
        )

    def start(self) -> None:
        """Start the TCP server."""
        self._running = True

        # Set up signal handlers for graceful shutdown
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)

        try:
            self._server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self._server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self._server_socket.bind((self.host, self.port))
            self._server_socket.listen(50)

            logger.info(
                f"TCP server listening",
                extra={'host': self.host, 'port': self.port}
            )

            while self._running:
                try:
                    # Set timeout so we can check _running flag periodically
                    self._server_socket.settimeout(1.0)
                    try:
                        client_socket, addr = self._server_socket.accept()
                    except socket.timeout:
                        continue

                    logger.info(
                        f"New connection",
                        extra={'client': f"{addr[0]}:{addr[1]}"}
                    )

                    # Handle each client in a daemon thread
                    thread = threading.Thread(
                        target=self.handle_client,
                        args=(client_socket, addr),
                        daemon=True,
                    )
                    thread.start()

                except OSError:
                    # Socket was closed
                    if self._running:
                        raise
                    break

        except Exception as e:
            logger.error(
                f"Server error",
                extra={'error': str(e)},
                exc_info=True,
            )
        finally:
            self.stop()

    def stop(self) -> None:
        """Stop the TCP server gracefully."""
        logger.info("TCP server stopping...")
        self._running = False

        if self._server_socket:
            try:
                self._server_socket.close()
            except Exception:
                pass
            self._server_socket = None

        logger.info("TCP server stopped")

    def _signal_handler(self, signum, frame) -> None:
        """Handle shutdown signals."""
        logger.info(f"Received signal {signum}, initiating shutdown...")
        self.stop()
        sys.exit(0)


def run_tcp_server(
    host: str | None = None,
    port: int | None = None,
) -> None:
    """
    Convenience function to run the TCP server.

    Args:
        host: Host address to bind to.
        port: Port number to listen on.
    """
    server = TCPSocketServer(host=host, port=port)
    server.start()
