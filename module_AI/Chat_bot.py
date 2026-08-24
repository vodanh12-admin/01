"""
Deprecated compatibility layer for Chat Bot.

Public API is stable for:
  - ui.main_ui  → build_chatbot_ui
  - module_AI.AI_Waifu → async helpers, conversation helpers, AVAILABLE_MODELS

Implementation currently lives in:
  app.ui.chatbot_view
  app.controllers.chat_controller
  app.services.chat_service
  app.repositories.conversation_repository
  app.clients.gemini_client
  app.ai.*
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

project_root = Path(__file__).resolve().parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

# ---------------------------------------------------------------------------
# Constants (re-export)
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Client / keys
# ---------------------------------------------------------------------------
from app.clients.gemini_client import (
    GeminiClient,
    build_content_history,
)
from app.core.constants import (
    AVAILABLE_MODELS,
    DEFAULT_MODEL,
    MAX_RETRIES,
    SYSTEM_INSTRUCTION,
)
from app.ai.async_runtime import start_async_loop, submit_coroutine

# ---------------------------------------------------------------------------
# Repository helpers
# ---------------------------------------------------------------------------
from app.repositories.conversation_repository import (
    get_conversation_repository,
)

_repo = get_conversation_repository()


def load_conversations_index():
    return _repo.load_index()


def save_conversations_index(index):
    _repo.save_index(index)


def conversation_file_path(conv_id):
    return _repo.conversation_path(conv_id)


def load_conversation_history(conv_id):
    return _repo.load_history(conv_id)


def save_conversation_history(conv_id, history):
    _repo.save_history(conv_id, history)


def generate_conversation_id():
    return _repo.generate_id()


def make_conversation_title(first_message):
    return _repo.make_title(first_message)


def create_new_conversation_entry(title=None):
    return _repo.create(title=title)


def touch_conversation(conv_id, title=None):
    _repo.touch(conv_id, title=title)


def migrate_legacy_memory_if_needed():
    _repo.migrate_legacy_if_needed()


# ---------------------------------------------------------------------------
# Service / async API (used by AI_Waifu)
# ---------------------------------------------------------------------------
from app.ai.retry_policy import RetryPolicy, default_retry_policy
from app.ai.token_counter import TokenCounter
from app.services.chat_service import get_chat_service
from app.ui.chatbot_view import build_chatbot_ui

_service = get_chat_service()
_token_counter = TokenCounter()


def estimate_tokens(text):
    return _token_counter.estimate(text)


def estimate_history_tokens(history):
    return _token_counter.estimate_history(history)


def create_client(api_key):
    return GeminiClient(api_key=api_key).raw


def create_chat_session(client, model, history):
    try:
        return GeminiClient().create_chat(model, history)
    except Exception:
        from google.genai import types

        formatted = build_content_history(history or [])
        config = types.GenerateContentConfig(system_instruction=SYSTEM_INSTRUCTION)
        return client.chats.create(
            model=model, config=config, history=formatted or None
        )


def init_bot_state(model=DEFAULT_MODEL, conv_id=None):
    return _service.init_bot_state(model=model, conv_id=conv_id)


async def call_with_retry(func, *args, max_retries=MAX_RETRIES, **kwargs):
    policy = default_retry_policy
    if max_retries != MAX_RETRIES:
        policy = RetryPolicy(max_attempts=max_retries)
    return await policy.run(func, *args, **kwargs)


async def touch_conversation_async(conv_id, title=None):
    await _service._touch_async(conv_id, title=title)


async def summarize_history_async(state, messages_to_summarize):
    return await _service._summarize(state, messages_to_summarize)


async def maybe_compress_memory_async(state, history):
    return await _service._maybe_compress(state, history)


async def send_message_async(state, user_input, file_path=None):
    return await _service.send_message_async(state, user_input, file_path=file_path)


async def init_bot_async(model, conv_id):
    return await _service.init_bot_async(model, conv_id)


async def change_model_async(state, new_model):
    return await _service.change_model_async(state, new_model)


# ---------------------------------------------------------------------------
# UI entry (used by main_ui)
# ---------------------------------------------------------------------------

# Re-export theme constants used by tests / external code if any


# ---------------------------------------------------------------------------
# Terminal fallback
# ---------------------------------------------------------------------------
async def run_terminal_chat():
    migrate_legacy_memory_if_needed()
    index = load_conversations_index()
    conv_id = index[0]["id"] if index else create_new_conversation_entry()["id"]

    try:
        state = init_bot_state(conv_id=conv_id)
    except Exception as exc:
        print(f"Lỗi: {exc}")
        return

    print(
        "=== Chatbot Gemini đã sẵn sàng! (Nhập 'thoat' để kết thúc) ==="
    )

    loop = asyncio.get_event_loop()
    while True:
        user_input = await loop.run_in_executor(None, input, "\nBạn: ")

        if user_input.strip().lower() in {"thoat", "thoát", "exit", "quit"}:
            print("Chatbot: Tạm biệt bạn nhé! Ký ức đã được lưu lại.")
            break

        if not user_input.strip():
            continue

        result = await send_message_async(state, user_input)
        if result["ok"]:
            print(f"Gemini: {result['answer']}")
            if result.get("compressed"):
                print("[Bộ nhớ hội thoại đã được nén tự động]")
        else:
            print(f"Đã xảy ra lỗi: {result.get('error')}")


if __name__ == "__main__":
    asyncio.run(run_terminal_chat())
