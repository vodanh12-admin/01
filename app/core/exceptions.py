"""
Application exception hierarchy.

UI layers should catch AppError (or subclasses) and show friendly messages.
Full traceback is always logged.
"""

from __future__ import annotations


class AppError(Exception):
    """Base application error. User-facing message is `str(self)`."""

    def __init__(self, message: str, *, details: str | None = None):
        super().__init__(message)
        self.details = details


class ConfigurationError(AppError):
    """Missing or invalid configuration (API key, path, setting)."""


class NetworkError(AppError):
    """Network / connectivity failure."""


class APIError(AppError):
    """External API returned an error (4xx/5xx, invalid response)."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        details: str | None = None,
    ):
        super().__init__(message, details=details)
        self.status_code = status_code


class ValidationError(AppError):
    """Invalid user input or file."""


class StorageError(AppError):
    """Persistence failure (JSON/SQLite/filesystem)."""


class AuthenticationError(AppError):
    """Missing or invalid credentials."""


class ModuleError(AppError):
    """Error originating from a feature module."""
