"""ChatService tests with Fake Gemini — no network."""

from __future__ import annotations

import pytest

from app.services.chat_service import ChatService
from tests.fakes.fake_gemini import FakeChat, FakeGeminiClient


@pytest.fixture()
def chat_service(sqlite_repo, monkeypatch):
    fake = FakeGeminiClient()

    def fake_ctor(*args, **kwargs):
        return fake

    monkeypatch.setattr("app.services.chat_service.GeminiClient", fake_ctor)
    monkeypatch.setattr("app.clients.gemini_client.GeminiClient", fake_ctor)
    service = ChatService(repository=sqlite_repo)
    service._fake = fake  # type: ignore[attr-defined]
    return service


@pytest.mark.asyncio
async def test_send_message_success(chat_service, sqlite_repo):
    entry = sqlite_repo.create(title="T")
    state = chat_service.init_bot_state(model="fake-model", conv_id=entry["id"])
    # Replace SDK objects with fakes explicitly
    fake = chat_service._fake
    state["gemini"] = fake
    state["client"] = fake
    state["chat"] = FakeChat()

    result = await chat_service.send_message_async(state, "Xin chào")
    assert result["ok"] is True
    assert "Fake Gemini" in result["answer"] or result["answer"]
    history = sqlite_repo.load_history(entry["id"])
    assert any(m["role"] == "user" for m in history)
    assert any(m["role"] == "model" for m in history)


@pytest.mark.asyncio
async def test_send_empty_message(chat_service, sqlite_repo):
    entry = sqlite_repo.create()
    state = {
        "conv_id": entry["id"],
        "model": "fake",
        "client": chat_service._fake,
        "gemini": chat_service._fake,
        "chat": FakeChat(),
    }
    result = await chat_service.send_message_async(state, "   ")
    assert result["ok"] is False
    assert "nội dung" in (result.get("error") or "").lower()


@pytest.mark.asyncio
async def test_send_api_failure(chat_service, sqlite_repo):
    entry = sqlite_repo.create()
    chat = FakeChat()
    chat.fail_with = RuntimeError("network down")
    state = {
        "conv_id": entry["id"],
        "model": "fake",
        "client": chat_service._fake,
        "gemini": chat_service._fake,
        "chat": chat,
    }
    result = await chat_service.send_message_async(state, "hello")
    assert result["ok"] is False
    assert "network down" in (result.get("error") or "")


@pytest.mark.asyncio
async def test_init_requires_conv_id(chat_service):
    with pytest.raises(RuntimeError, match="conversation"):
        chat_service.init_bot_state(conv_id=None)


@pytest.mark.asyncio
async def test_send_message_persists_history_after_key_rotation(
    chat_service, sqlite_repo, monkeypatch
):
    """Regression test for BUG-001.

    Lần gửi đầu tiên gặp lỗi quota (401/quota) trên key hiện tại; hệ thống
    rotate sang key mới và tạo state["chat"] MỚI để gửi lại thành công.
    Trước bản vá, history được trích xuất từ chat_obj CŨ (đã lấy trước khi
    failover chạy) nên tin nhắn vừa gửi bị mất khỏi self.repo.save_history().
    Bản vá đọc lại state["chat"] SAU khi failover hoàn tất.
    """

    class QuotaError(Exception):
        code = 401  # khớp ApiKeyManager.is_quota_or_auth_error

    entry = sqlite_repo.create(title="T")
    fake = chat_service._fake
    old_chat = FakeChat()
    old_chat.fail_with = QuotaError("Unauthenticated: 401 quota exceeded")

    # Đảm bảo có >= 2 "key" để _send_with_key_failover cho phép rotate.
    manager = type(
        "FakeKeyManager",
        (),
        {"key_count": lambda self: 2},
    )()
    monkeypatch.setattr(
        "app.services.chat_service.get_api_key_manager", lambda: manager
    )

    state = {
        "conv_id": entry["id"],
        "model": "fake-model",
        "client": fake,
        "gemini": fake,
        "chat": old_chat,
    }

    result = await chat_service.send_message_async(state, "Tin nhắn đầu tiên")

    assert result["ok"] is True
    # state["chat"] phải đã được thay bằng session MỚI (do rotate_key + create_chat)
    assert state["chat"] is not old_chat

    history = sqlite_repo.load_history(entry["id"])
    # Trước bản vá: history rỗng/thiếu vì trích từ old_chat (chưa từng gửi
    # thành công). Sau bản vá: phải chứa cả tin nhắn user lẫn câu trả lời model.
    assert any(m["role"] == "user" for m in history), (
        "Tin nhắn user bị mất sau key rotation — BUG-001 đã tái xuất hiện"
    )
    assert any(m["role"] == "model" for m in history), (
        "Câu trả lời model bị mất sau key rotation — BUG-001 đã tái xuất hiện"
    )
