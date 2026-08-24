"""
Conversation repository facade.

Default backend: SQLite (with automatic one-time JSON → SQLite migration).
Public API is unchanged for ChatService / ChatController / Chat_bot wrappers.
"""

from __future__ import annotations

from app.core.logging_config import get_logger
from app.repositories.json_conversation_repository import JsonConversationRepository
from app.repositories.sqlite_conversation_repository import SqliteConversationRepository

logger = get_logger(__name__)

# Re-export helpers used by type hints elsewhere
ConversationRepository = SqliteConversationRepository


_default_repo: SqliteConversationRepository | None = None
_migration_attempted = False


def get_conversation_repository() -> SqliteConversationRepository:
    global _default_repo, _migration_attempted
    if _default_repo is None:
        if not _migration_attempted:
            _migration_attempted = True
            try:
                from app.repositories.migration import auto_migrate_if_needed

                report = auto_migrate_if_needed()
                if report is not None:
                    logger.info("Auto-migration report:\n%s", report.summary())
            except Exception as exc:
                logger.error("Auto-migration failed: %s", exc, exc_info=True)
        _default_repo = SqliteConversationRepository()
    return _default_repo


def get_json_conversation_repository() -> JsonConversationRepository:
    return JsonConversationRepository()
