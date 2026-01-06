"""
Django settings module selector.

Automatically loads the appropriate settings based on DJANGO_SETTINGS_MODULE
or ENVIRONMENT environment variable.

Usage:
    Set DJANGO_SETTINGS_MODULE=config.settings.development (or production/staging)
    Or set ENVIRONMENT=development (or production/staging)
"""

import os

# Determine environment
environment = os.environ.get('ENVIRONMENT', 'development').lower()

# Map environment to settings module
settings_map = {
    'development': 'config.settings.development',
    'dev': 'config.settings.development',
    'staging': 'config.settings.staging',
    'stage': 'config.settings.staging',
    'production': 'config.settings.production',
    'prod': 'config.settings.production',
}

# Set default settings module if not already set
if 'DJANGO_SETTINGS_MODULE' not in os.environ:
    os.environ.setdefault(
        'DJANGO_SETTINGS_MODULE',
        settings_map.get(environment, 'config.settings.development')
    )
