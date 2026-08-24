from __future__ import annotations

from pathlib import Path

import pytest

from app.core.exceptions import ValidationError
from app.core.file_validation import validate_upload_file


def test_missing_file():
    with pytest.raises(ValidationError, match="không tồn tại"):
        validate_upload_file("/tmp/does-not-exist-xyz.png")


def test_valid_txt(tmp_path: Path):
    f = tmp_path / "note.txt"
    f.write_text("hello", encoding="utf-8")
    resolved = validate_upload_file(f)
    assert resolved == f.resolve()


def test_reject_extension(tmp_path: Path):
    f = tmp_path / "malware.exe"
    f.write_text("x", encoding="utf-8")
    with pytest.raises(ValidationError, match="Định dạng"):
        validate_upload_file(f)


def test_reject_empty(tmp_path: Path):
    f = tmp_path / "empty.txt"
    f.write_text("", encoding="utf-8")
    with pytest.raises(ValidationError, match="rỗng"):
        validate_upload_file(f)


def test_reject_oversized(tmp_path: Path):
    f = tmp_path / "big.txt"
    f.write_bytes(b"a" * 100)
    with pytest.raises(ValidationError, match="quá lớn"):
        validate_upload_file(f, max_size_bytes=10)
