"""
Configuration package for Green Power Backend.

This module ensures Celery is loaded when Django starts.
"""

# Import Celery app so it's available when Django starts
from config.celery import app as celery_app

__all__ = ('celery_app',)
