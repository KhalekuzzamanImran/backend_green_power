"""
Development settings for Green Power Backend.

These settings are optimized for local development and debugging.
NEVER use these settings in production!
"""

from .base import *  # noqa: F401, F403

# =============================================================================
# CORE SETTINGS
# =============================================================================

DEBUG = True

ALLOWED_HOSTS = ['localhost', '127.0.0.1', '0.0.0.0', '*']

# =============================================================================
# DEVELOPMENT APPS
# =============================================================================

INSTALLED_APPS += [
    'django_extensions',
]

# =============================================================================
# DATABASE CONFIGURATION (Development)
# =============================================================================

# Option to use SQLite for quick local development without PostgreSQL
if env.bool('USE_SQLITE', default=False):
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }
else:
    # Use connection pooling with reasonable defaults for development
    DATABASES['default']['CONN_MAX_AGE'] = 60
    DATABASES['default']['OPTIONS'] = {
        'connect_timeout': 10,
    }

# =============================================================================
# CACHE CONFIGURATION (Development)
# =============================================================================

# Option to use local memory cache for development if Redis is not available
if env.bool('USE_LOCAL_CACHE', default=False):
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
            'LOCATION': 'unique-snowflake',
        }
    }
    SESSION_ENGINE = 'django.contrib.sessions.backends.db'

# =============================================================================
# EMAIL CONFIGURATION (Development)
# =============================================================================

EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'

# =============================================================================
# CORS SETTINGS (Development)
# =============================================================================

CORS_ALLOW_ALL_ORIGINS = True

# =============================================================================
# DJANGO REST FRAMEWORK (Development)
# =============================================================================

REST_FRAMEWORK['DEFAULT_RENDERER_CLASSES'] = [
    'rest_framework.renderers.JSONRenderer',
    'rest_framework.renderers.BrowsableAPIRenderer',
]

# Enable throttling in development (can be disabled with DISABLE_THROTTLING=True)
if env.bool('DISABLE_THROTTLING', default=False):
    REST_FRAMEWORK['DEFAULT_THROTTLE_CLASSES'] = []
    REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'] = {}
else:
    # Use more lenient rates for development testing
    REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'] = {
        # Default rates (more lenient for development)
        'anon': '1000/hour',
        'user': '5000/hour',

        # Auth endpoint rates (still enforce limits but higher)
        'login': '20/minute',           # 20 login attempts per minute
        'register': '10/hour',          # 10 registrations per hour per IP
        'password_reset': '10/hour',    # 10 password reset requests per hour
        'email_verification': '10/hour',  # 10 verification emails per hour
        'token_refresh': '100/hour',    # 100 token refreshes per hour
        'change_password': '20/hour',   # 20 password changes per hour

        # Burst protection (higher for development)
        'burst': '200/minute',
        'sustained': '5000/day',
    }

# =============================================================================
# SECURITY SETTINGS (Development - Relaxed)
# =============================================================================

# These are intentionally relaxed for development
SECURE_SSL_REDIRECT = False
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
SECURE_BROWSER_XSS_FILTER = False
SECURE_CONTENT_TYPE_NOSNIFF = False

# =============================================================================
# LOGGING (Development)
# =============================================================================

LOGGING['handlers']['console']['level'] = 'DEBUG'

# Keep Django's internal logging at INFO to reduce noise
# (autoreload, template rendering, etc. produce verbose DEBUG output)
LOGGING['loggers']['django']['level'] = 'INFO'

# Application-level logging at DEBUG for development
LOGGING['loggers']['apps']['level'] = 'DEBUG'

# Silence noisy Django internal loggers
LOGGING['loggers']['django.utils.autoreload'] = {
    'handlers': ['console'],
    'level': 'WARNING',
    'propagate': False,
}

LOGGING['loggers']['django.template'] = {
    'handlers': ['console'],
    'level': 'WARNING',
    'propagate': False,
}

# Add SQL query logging for development (enable with LOG_SQL=True)
LOGGING['loggers']['django.db.backends'] = {
    'handlers': ['console'],
    'level': 'DEBUG' if env.bool('LOG_SQL', default=False) else 'INFO',
    'propagate': False,
}

# =============================================================================
# DEBUG TOOLBAR (Optional)
# =============================================================================

if env.bool('ENABLE_DEBUG_TOOLBAR', default=False):
    INSTALLED_APPS += ['debug_toolbar']
    MIDDLEWARE.insert(0, 'debug_toolbar.middleware.DebugToolbarMiddleware')
    INTERNAL_IPS = ['127.0.0.1', 'localhost']

# =============================================================================
# CELERY (Development)
# =============================================================================

# Run Celery tasks synchronously in development for easier debugging
CELERY_TASK_ALWAYS_EAGER = env.bool('CELERY_EAGER', default=True)
CELERY_TASK_EAGER_PROPAGATES = True
