"""Pytest fixtures."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture()
def tmp_db(tmp_path: Path) -> Path:
    return tmp_path / "test.db"


@pytest.fixture()
def sqlite_repo(tmp_db: Path):
    from app.repositories.sqlite_conversation_repository import (
        SqliteConversationRepository,
    )

    return SqliteConversationRepository(db_path=tmp_db)


@pytest.fixture()
def json_repo(tmp_path: Path):
    from app.repositories.json_conversation_repository import (
        JsonConversationRepository,
    )

    data = tmp_path / "data"
    conv = data / "conversations"
    return JsonConversationRepository(
        data_dir=data,
        conversations_dir=conv,
        index_file=data / "conversations_index.json",
        legacy_file=data / "chat_memory.json",
    )
