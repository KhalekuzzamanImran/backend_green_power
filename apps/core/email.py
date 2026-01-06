"""
Email service for Green Power Backend.

Provides utilities for sending transactional emails.
"""

import logging
from typing import Any

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils.html import strip_tags

logger = logging.getLogger('apps.core.email')


class EmailService:
    """
    Service for sending transactional emails.

    Supports both HTML and plain text emails with template rendering.
    """

    @staticmethod
    def send_email(
        subject: str,
        to_email: str | list[str],
        template_name: str,
        context: dict[str, Any] | None = None,
        from_email: str | None = None,
    ) -> bool:
        """
        Send an email using a template.

        Args:
            subject: Email subject line.
            to_email: Recipient email address(es).
            template_name: Name of the template (without extension).
            context: Context data for template rendering.
            from_email: Sender email (defaults to DEFAULT_FROM_EMAIL).

        Returns:
            bool: True if email was sent successfully.
        """
        if context is None:
            context = {}

        # Add common context variables
        context.update({
            'site_name': 'Green Power',
            'site_url': settings.FRONTEND_URL if hasattr(settings, 'FRONTEND_URL') else 'http://localhost:3000',
        })

        if isinstance(to_email, str):
            to_email = [to_email]

        from_email = from_email or settings.DEFAULT_FROM_EMAIL

        try:
            # Render HTML template
            html_content = render_to_string(f'emails/{template_name}.html', context)
            text_content = strip_tags(html_content)

            # Create email message
            email = EmailMultiAlternatives(
                subject=subject,
                body=text_content,
                from_email=from_email,
                to=to_email,
            )
            email.attach_alternative(html_content, 'text/html')

            # Send email
            email.send(fail_silently=False)

            logger.info(
                f"Email sent successfully",
                extra={
                    'template': template_name,
                    'to': to_email,
                    'subject': subject,
                }
            )
            return True

        except Exception as e:
            logger.error(
                f"Failed to send email",
                extra={
                    'template': template_name,
                    'to': to_email,
                    'error': str(e),
                },
                exc_info=True,
            )
            return False

    @classmethod
    def send_password_reset_email(
        cls,
        to_email: str,
        reset_token: str,
        user_name: str = '',
    ) -> bool:
        """Send password reset email."""
        frontend_url = getattr(settings, 'FRONTEND_URL', 'http://localhost:3000')
        reset_url = f"{frontend_url}/reset-password?token={reset_token}"

        return cls.send_email(
            subject='Reset Your Password - Green Power',
            to_email=to_email,
            template_name='password_reset',
            context={
                'user_name': user_name or to_email,
                'reset_url': reset_url,
                'reset_token': reset_token,
                'expiry_hours': 24,
            },
        )

    @classmethod
    def send_email_verification(
        cls,
        to_email: str,
        verification_token: str,
        user_name: str = '',
    ) -> bool:
        """Send email verification email."""
        frontend_url = getattr(settings, 'FRONTEND_URL', 'http://localhost:3000')
        verify_url = f"{frontend_url}/verify-email?token={verification_token}"

        return cls.send_email(
            subject='Verify Your Email - Green Power',
            to_email=to_email,
            template_name='email_verification',
            context={
                'user_name': user_name or to_email,
                'verify_url': verify_url,
                'verification_token': verification_token,
                'expiry_hours': 48,
            },
        )

    @classmethod
    def send_welcome_email(
        cls,
        to_email: str,
        user_name: str = '',
    ) -> bool:
        """Send welcome email after successful registration."""
        return cls.send_email(
            subject='Welcome to Green Power!',
            to_email=to_email,
            template_name='welcome',
            context={
                'user_name': user_name or to_email,
            },
        )
