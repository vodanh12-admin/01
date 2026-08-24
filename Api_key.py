"""
Compatibility module for Gemini API keys.

Legacy code imports:
    from Api_key import GEMINI_API_KEYS
    import Api_key

This module loads keys from ApiKeyManager (UI + environment).
No secrets are stored in source code.

Priority:
  1. Keys saved from UI (data/user_api_keys.json)
  2. GEMINI_API_KEY (single)
  3. GEMINI_API_KEYS (comma-separated)
  4. Empty list (caller must handle missing key gracefully)
"""

from __future__ import annotations

import os
from pathlib import Path

# Load .env if python-dotenv is available (optional dependency)
_env_path = Path(__file__).resolve().parent / ".env"
try:
    from dotenv import load_dotenv

    load_dotenv(_env_path, override=False)
except ImportError:
    # Fallback: simple .env parser if dotenv not installed
    if _env_path.is_file():
        try:
            with _env_path.open(encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    key, _, value = line.partition("=")
                    key = key.strip()
                    value = value.strip().strip('"').strip("'")
                    if key and key not in os.environ:
                        os.environ[key] = value
        except OSError:
            pass


def _collect_keys() -> list[str]:
    try:
        from app.core.api_key_manager import get_api_key_manager

        return get_api_key_manager().get_keys()
    except Exception:
        # Fallback thuần env khi app chưa sẵn sàng
        keys: list[str] = []
        single = os.getenv("GEMINI_API_KEY", "").strip()
        if single:
            keys.append(single)
        multi = os.getenv("GEMINI_API_KEYS", "").strip()
        if multi:
            for part in multi.split(","):
                part = part.strip()
                if part and part not in keys:
                    keys.append(part)
        return keys


# Public API expected by existing modules
GEMINI_API_KEYS: list[str] = _collect_keys()


def get_gemini_api_keys() -> list[str]:
    """Return a fresh copy of configured Gemini API keys."""
    return list(_collect_keys())


def has_gemini_key() -> bool:
    return bool(_collect_keys())
