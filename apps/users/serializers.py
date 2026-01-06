"""
Serializers for user authentication and management.
"""

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.tokens import RefreshToken

User = get_user_model()


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    """
    Custom JWT token serializer that includes additional user data in the response.
    """

    username_field = 'email'

    def validate(self, attrs):
        data = super().validate(attrs)

        # Add custom claims to response (not the token)
        data['user'] = {
            'id': str(self.user.id),
            'email': self.user.email,
            'first_name': self.user.first_name,
            'last_name': self.user.last_name,
            'is_verified': self.user.is_verified,
        }

        return data

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)

        # Add custom claims to the token
        token['email'] = user.email
        token['is_verified'] = user.is_verified

        return token


class UserRegistrationSerializer(serializers.ModelSerializer):
    """
    Serializer for user registration.
    """

    password = serializers.CharField(
        write_only=True,
        required=True,
        validators=[validate_password],
        style={'input_type': 'password'},
    )
    password_confirm = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'},
    )

    class Meta:
        model = User
        fields = (
            'email',
            'password',
            'password_confirm',
            'first_name',
            'last_name',
        )
        extra_kwargs = {
            'first_name': {'required': False},
            'last_name': {'required': False},
        }

    def validate(self, attrs):
        if attrs['password'] != attrs['password_confirm']:
            raise serializers.ValidationError({
                'password_confirm': "Passwords do not match."
            })
        return attrs

    def create(self, validated_data):
        validated_data.pop('password_confirm')
        user = User.objects.create_user(**validated_data)
        return user


class UserSerializer(serializers.ModelSerializer):
    """
    Serializer for user profile data.
    """

    full_name = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            'id',
            'email',
            'first_name',
            'last_name',
            'full_name',
            'is_active',
            'is_verified',
            'date_joined',
            'last_login',
        )
        read_only_fields = (
            'id',
            'email',
            'is_active',
            'is_verified',
            'date_joined',
            'last_login',
        )

    def get_full_name(self, obj) -> str:
        return obj.get_full_name()


class UserUpdateSerializer(serializers.ModelSerializer):
    """
    Serializer for updating user profile.
    """

    class Meta:
        model = User
        fields = (
            'first_name',
            'last_name',
        )


class ChangePasswordSerializer(serializers.Serializer):
    """
    Serializer for password change.
    """

    old_password = serializers.CharField(
        required=True,
        write_only=True,
        style={'input_type': 'password'},
    )
    new_password = serializers.CharField(
        required=True,
        write_only=True,
        validators=[validate_password],
        style={'input_type': 'password'},
    )
    new_password_confirm = serializers.CharField(
        required=True,
        write_only=True,
        style={'input_type': 'password'},
    )

    def validate_old_password(self, value):
        user = self.context['request'].user
        if not user.check_password(value):
            raise serializers.ValidationError("Current password is incorrect.")
        return value

    def validate(self, attrs):
        if attrs['new_password'] != attrs['new_password_confirm']:
            raise serializers.ValidationError({
                'new_password_confirm': "New passwords do not match."
            })
        return attrs

    def save(self, **kwargs):
        user = self.context['request'].user
        user.set_password(self.validated_data['new_password'])
        user.save()
        return user


class LogoutSerializer(serializers.Serializer):
    """
    Serializer for logout (token blacklisting).
    """

    refresh = serializers.CharField(required=True)

    def validate(self, attrs):
        self.token = attrs['refresh']
        return attrs

    def save(self, **kwargs):
        try:
            token = RefreshToken(self.token)
            token.blacklist()
        except Exception as e:
            raise serializers.ValidationError({'refresh': str(e)})


class PasswordResetRequestSerializer(serializers.Serializer):
    """
    Serializer for requesting a password reset.
    """

    email = serializers.EmailField(required=True)

    def validate_email(self, value):
        """Validate that the email exists."""
        try:
            self.user = User.objects.get(email=value.lower())
        except User.DoesNotExist:
            # Don't reveal if email exists for security
            pass
        return value.lower()


class PasswordResetConfirmSerializer(serializers.Serializer):
    """
    Serializer for confirming password reset with token.
    """

    token = serializers.CharField(required=True)
    new_password = serializers.CharField(
        required=True,
        write_only=True,
        validators=[validate_password],
        style={'input_type': 'password'},
    )
    new_password_confirm = serializers.CharField(
        required=True,
        write_only=True,
        style={'input_type': 'password'},
    )

    def validate(self, attrs):
        if attrs['new_password'] != attrs['new_password_confirm']:
            raise serializers.ValidationError({
                'new_password_confirm': "Passwords do not match."
            })
        return attrs

    def validate_token(self, value):
        """Validate the reset token."""
        from .models import PasswordResetToken

        try:
            self.reset_token = PasswordResetToken.objects.select_related('user').get(
                token=value,
                is_used=False,
            )
        except PasswordResetToken.DoesNotExist:
            raise serializers.ValidationError("Invalid or expired reset token.")

        if self.reset_token.is_expired():
            raise serializers.ValidationError("Reset token has expired.")

        return value

    def save(self, **kwargs):
        """Reset the user's password."""
        user = self.reset_token.user
        user.set_password(self.validated_data['new_password'])
        user.save()
        self.reset_token.mark_as_used()
        return user


class EmailVerificationRequestSerializer(serializers.Serializer):
    """
    Serializer for requesting email verification resend.
    """

    email = serializers.EmailField(required=True)

    def validate_email(self, value):
        """Validate that the email exists and is not already verified."""
        try:
            self.user = User.objects.get(email=value.lower())
            if self.user.is_verified:
                raise serializers.ValidationError("Email is already verified.")
        except User.DoesNotExist:
            # Don't reveal if email exists for security
            pass
        return value.lower()


class EmailVerificationConfirmSerializer(serializers.Serializer):
    """
    Serializer for confirming email verification.
    """

    token = serializers.CharField(required=True)

    def validate_token(self, value):
        """Validate the verification token."""
        from .models import EmailVerificationToken

        try:
            self.verification_token = EmailVerificationToken.objects.select_related('user').get(
                token=value,
                is_used=False,
            )
        except EmailVerificationToken.DoesNotExist:
            raise serializers.ValidationError("Invalid or expired verification token.")

        if self.verification_token.is_expired():
            raise serializers.ValidationError("Verification token has expired.")

        if self.verification_token.user.is_verified:
            raise serializers.ValidationError("Email is already verified.")

        return value

    def save(self, **kwargs):
        """Mark the user's email as verified."""
        user = self.verification_token.user
        user.is_verified = True
        user.save(update_fields=['is_verified'])
        self.verification_token.mark_as_used()
        return user
