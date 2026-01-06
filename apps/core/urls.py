"""URL configuration for core app."""

from django.urls import path

from . import views

app_name = 'core'

urlpatterns = [
    # Health check endpoints
    path('health/', views.HealthCheckView.as_view(), name='health'),
    path('health/ready/', views.ReadinessCheckView.as_view(), name='readiness'),
    path('health/live/', views.LivenessCheckView.as_view(), name='liveness'),
    path('system/info/', views.SystemInfoView.as_view(), name='system-info'),

    # Grid data API endpoints
    path('grid-data/', views.GridDataListView.as_view(), name='grid-data-list'),
    path('grid-data/latest/', views.GridDataLatestView.as_view(), name='grid-data-latest'),
    path('grid-data/topics/', views.GridDataTopicsView.as_view(), name='grid-data-topics'),
    path('grid-data/stats/', views.GridDataStatsView.as_view(), name='grid-data-stats'),
    path('grid-data/topic/<str:topic>/', views.GridDataByTopicView.as_view(), name='grid-data-by-topic'),
    path('grid-data/<str:id>/', views.GridDataDetailView.as_view(), name='grid-data-detail'),

    # Environment data API endpoints
    path('environment-data/', views.EnvironmentDataListView.as_view(), name='environment-data-list'),
    path('environment-data/latest/', views.EnvironmentDataLatestView.as_view(), name='environment-data-latest'),
    path('environment-data/stats/', views.EnvironmentDataStatsView.as_view(), name='environment-data-stats'),

    # Generator data API endpoints
    path('generator-data/', views.GeneratorDataListView.as_view(), name='generator-data-list'),
    path('generator-data/latest/', views.GeneratorDataLatestView.as_view(), name='generator-data-latest'),
    path('generator-data/stats/', views.GeneratorDataStatsView.as_view(), name='generator-data-stats'),

    # Solar data API endpoints (TCP server data)
    path('solar-data/', views.SolarDataListView.as_view(), name='solar-data-list'),
    path('solar-data/latest/', views.SolarDataLatestView.as_view(), name='solar-data-latest'),
    path('solar-data/today/', views.SolarDataTodayView.as_view(), name='solar-data-today'),
    path('solar-data/month/', views.SolarDataMonthView.as_view(), name='solar-data-month'),
    path('solar-data/stats/', views.SolarDataStatsView.as_view(), name='solar-data-stats'),
]
