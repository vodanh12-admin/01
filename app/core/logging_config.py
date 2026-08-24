"""
Centralized logging configuration.

Usage:
    from app.core.logging_config import get_logger
    logger = get_logger(__name__)
    logger.info("message")
"""

from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_LOG_DIR = _PROJECT_ROOT / "logs"
_CONFIGURED = False

# Patterns that must never appear in log messages
_SENSITIVE_PATTERNS = (
    "AIza",  # Google API key prefix
    "sk-",
    "Bearer ",
    "api_key=",
    "apikey=",
    "password=",
    "token=",
)


class _RedactFilter(logging.Filter):
    """Best-effort redaction of secrets in log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
            for pattern in _SENSITIVE_PATTERNS:
                if pattern in msg:
                    record.msg = "[REDACTED — possible secret in log message]"
                    record.args = ()
                    break
        except Exception as exc:
            # Không dùng logger ở đây để tránh đệ quy qua chính filter này;
            # in ra stderr là đủ vì đây là fallback hiếm khi xảy ra.
            import sys

            print(f"[_RedactFilter] redaction check failed: {exc}", file=sys.stderr)
        return True


def setup_logging(
    level: str | int | None = None,
    log_to_file: bool = True,
) -> None:
    """Configure root logger once. Safe to call multiple times."""
    global _CONFIGURED
    if _CONFIGURED:
        return

    if level is None:
        level_name = os.getenv("LOG_LEVEL", "INFO").upper()
        level = getattr(logging, level_name, logging.INFO)

    root = logging.getLogger()
    root.setLevel(level)

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Console
    console = logging.StreamHandler(sys.stderr)
    console.setLevel(level)
    console.setFormatter(formatter)
    console.addFilter(_RedactFilter())
    root.addHandler(console)

    # Rotating file
    if log_to_file:
        try:
            _LOG_DIR.mkdir(parents=True, exist_ok=True)
            file_handler = RotatingFileHandler(
                _LOG_DIR / "app.log",
                maxBytes=5 * 1024 * 1024,  # 5 MB
                backupCount=5,
                encoding="utf-8",
            )
            file_handler.setLevel(level)
            file_handler.setFormatter(formatter)
            file_handler.addFilter(_RedactFilter())
            root.addHandler(file_handler)
        except OSError:
            # Cannot create log dir — continue with console only
            pass

    _CONFIGURED = True


def get_logger(name: str) -> logging.Logger:
    """Return a named logger. Ensures logging is configured."""
    if not _CONFIGURED:
        setup_logging()
    return logging.getLogger(name)
