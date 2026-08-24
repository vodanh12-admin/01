"""Unit tests for ApiKeyManager."""

from __future__ import annotations

import json

import pytest

from app.core.api_key_manager import ApiKeyManager


@pytest.fixture()
def manager(tmp_path, monkeypatch):
    keys_file = tmp_path / "user_api_keys.json"
    monkeypatch.setattr("app.core.api_key_manager.USER_KEYS_FILE", keys_file)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEYS", raising=False)
    m = ApiKeyManager()
    return m, keys_file


def test_set_and_get_keys(manager):
    m, keys_file = manager
    cleaned = m.set_keys(["  a  ", "b", "a", ""], persist=True)
    assert cleaned == ["a", "b"]
    assert m.get_keys() == ["a", "b"]
    assert keys_file.is_file()
    data = json.loads(keys_file.read_text(encoding="utf-8"))
    assert data["keys"] == ["a", "b"]


def test_rotate_circular(manager):
    m, _ = manager
    m.set_keys(["k1", "k2", "k3"], persist=False)
    assert m.current_key() == "k1"
    assert m.rotate() == "k2"
    assert m.rotate() == "k3"
    assert m.rotate() == "k1"


def test_is_quota_error():
    assert ApiKeyManager.is_quota_or_auth_error(Exception("429 Resource exhausted"))
    assert ApiKeyManager.is_quota_or_auth_error(Exception("quota exceeded"))
    assert not ApiKeyManager.is_quota_or_auth_error(Exception("syntax error"))


def test_mask_key(manager):
    m, _ = manager
    m.set_keys(["AIzaSyABCDEFGHIJKLMNOP"], persist=False)
    masked = m.mask_key()
    assert "…" in masked or "..." in masked
