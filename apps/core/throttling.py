"""
Custom throttling classes for Green Power Backend.

Provides rate limiting for sensitive endpoints to prevent abuse.
"""

from rest_framework.throttling import AnonRateThrottle, UserRateThrottle


class LoginRateThrottle(AnonRateThrottle):
    """
    Rate limit for login attempts.

    Strict limit to prevent brute force attacks.
    """

    scope = 'login'


class RegisterRateThrottle(AnonRateThrottle):
    """
    Rate limit for registration attempts.

    Prevents automated account creation.
    """

    scope = 'register'


class PasswordResetRateThrottle(AnonRateThrottle):
    """
    Rate limit for password reset requests.

    Prevents email bombing and enumeration attacks.
    """

    scope = 'password_reset'


class EmailVerificationRateThrottle(AnonRateThrottle):
    """
    Rate limit for email verification requests.

    Prevents email bombing.
    """

    scope = 'email_verification'


class TokenRefreshRateThrottle(UserRateThrottle):
    """
    Rate limit for token refresh requests.

    Prevents token refresh abuse.
    """

    scope = 'token_refresh'


class ChangePasswordRateThrottle(UserRateThrottle):
    """
    Rate limit for password change requests.

    Prevents password change abuse by authenticated users.
    """

    scope = 'change_password'


class BurstRateThrottle(AnonRateThrottle):
    """
    Burst rate limit for general API access.

    Short-term burst protection.
    """

    scope = 'burst'


class SustainedRateThrottle(AnonRateThrottle):
    """
    Sustained rate limit for general API access.

    Long-term sustained protection.
    """

    scope = 'sustained'
