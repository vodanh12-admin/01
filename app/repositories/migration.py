"""
Migrate conversation data from JSON files to SQLite.

Steps:
  1. Backup JSON index + conversation files
  2. Import into SQLite inside a transaction
  3. Verify counts
  4. Report success / failures

Safe to run multiple times: skips conversation ids already present in SQLite.
"""

from __future__ import annotations

import shutil
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

MAX_BACKUP_AGE_DAYS = 30
MAX_BACKUP_DIRS = 5

from app.core.constants import (
    CONVERSATIONS_DIR,
    CONVERSATIONS_INDEX_FILE,
    DATA_DIR,
    LEGACY_MEMORY_FILE,
)
from app.core.logging_config import get_logger
from app.repositories.json_conversation_repository import JsonConversationRepository
from app.repositories.sqlite_conversation_repository import SqliteConversationRepository

logger = get_logger(__name__)


@dataclass
class MigrationReport:
    conversations_found: int = 0
    conversations_imported: int = 0
    conversations_skipped: int = 0
    conversations_failed: int = 0
    messages_imported: int = 0
    backup_dir: str | None = None
    errors: list[str] = field(default_factory=list)

    def summary(self) -> str:
        lines = [
            f"Conversations found   : {self.conversations_found}",
            f"Imported              : {self.conversations_imported}",
            f"Skipped (already exist): {self.conversations_skipped}",
            f"Failed                : {self.conversations_failed}",
            f"Messages imported     : {self.messages_imported}",
        ]
        if self.backup_dir:
            lines.append(f"Backup directory      : {self.backup_dir}")
        if self.errors:
            lines.append("Errors:")
            for err in self.errors[:20]:
                lines.append(f"  - {err}")
        return "\n".join(lines)


def _prune_old_backups(backup_root: Path) -> None:
    backup_parent = backup_root.parent
    if not backup_parent.exists():
        return

    backup_dirs = sorted(
        [p for p in backup_parent.iterdir() if p.is_dir() and p.name.startswith("json_migration_")],
        key=lambda p: p.name,
    )
    while len(backup_dirs) > MAX_BACKUP_DIRS:
        oldest = backup_dirs.pop(0)
        try:
            shutil.rmtree(oldest)
        except OSError as exc:
            logger.warning("Could not remove old backup %s: %s", oldest, exc)
            break

    now = datetime.now()
    for backup_dir in list(backup_parent.iterdir()):
        if not backup_dir.is_dir() or not backup_dir.name.startswith("json_migration_"):
            continue
        try:
            age_days = (now - datetime.fromtimestamp(backup_dir.stat().st_mtime)).days
        except OSError:
            continue
        if age_days > MAX_BACKUP_AGE_DAYS:
            try:
                shutil.rmtree(backup_dir)
            except OSError as exc:
                logger.warning("Could not remove expired backup %s: %s", backup_dir, exc)


def backup_json_data(
    data_dir: Path | None = None,
    index_file: Path | None = None,
    conversations_dir: Path | None = None,
    legacy_file: Path | None = None,
) -> Path | None:
    data_dir = data_dir or DATA_DIR
    index_file = index_file or CONVERSATIONS_INDEX_FILE
    conversations_dir = conversations_dir or CONVERSATIONS_DIR
    legacy_file = legacy_file or LEGACY_MEMORY_FILE

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_root = data_dir / "backups" / f"json_migration_{stamp}"
    created = False

    if index_file.exists():
        backup_root.mkdir(parents=True, exist_ok=True)
        shutil.copy2(index_file, backup_root / index_file.name)
        created = True

    if conversations_dir.exists():
        dest = backup_root / "conversations"
        dest.mkdir(parents=True, exist_ok=True)
        for path in conversations_dir.glob("*.json"):
            shutil.copy2(path, dest / path.name)
            created = True

    if legacy_file.exists():
        backup_root.mkdir(parents=True, exist_ok=True)
        shutil.copy2(legacy_file, backup_root / legacy_file.name)
        created = True

    if created:
        _prune_old_backups(backup_root)
        return backup_root
    return None


def migrate_json_to_sqlite(
    *,
    db_path: Path | None = None,
    json_repo: JsonConversationRepository | None = None,
    sqlite_repo: SqliteConversationRepository | None = None,
    do_backup: bool = True,
) -> MigrationReport:
    report = MigrationReport()
    json_repo = json_repo or JsonConversationRepository()
    sqlite_repo = sqlite_repo or SqliteConversationRepository(db_path=db_path)

    # Ensure legacy chat_memory.json is folded into JSON index first
    try:
        json_repo.migrate_legacy_if_needed()
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
        report.errors.append(f"legacy migrate: {exc}")

    if do_backup:
        backup = backup_json_data(
            data_dir=json_repo.data_dir,
            index_file=json_repo.index_file,
            conversations_dir=json_repo.conversations_dir,
            legacy_file=json_repo.legacy_file,
        )
        if backup:
            report.backup_dir = str(backup)
            logger.info("JSON backup created at %s", backup)

    index = json_repo.load_index()
    report.conversations_found = len(index)
    existing_ids = {e["id"] for e in sqlite_repo.load_index()}

    for entry in index:
        conv_id = entry.get("id")
        if not conv_id:
            report.conversations_failed += 1
            report.errors.append("Entry missing id")
            continue
        if conv_id in existing_ids:
            report.conversations_skipped += 1
            continue
        try:
            history = json_repo.load_history(conv_id)
            updated_at = entry.get("updated_at") or datetime.now().isoformat(timespec="seconds")
            title = entry.get("title") or "Cuộc trò chuyện mới"
            sqlite_repo.import_conversation(conv_id, title, updated_at, history)
            report.conversations_imported += 1
            report.messages_imported += len(history)
            existing_ids.add(conv_id)
        except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
            report.conversations_failed += 1
            report.errors.append(f"{conv_id}: {exc}")
            logger.error("Failed importing %s: %s", conv_id, exc, exc_info=True)

    logger.info("Migration finished:\n%s", report.summary())
    return report


def auto_migrate_if_needed(
    db_path: Path | None = None,
) -> MigrationReport | None:
    """
    Run once when SQLite is empty but JSON data exists.
    Returns report if migration ran, else None.
    """
    json_repo = JsonConversationRepository()
    sqlite_repo = SqliteConversationRepository(db_path=db_path)

    try:
        json_repo.migrate_legacy_if_needed()
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
        logger.warning("Legacy conversation migration failed: %s", exc)

    if not json_repo.has_data():
        return None

    json_ids = {entry.get("id") for entry in json_repo.load_index() if entry.get("id")}
    existing_ids = {entry.get("id") for entry in sqlite_repo.load_index() if entry.get("id")}
    if json_ids <= existing_ids:
        return None

    logger.info("JSON data has conversations missing from SQLite — starting auto-migration")
    return migrate_json_to_sqlite(
        db_path=db_path,
        json_repo=json_repo,
        sqlite_repo=sqlite_repo,
        do_backup=False,
    )
