from __future__ import annotations

from pathlib import Path

from app.repositories import migration as migration_module
from app.repositories.json_conversation_repository import JsonConversationRepository
from app.repositories.migration import MigrationReport, migrate_json_to_sqlite
from app.repositories.sqlite_conversation_repository import SqliteConversationRepository


def test_auto_migrate_skips_backup_creation(monkeypatch, tmp_path: Path):
    seen: dict[str, bool] = {}

    class FakeJsonRepo:
        data_dir = tmp_path / "data"
        conversations_dir = data_dir / "conversations"
        index_file = data_dir / "conversations_index.json"
        legacy_file = data_dir / "chat_memory.json"

        def migrate_legacy_if_needed(self):
            return None

        def has_data(self):
            return True

        def load_index(self):
            return [{"id": "abc123"}]

    class FakeSqliteRepo:
        def load_index(self):
            return []

    def fake_migrate(*, db_path=None, json_repo=None, sqlite_repo=None, do_backup=True):
        seen["do_backup"] = do_backup
        return MigrationReport()

    monkeypatch.setattr(migration_module, "JsonConversationRepository", lambda: FakeJsonRepo())
    monkeypatch.setattr(migration_module, "SqliteConversationRepository", lambda db_path=None: FakeSqliteRepo())
    monkeypatch.setattr(migration_module, "migrate_json_to_sqlite", fake_migrate)

    report = migration_module.auto_migrate_if_needed(db_path=tmp_path / "app.db")

    assert report is not None
    assert seen["do_backup"] is False


def test_json_to_sqlite_migration(tmp_path: Path):
    data = tmp_path / "data"
    conv_dir = data / "conversations"
    json_repo = JsonConversationRepository(
        data_dir=data,
        conversations_dir=conv_dir,
        index_file=data / "conversations_index.json",
        legacy_file=data / "chat_memory.json",
    )
    e1 = json_repo.create(title="First")
    json_repo.save_history(
        e1["id"],
        [
            {"role": "user", "text": "Hi"},
            {"role": "model", "text": "Hello"},
        ],
    )
    e2 = json_repo.create(title="Second")
    json_repo.save_history(e2["id"], [{"role": "user", "text": "Only user"}])

    db_path = tmp_path / "migrated.db"
    sqlite_repo = SqliteConversationRepository(db_path=db_path)

    report = migrate_json_to_sqlite(
        db_path=db_path,
        json_repo=json_repo,
        sqlite_repo=sqlite_repo,
        do_backup=True,
    )

    assert report.conversations_found == 2
    assert report.conversations_imported == 2
    assert report.conversations_failed == 0
    assert report.messages_imported == 3
    assert report.backup_dir is not None

    assert sqlite_repo.count_conversations() == 2
    assert sqlite_repo.count_messages() == 3

    hist = sqlite_repo.load_history(e1["id"])
    assert hist[0]["text"] == "Hi"
    assert hist[1]["text"] == "Hello"

    # idempotent second run
    report2 = migrate_json_to_sqlite(
        db_path=db_path,
        json_repo=json_repo,
        sqlite_repo=sqlite_repo,
        do_backup=False,
    )
    assert report2.conversations_skipped == 2
    assert report2.conversations_imported == 0
