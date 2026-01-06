"""URL configuration for users app (authentication endpoints)."""

from django.urls import path

from . import views

app_name = 'users'

urlpatterns = [
    # Authentication
    path('login/', views.LoginView.as_view(), name='login'),
    path('register/', views.RegisterView.as_view(), name='register'),
    path('logout/', views.LogoutView.as_view(), name='logout'),
    path('refresh/', views.TokenRefreshAPIView.as_view(), name='token-refresh'),
    path('verify/', views.VerifyTokenView.as_view(), name='token-verify'),

    # Profile Management
    path('profile/', views.ProfileView.as_view(), name='profile'),
    path('change-password/', views.ChangePasswordView.as_view(), name='change-password'),

    # Password Reset
    path('password-reset/', views.PasswordResetRequestView.as_view(), name='password-reset-request'),
    path('password-reset/confirm/', views.PasswordResetConfirmView.as_view(), name='password-reset-confirm'),

    # Email Verification
    path('verify-email/', views.EmailVerificationRequestView.as_view(), name='email-verification-request'),
    path('verify-email/confirm/', views.EmailVerificationConfirmView.as_view(), name='email-verification-confirm'),
]
