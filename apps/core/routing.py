"""
WebSocket URL routing for Green Power Backend.
"""

from django.urls import path

from . import consumers

websocket_urlpatterns = [
    # Grid data real-time updates
    path('ws/grid-data/', consumers.GridDataConsumer.as_asgi()),
    # Solar data real-time updates
    path('ws/solar-data/', consumers.SolarDataConsumer.as_asgi()),
]
