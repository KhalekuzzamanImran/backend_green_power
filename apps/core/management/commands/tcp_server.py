"""
Django management command to run the TCP socket server.

Usage:
    python manage.py tcp_server
    python manage.py tcp_server --host 0.0.0.0 --port 6000
"""

from django.core.management.base import BaseCommand

from apps.core.tcp_server import TCPSocketServer


class Command(BaseCommand):
    """Management command to run the TCP socket server service."""

    help = 'Run the TCP socket server to receive solar/inverter data from devices'

    def add_arguments(self, parser):
        """Add command line arguments."""
        parser.add_argument(
            '--host',
            type=str,
            default='0.0.0.0',
            help='Host address to bind to (default: 0.0.0.0)',
        )
        parser.add_argument(
            '--port',
            type=int,
            default=6000,
            help='Port number to listen on (default: 6000)',
        )

    def handle(self, *args, **options):
        """Execute the command."""
        host = options['host']
        port = options['port']

        self.stdout.write(
            self.style.SUCCESS(f'Starting TCP Server on {host}:{port}...')
        )

        try:
            server = TCPSocketServer(host=host, port=port)
            server.start()
        except KeyboardInterrupt:
            self.stdout.write(self.style.WARNING('\nShutting down...'))
        except Exception as e:
            self.stdout.write(self.style.ERROR(f'Error: {e}'))
            raise
