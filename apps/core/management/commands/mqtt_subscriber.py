"""
Django management command to run the MQTT subscriber.

Usage:
    python manage.py mqtt_subscriber
    python manage.py mqtt_subscriber --broker localhost --port 1883
"""

from django.core.management.base import BaseCommand

from apps.core.mqtt import MQTTSubscriber


class Command(BaseCommand):
    """Management command to run the MQTT subscriber service."""

    help = 'Run the MQTT subscriber to receive messages from the broker'

    def add_arguments(self, parser):
        """Add command line arguments."""
        parser.add_argument(
            '--broker',
            type=str,
            help='MQTT broker hostname (overrides settings)',
        )
        parser.add_argument(
            '--port',
            type=int,
            help='MQTT broker port (overrides settings)',
        )
        parser.add_argument(
            '--username',
            type=str,
            help='MQTT username (overrides settings)',
        )
        parser.add_argument(
            '--password',
            type=str,
            help='MQTT password (overrides settings)',
        )
        parser.add_argument(
            '--topics',
            type=str,
            nargs='+',
            help='Topics to subscribe to (overrides settings)',
        )
        parser.add_argument(
            '--client-id',
            type=str,
            help='MQTT client ID (overrides settings)',
        )

    def handle(self, *args, **options):
        """Execute the command."""
        self.stdout.write(self.style.SUCCESS('Starting MQTT Subscriber...'))

        # Build kwargs from command line options
        kwargs = {}
        if options['broker']:
            kwargs['broker'] = options['broker']
        if options['port']:
            kwargs['port'] = options['port']
        if options['username']:
            kwargs['username'] = options['username']
        if options['password']:
            kwargs['password'] = options['password']
        if options['topics']:
            kwargs['topics'] = options['topics']
        if options['client_id']:
            kwargs['client_id'] = options['client_id']

        try:
            subscriber = MQTTSubscriber(**kwargs)
            subscriber.start()
        except KeyboardInterrupt:
            self.stdout.write(self.style.WARNING('\nShutting down...'))
        except Exception as e:
            self.stdout.write(self.style.ERROR(f'Error: {e}'))
            raise
