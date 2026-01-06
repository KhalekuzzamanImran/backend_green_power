"""
Staging settings for Green Power Backend.

These settings mirror production but with some relaxations for testing.
"""

from .production import *  # noqa: F401, F403

# =============================================================================
# CORE SETTINGS
# =============================================================================

DEBUG = env.bool('DEBUG', default=False)

# =============================================================================
# SECURITY ADJUSTMENTS FOR STAGING
# =============================================================================

# Allow some flexibility for testing
SECURE_SSL_REDIRECT = env.bool('SECURE_SSL_REDIRECT', default=True)

# =============================================================================
# LOGGING (Staging)
# =============================================================================

# More verbose logging for debugging issues
LOGGING['loggers']['apps']['level'] = 'DEBUG'

# =============================================================================
# THROTTLE RATES (Staging)
# =============================================================================

# Higher limits for testing
REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'] = {
    'anon': '200/hour',
    'user': '5000/hour',
}
