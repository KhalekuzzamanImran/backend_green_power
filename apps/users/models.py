"""
User models for Green Power Backend.

Provides a custom User model with email-based authentication
and additional fields for enterprise use cases.
"""

import secrets
import uuid
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone


class UserManager(BaseUserManager):
    """Custom manager for the User model."""

    def create_user(
        self,
        email: str,
        password: str | None = None,
        **extra_fields,
    ):
        """
        Create and save a regular user.

        Args:
            email: User's email address (used as username).
            password: User's password.
            **extra_fields: Additional fields for the user.

        Returns:
            User: The created user instance.

        Raises:
            ValueError: If email is not provided.
        """
        if not email:
            raise ValueError('Users must have an email address')

        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(
        self,
        email: str,
        password: str,
        **extra_fields,
    ):
        """
        Create and save a superuser.

        Args:
            email: Superuser's email address.
            password: Superuser's password.
            **extra_fields: Additional fields.

        Returns:
            User: The created superuser instance.
        """
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('is_active', True)

        if extra_fields.get('is_staff') is not True:
            raise ValueError('Superuser must have is_staff=True.')
        if extra_fields.get('is_superuser') is not True:
            raise ValueError('Superuser must have is_superuser=True.')

        return self.create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """
    Custom User model with email-based authentication.

    Uses email instead of username for authentication.
    Includes additional fields for enterprise user management.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    email = models.EmailField(
        'email address',
        unique=True,
        max_length=255,
        db_index=True,
    )
    first_name = models.CharField(
        'first name',
        max_length=150,
        blank=True,
    )
    last_name = models.CharField(
        'last name',
        max_length=150,
        blank=True,
    )

    # Status fields
    is_active = models.BooleanField(
        'active',
        default=True,
        help_text='Designates whether this user should be treated as active.',
    )
    is_staff = models.BooleanField(
        'staff status',
        default=False,
        help_text='Designates whether the user can log into the admin site.',
    )
    is_verified = models.BooleanField(
        'verified',
        default=False,
        help_text='Designates whether the user has verified their email.',
    )

    # Timestamps
    date_joined = models.DateTimeField(
        'date joined',
        default=timezone.now,
    )
    last_login = models.DateTimeField(
        'last login',
        blank=True,
        null=True,
    )
    updated_at = models.DateTimeField(
        'updated at',
        auto_now=True,
    )

    # Metadata
    metadata = models.JSONField(
        'metadata',
        default=dict,
        blank=True,
        help_text='Additional user metadata stored as JSON.',
    )

    objects = UserManager()

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = []

    class Meta:
        verbose_name = 'user'
        verbose_name_plural = 'users'
        ordering = ['-date_joined']
        indexes = [
            models.Index(fields=['email']),
            models.Index(fields=['is_active', 'is_verified']),
            models.Index(fields=['date_joined']),
        ]

    def __str__(self) -> str:
        return self.email

    def get_full_name(self) -> str:
        """Return the user's full name."""
        full_name = f'{self.first_name} {self.last_name}'.strip()
        return full_name or self.email

    def get_short_name(self) -> str:
        """Return the user's first name or email."""
        return self.first_name or self.email.split('@')[0]

    @property
    def is_email_verified(self) -> bool:
        """Check if user's email is verified."""
        return self.is_verified


class BaseToken(models.Model):
    """Abstract base model for secure tokens."""

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )
    token = models.CharField(
        max_length=128,
        unique=True,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    used_at = models.DateTimeField(null=True, blank=True)
    is_used = models.BooleanField(default=False)

    class Meta:
        abstract = True

    @classmethod
    def generate_token(cls) -> str:
        """Generate a secure random token."""
        return secrets.token_urlsafe(64)

    def is_expired(self) -> bool:
        """Check if the token has expired."""
        raise NotImplementedError("Subclasses must implement is_expired()")

    def is_valid(self) -> bool:
        """Check if the token is valid (not used and not expired)."""
        return not self.is_used and not self.is_expired()

    def mark_as_used(self) -> None:
        """Mark the token as used."""
        self.is_used = True
        self.used_at = timezone.now()
        self.save(update_fields=['is_used', 'used_at'])


class PasswordResetToken(BaseToken):
    """Token for password reset requests."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='password_reset_tokens',
    )
    expires_at = models.DateTimeField()

    class Meta:
        verbose_name = 'password reset token'
        verbose_name_plural = 'password reset tokens'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['token']),
            models.Index(fields=['user', 'is_used']),
            models.Index(fields=['expires_at']),
        ]

    def __str__(self) -> str:
        return f"Password reset token for {self.user.email}"

    def save(self, *args, **kwargs):
        if not self.token:
            self.token = self.generate_token()
        if not self.expires_at:
            expiry_hours = getattr(settings, 'PASSWORD_RESET_TOKEN_EXPIRY_HOURS', 24)
            self.expires_at = timezone.now() + timedelta(hours=expiry_hours)
        super().save(*args, **kwargs)

    def is_expired(self) -> bool:
        """Check if the token has expired."""
        return timezone.now() > self.expires_at

    @classmethod
    def create_for_user(cls, user) -> 'PasswordResetToken':
        """Create a new password reset token for a user."""
        # Invalidate any existing unused tokens
        cls.objects.filter(user=user, is_used=False).update(is_used=True)
        return cls.objects.create(user=user)


class EmailVerificationToken(BaseToken):
    """Token for email verification."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='email_verification_tokens',
    )
    expires_at = models.DateTimeField()

    class Meta:
        verbose_name = 'email verification token'
        verbose_name_plural = 'email verification tokens'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['token']),
            models.Index(fields=['user', 'is_used']),
            models.Index(fields=['expires_at']),
        ]

    def __str__(self) -> str:
        return f"Email verification token for {self.user.email}"

    def save(self, *args, **kwargs):
        if not self.token:
            self.token = self.generate_token()
        if not self.expires_at:
            expiry_hours = getattr(settings, 'EMAIL_VERIFICATION_TOKEN_EXPIRY_HOURS', 48)
            self.expires_at = timezone.now() + timedelta(hours=expiry_hours)
        super().save(*args, **kwargs)

    def is_expired(self) -> bool:
        """Check if the token has expired."""
        return timezone.now() > self.expires_at

    @classmethod
    def create_for_user(cls, user) -> 'EmailVerificationToken':
        """Create a new email verification token for a user."""
        # Invalidate any existing unused tokens
        cls.objects.filter(user=user, is_used=False).update(is_used=True)
        return cls.objects.create(user=user)
