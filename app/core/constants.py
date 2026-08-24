"""Shared application constants (non-secret)."""

from __future__ import annotations

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

DATA_DIR = PROJECT_ROOT / "data"
CONVERSATIONS_DIR = DATA_DIR / "conversations"
CONVERSATIONS_INDEX_FILE = DATA_DIR / "conversations_index.json"
LEGACY_MEMORY_FILE = DATA_DIR / "chat_memory.json"
DATABASE_PATH = DATA_DIR / "app.db"
MUSIC_LIST_FILE = DATA_DIR / "music_list.json"
LOGS_DIR = PROJECT_ROOT / "logs"

AVAILABLE_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemma-4-26B",
    "gemma-4-31B",
]
DEFAULT_MODEL = AVAILABLE_MODELS[0]

MAX_HISTORY_TOKENS = 3000
CHARS_PER_TOKEN = 4
KEEP_RECENT_MESSAGES = 8

MAX_RETRIES = 3
RETRY_BASE_DELAY = 1.5

TITLE_MAX_LEN = 40

SYSTEM_INSTRUCTION = (
    "Bạn là một trợ lý AI thông minh, thân thiện và có trí nhớ tốt. "
    "Hãy ghi nhớ các thông tin người dùng chia sẻ để trò chuyện trong "
    "các lần tiếp theo."
)

SUMMARY_PROMPT_TEMPLATE = (
    "Tóm tắt ngắn gọn, súc tích các ý chính của đoạn hội thoại sau "
    "(giữ nguyên các thông tin quan trọng người dùng đã chia sẻ):\n{content}"
)
