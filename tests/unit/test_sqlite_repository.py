from __future__ import annotations


def test_create_and_load_index(sqlite_repo):
    entry = sqlite_repo.create(title="Hello")
    assert entry["id"]
    index = sqlite_repo.load_index()
    assert any(e["id"] == entry["id"] for e in index)


def test_save_and_load_history(sqlite_repo):
    entry = sqlite_repo.create()
    history = [
        {"role": "user", "text": "Xin chào"},
        {"role": "model", "text": "Chào bạn"},
    ]
    sqlite_repo.save_history(entry["id"], history)
    loaded = sqlite_repo.load_history(entry["id"])
    assert loaded == history


def test_delete_conversation(sqlite_repo):
    entry = sqlite_repo.create(title="Del")
    sqlite_repo.save_history(entry["id"], [{"role": "user", "text": "x"}])
    sqlite_repo.delete_conversation(entry["id"])
    assert all(e["id"] != entry["id"] for e in sqlite_repo.load_index())
    assert sqlite_repo.load_history(entry["id"]) == []


def test_touch_updates_title(sqlite_repo):
    entry = sqlite_repo.create(title="Old")
    sqlite_repo.touch(entry["id"], title="New")
    found = next(e for e in sqlite_repo.load_index() if e["id"] == entry["id"])
    assert found["title"] == "New"


def test_make_title_truncation(sqlite_repo):
    long = "a" * 100
    title = sqlite_repo.make_title(long, max_len=20)
    assert len(title) <= 23  # 20 + "..."
    assert title.endswith("...")
