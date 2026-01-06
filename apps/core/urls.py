"""URL configuration for core app."""

from django.urls import path

from . import views

app_name = 'core'

urlpatterns = [
    path('health/', views.HealthCheckView.as_view(), name='health'),
    path('health/ready/', views.ReadinessCheckView.as_view(), name='readiness'),
    path('health/live/', views.LivenessCheckView.as_view(), name='liveness'),
    path('system/info/', views.SystemInfoView.as_view(), name='system-info'),
]
