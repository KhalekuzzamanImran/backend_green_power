"""
Views for user authentication and management.
"""

import logging

from django.contrib.auth import get_user_model
from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_view
from rest_framework import generics, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from apps.core.email import EmailService
from apps.core.throttling import (
    ChangePasswordRateThrottle,
    EmailVerificationRateThrottle,
    LoginRateThrottle,
    PasswordResetRateThrottle,
    RegisterRateThrottle,
    TokenRefreshRateThrottle,
)

from .models import EmailVerificationToken, PasswordResetToken
from .serializers import (
    ChangePasswordSerializer,
    CustomTokenObtainPairSerializer,
    EmailVerificationConfirmSerializer,
    EmailVerificationRequestSerializer,
    LogoutSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    UserRegistrationSerializer,
    UserSerializer,
    UserUpdateSerializer,
)

User = get_user_model()
logger = logging.getLogger('apps.users')


@extend_schema(
    tags=['Auth'],
    summary='Login',
    description='Obtain JWT token pair (access + refresh) by providing email and password.',
    responses={
        200: OpenApiResponse(description='Login successful, returns tokens and user data'),
        401: OpenApiResponse(description='Invalid credentials'),
    },
)
class LoginView(TokenObtainPairView):
    """Obtain JWT token pair by providing credentials."""

    serializer_class = CustomTokenObtainPairSerializer
    throttle_classes = [LoginRateThrottle]

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)

        if response.status_code == status.HTTP_200_OK:
            logger.info(
                f"User logged in successfully",
                extra={'email': request.data.get('email')}
            )

        return response


@extend_schema(
    tags=['Auth'],
    summary='Refresh Token',
    description='Refresh access token using a valid refresh token.',
    responses={
        200: OpenApiResponse(description='Token refreshed successfully'),
        401: OpenApiResponse(description='Invalid or expired refresh token'),
    },
)
class TokenRefreshAPIView(TokenRefreshView):
    """Refresh access token using a valid refresh token."""

    throttle_classes = [TokenRefreshRateThrottle]


@extend_schema(
    tags=['Auth'],
    summary='Register',
    description='Create a new user account. Returns user data and JWT tokens.',
    responses={
        201: OpenApiResponse(description='Registration successful'),
        400: OpenApiResponse(description='Validation error'),
    },
)
class RegisterView(generics.CreateAPIView):
    """Register a new user account."""

    queryset = User.objects.all()
    serializer_class = UserRegistrationSerializer
    permission_classes = [AllowAny]
    throttle_classes = [RegisterRateThrottle]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()

        # Generate tokens for the new user
        refresh = RefreshToken.for_user(user)

        logger.info(
            f"New user registered",
            extra={'user_id': str(user.id), 'email': user.email}
        )

        return Response({
            'message': 'Registration successful.',
            'user': {
                'id': str(user.id),
                'email': user.email,
                'first_name': user.first_name,
                'last_name': user.last_name,
            },
            'tokens': {
                'access': str(refresh.access_token),
                'refresh': str(refresh),
            }
        }, status=status.HTTP_201_CREATED)


@extend_schema(
    tags=['Auth'],
    summary='Logout',
    description='Logout user by blacklisting the refresh token.',
    request=LogoutSerializer,
    responses={
        200: OpenApiResponse(description='Successfully logged out'),
        400: OpenApiResponse(description='Invalid token'),
        401: OpenApiResponse(description='Authentication required'),
    },
)
class LogoutView(APIView):
    """Logout user by blacklisting the refresh token."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()

        logger.info(
            f"User logged out",
            extra={'user_id': str(request.user.id)}
        )

        return Response(
            {'message': 'Successfully logged out.'},
            status=status.HTTP_200_OK
        )


@extend_schema_view(
    get=extend_schema(
        tags=['Users'],
        summary='Get Profile',
        description='Get the current authenticated user\'s profile.',
        responses={200: UserSerializer},
    ),
    put=extend_schema(
        tags=['Users'],
        summary='Update Profile',
        description='Update the current user\'s profile (full update).',
        request=UserUpdateSerializer,
        responses={200: UserSerializer},
    ),
    patch=extend_schema(
        tags=['Users'],
        summary='Partial Update Profile',
        description='Partially update the current user\'s profile.',
        request=UserUpdateSerializer,
        responses={200: UserSerializer},
    ),
)
class ProfileView(generics.RetrieveUpdateAPIView):
    """Get or update the current user's profile."""

    permission_classes = [IsAuthenticated]

    def get_object(self):
        return self.request.user

    def get_serializer_class(self):
        if self.request.method in ['PUT', 'PATCH']:
            return UserUpdateSerializer
        return UserSerializer


@extend_schema(
    tags=['Auth'],
    summary='Change Password',
    description='Change the current user\'s password.',
    request=ChangePasswordSerializer,
    responses={
        200: OpenApiResponse(description='Password changed successfully'),
        400: OpenApiResponse(description='Validation error (wrong current password or passwords don\'t match)'),
        401: OpenApiResponse(description='Authentication required'),
    },
)
class ChangePasswordView(APIView):
    """Change the current user's password."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [ChangePasswordRateThrottle]

    def post(self, request):
        serializer = ChangePasswordSerializer(
            data=request.data,
            context={'request': request}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()

        logger.info(
            f"User changed password",
            extra={'user_id': str(request.user.id)}
        )

        return Response(
            {'message': 'Password changed successfully.'},
            status=status.HTTP_200_OK
        )


@extend_schema(
    tags=['Auth'],
    summary='Verify Token',
    description='Verify if the current access token is valid and return user data.',
    responses={
        200: OpenApiResponse(description='Token is valid'),
        401: OpenApiResponse(description='Invalid or expired token'),
    },
)
class VerifyTokenView(APIView):
    """Verify if the current access token is valid."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        serializer = UserSerializer(request.user)
        return Response({
            'valid': True,
            'user': serializer.data
        })


@extend_schema(
    tags=['Auth'],
    summary='Request Password Reset',
    description='Request a password reset email. For security, always returns success even if email not found.',
    request=PasswordResetRequestSerializer,
    responses={
        200: OpenApiResponse(description='Password reset email sent (if account exists)'),
    },
)
class PasswordResetRequestView(APIView):
    """Request a password reset email."""

    permission_classes = [AllowAny]
    throttle_classes = [PasswordResetRateThrottle]

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # Only send email if user exists
        if hasattr(serializer, 'user'):
            user = serializer.user
            token = PasswordResetToken.create_for_user(user)

            # Send password reset email
            EmailService.send_password_reset_email(
                to_email=user.email,
                reset_token=token.token,
                user_name=user.get_short_name(),
            )

            logger.info(
                "Password reset requested",
                extra={'user_id': str(user.id), 'email': user.email}
            )

        # Always return success for security
        return Response({
            'message': 'If an account with that email exists, a password reset link has been sent.'
        }, status=status.HTTP_200_OK)


@extend_schema(
    tags=['Auth'],
    summary='Confirm Password Reset',
    description='Reset password using the token received via email.',
    request=PasswordResetConfirmSerializer,
    responses={
        200: OpenApiResponse(description='Password reset successfully'),
        400: OpenApiResponse(description='Invalid or expired token'),
    },
)
class PasswordResetConfirmView(APIView):
    """Reset password using a valid token."""

    permission_classes = [AllowAny]
    throttle_classes = [PasswordResetRateThrottle]

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()

        logger.info(
            "Password reset completed",
            extra={'user_id': str(user.id), 'email': user.email}
        )

        return Response({
            'message': 'Password has been reset successfully.'
        }, status=status.HTTP_200_OK)


@extend_schema(
    tags=['Auth'],
    summary='Request Email Verification',
    description='Request a new email verification link. For security, always returns success.',
    request=EmailVerificationRequestSerializer,
    responses={
        200: OpenApiResponse(description='Verification email sent (if applicable)'),
    },
)
class EmailVerificationRequestView(APIView):
    """Request a new email verification link."""

    permission_classes = [AllowAny]
    throttle_classes = [EmailVerificationRateThrottle]

    def post(self, request):
        serializer = EmailVerificationRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # Only send email if user exists and is not verified
        if hasattr(serializer, 'user') and not serializer.user.is_verified:
            user = serializer.user
            token = EmailVerificationToken.create_for_user(user)

            # Send verification email
            EmailService.send_email_verification(
                to_email=user.email,
                verification_token=token.token,
                user_name=user.get_short_name(),
            )

            logger.info(
                "Email verification requested",
                extra={'user_id': str(user.id), 'email': user.email}
            )

        # Always return success for security
        return Response({
            'message': 'If an unverified account with that email exists, a verification link has been sent.'
        }, status=status.HTTP_200_OK)


@extend_schema(
    tags=['Auth'],
    summary='Confirm Email Verification',
    description='Verify email using the token received via email.',
    request=EmailVerificationConfirmSerializer,
    responses={
        200: OpenApiResponse(description='Email verified successfully'),
        400: OpenApiResponse(description='Invalid or expired token'),
    },
)
class EmailVerificationConfirmView(APIView):
    """Verify email using a valid token."""

    permission_classes = [AllowAny]
    throttle_classes = [EmailVerificationRateThrottle]

    def post(self, request):
        serializer = EmailVerificationConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()

        # Send welcome email
        EmailService.send_welcome_email(
            to_email=user.email,
            user_name=user.get_short_name(),
        )

        logger.info(
            "Email verified successfully",
            extra={'user_id': str(user.id), 'email': user.email}
        )

        return Response({
            'message': 'Email verified successfully.'
        }, status=status.HTTP_200_OK)
