"""
Custom logging utilities for Green Power Backend.

Provides JSON formatter and other logging utilities for
structured logging in production environments.
"""

import json
import logging
import traceback
from datetime import datetime, timezone
from typing import Any


class JsonFormatter(logging.Formatter):
    """
    Custom JSON formatter for structured logging.

    Outputs log records as JSON objects for easy parsing
    by log aggregation tools (ELK, CloudWatch, etc.).
    """

    def __init__(
        self,
        *args,
        include_extra: bool = True,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self.include_extra = include_extra

    def format(self, record: logging.LogRecord) -> str:
        """Format the log record as JSON."""
        log_data: dict[str, Any] = {
            'timestamp': datetime.now(timezone.utc).isoformat(),
            'level': record.levelname,
            'logger': record.name,
            'message': record.getMessage(),
            'module': record.module,
            'function': record.funcName,
            'line': record.lineno,
        }

        # Add process and thread info
        log_data['process'] = {
            'id': record.process,
            'name': record.processName,
        }
        log_data['thread'] = {
            'id': record.thread,
            'name': record.threadName,
        }

        # Add exception info if present
        if record.exc_info:
            log_data['exception'] = {
                'type': record.exc_info[0].__name__ if record.exc_info[0] else None,
                'message': str(record.exc_info[1]) if record.exc_info[1] else None,
                'traceback': traceback.format_exception(*record.exc_info),
            }

        # Add extra fields from the record
        if self.include_extra:
            extra_fields = {}
            for key, value in record.__dict__.items():
                if key not in {
                    'name', 'msg', 'args', 'created', 'filename', 'funcName',
                    'levelname', 'levelno', 'lineno', 'module', 'msecs',
                    'pathname', 'process', 'processName', 'relativeCreated',
                    'stack_info', 'exc_info', 'exc_text', 'thread', 'threadName',
                    'message', 'taskName',
                }:
                    extra_fields[key] = value

            if extra_fields:
                log_data['extra'] = extra_fields

        return json.dumps(log_data, default=str)


class LevelFilter(logging.Filter):
    """
    Filter that only allows records with a specific log level.

    Use this to route specific log levels to specific handlers.
    For example, INFO logs only go to info.log, WARNING only to warning.log.
    """

    def __init__(self, level: str = 'INFO', name: str = ''):
        super().__init__(name)
        self.level = getattr(logging, level.upper(), logging.INFO)

    def filter(self, record: logging.LogRecord) -> bool:
        """Only allow records with exactly the specified level."""
        return record.levelno == self.level


class LevelRangeFilter(logging.Filter):
    """
    Filter that allows records within a specific level range.

    Useful for capturing all logs at or above a certain level.
    For example, ERROR and CRITICAL logs go to error.log.
    """

    def __init__(
        self,
        min_level: str = 'ERROR',
        max_level: str | None = None,
        name: str = '',
    ):
        super().__init__(name)
        self.min_level = getattr(logging, min_level.upper(), logging.ERROR)
        self.max_level = (
            getattr(logging, max_level.upper(), logging.CRITICAL)
            if max_level else logging.CRITICAL
        )

    def filter(self, record: logging.LogRecord) -> bool:
        """Allow records within the specified level range."""
        return self.min_level <= record.levelno <= self.max_level


class RequestContextFilter(logging.Filter):
    """
    Logging filter that adds request context to log records.

    Useful for adding request_id, user_id, etc. to all logs
    within a request context.
    """

    def __init__(self, name: str = '', default_value: str = '-'):
        super().__init__(name)
        self.default_value = default_value

    def filter(self, record: logging.LogRecord) -> bool:
        """Add request context attributes to the record."""
        # These can be set by middleware
        if not hasattr(record, 'request_id'):
            record.request_id = self.default_value
        if not hasattr(record, 'user_id'):
            record.user_id = self.default_value
        if not hasattr(record, 'ip_address'):
            record.ip_address = self.default_value

        return True


def get_logger(name: str) -> logging.Logger:
    """
    Get a logger with the given name.

    This is a convenience function that ensures consistent
    logger naming across the application.

    Args:
        name: The logger name (typically __name__).

    Returns:
        A configured logger instance.
    """
    return logging.getLogger(name)
