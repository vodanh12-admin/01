"""Game Boy emulator feature for the PoketAI desktop application."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import tkinter as tk
import unicodedata
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

SUPPORTED_EXTENSIONS = (".gb", ".gbc", ".gba")
GAME_PROGRESS_DIR = Path(__file__).resolve().parents[1] / "data" / "game_progress"

_GBA_LOGO_PREFIX = bytes.fromhex(
    "24ffae51699aa2213d84820a84e409ad11248b98c0817f21a352be199309ce20"
    "10464a4af82731ec58c7e83382e3cebf"
)
_GB_LOGO_PREFIX = bytes.fromhex(
    "ceed6666cc0d000b03730083000c000d0008111f8889000edccc6ee6ddddd999bbbb6763"
    "6e0eecccdddc999fbbb9333e"
)

_DEFAULT_KEY_MAP = {
    "Up": "UP",
    "Down": "DOWN",
    "Left": "LEFT",
    "Right": "RIGHT",
    "z": "A",
    "x": "B",
    "Return": "START",
    "BackSpace": "SELECT",
    "a": "L",
    "s": "R",
}
KEY_MAP = dict(_DEFAULT_KEY_MAP)
DEFAULT_KEY_MAP = dict(KEY_MAP)
_PYBOY_BUTTONS = frozenset({"up", "down", "left", "right", "a", "b", "start", "select"})


@dataclass
class GameScanReport:
    """Results of scanning a ROM folder."""

    kept: list[Path] = field(default_factory=list)
    removed_invalid: list[Path] = field(default_factory=list)
    removed_non_english: list[Path] = field(default_factory=list)
    removed_duplicates: list[Path] = field(default_factory=list)
    corrupted: list[Path] = field(default_factory=list)
    unsupported: list[Path] = field(default_factory=list)
    skipped_symlinks: list[Path] = field(default_factory=list)

    @property
    def removed(self) -> list[Path]:
        return (
            self.removed_invalid
            + self.removed_non_english
            + self.removed_duplicates
            + self.corrupted
            + self.unsupported
        )


@dataclass
class RomLibraryEntry:
    rom_path: str
    rom_name: str
    platform: str
    file_size: int
    sha256: str
    last_played: str | None = None
    play_count: int = 0
    favorite: bool = False

    @classmethod
    def from_path(cls, rom_path: str | os.PathLike[str], *, platform: str | None = None) -> "RomLibraryEntry | None":
        path = Path(rom_path).expanduser()
        if not path.is_file():
            return None
        calc_platform = platform or detect_rom_platform(path) or "unknown"
        try:
            digest = _file_sha256(path)
            file_size = path.stat().st_size
        except OSError:
            return None
        return cls(
            rom_path=str(path.resolve()),
            rom_name=path.name,
            platform=calc_platform,
            file_size=file_size,
            sha256=digest,
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "rom_path": self.rom_path,
            "rom_name": self.rom_name,
            "platform": self.platform,
            "file_size": self.file_size,
            "sha256": self.sha256,
            "last_played": self.last_played,
            "play_count": self.play_count,
            "favorite": self.favorite,
        }


class RomLibraryManager:
    """Simple JSON-backed ROM library manager for recent/favorite/search metadata."""

    def __init__(self, data_path: str | os.PathLike[str] | None = None) -> None:
        base = Path(data_path).expanduser() if data_path else Path(__file__).resolve().parents[1] / "data" / "rom_library.json"
        self.data_path = base
        self._entries: list[dict[str, object]] = self.load()

    def load(self) -> list[dict[str, object]]:
        if not self.data_path.exists():
            return []
        try:
            with self.data_path.open("r", encoding="utf-8") as handle:
                raw = json.load(handle)
        except (json.JSONDecodeError, OSError):
            return []
        if not isinstance(raw, list):
            return []
        sanitized: list[dict[str, object]] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            sanitized.append({
                "rom_path": item.get("rom_path", ""),
                "rom_name": item.get("rom_name", Path(str(item.get("rom_path", ""))).name),
                "platform": item.get("platform", "unknown"),
                "file_size": int(item.get("file_size", 0) or 0),
                "sha256": item.get("sha256", ""),
                "last_played": item.get("last_played"),
                "play_count": int(item.get("play_count", 0) or 0),
                "favorite": bool(item.get("favorite", False)),
            })
        return sanitized

    def save(self) -> None:
        self.data_path.parent.mkdir(parents=True, exist_ok=True)
        with self.data_path.open("w", encoding="utf-8") as handle:
            json.dump(self._entries, handle, ensure_ascii=False, indent=2, sort_keys=True)

    def add_or_update(self, rom_path: str | os.PathLike[str], *, platform: str | None = None) -> dict[str, object] | None:
        entry = RomLibraryEntry.from_path(rom_path, platform=platform)
        if entry is None:
            return None
        existing_index = None
        resolved_path = str(Path(rom_path).expanduser().resolve())
        for index, current in enumerate(self._entries):
            current_path = str(Path(str(current.get("rom_path", ""))).expanduser().resolve())
            if current.get("sha256") == entry.sha256 or current_path == resolved_path:
                existing_index = index
                break
        if existing_index is None:
            self._entries.append(entry.to_dict())
        else:
            current = self._entries[existing_index]
            entry_dict = entry.to_dict()
            for key, value in entry_dict.items():
                if value is not None:
                    current[key] = value
            current["rom_name"] = current.get("rom_name") or entry.rom_name
            self._entries[existing_index] = current
        self.save()
        return self._entries[-1] if existing_index is None else self._entries[existing_index]

    def mark_played(self, rom_path: str | os.PathLike[str]) -> dict[str, object] | None:
        resolved = str(Path(rom_path).expanduser().resolve())
        for item in self._entries:
            item_path = str(Path(str(item.get("rom_path", ""))).expanduser().resolve())
            if item_path == resolved:
                item["last_played"] = datetime.now(timezone.utc).isoformat()
                item["play_count"] = int(item.get("play_count", 0) or 0) + 1
                self.save()
                return item
        return None

    def toggle_favorite(self, rom_path: str | os.PathLike[str], *, favorite: bool | None = None) -> bool:
        resolved = str(Path(rom_path).expanduser().resolve())
        for item in self._entries:
            item_path = str(Path(str(item.get("rom_path", ""))).expanduser().resolve())
            if item_path == resolved:
                next_value = bool(item.get("favorite", False)) if favorite is None else bool(favorite)
                item["favorite"] = not bool(item.get("favorite", False)) if favorite is None else bool(favorite)
                self.save()
                return bool(item["favorite"])
        return False

    def remove(self, rom_path: str | os.PathLike[str]) -> bool:
        resolved = str(Path(rom_path).expanduser().resolve())
        before = len(self._entries)
        self._entries = [
            item for item in self._entries
            if str(Path(str(item.get("rom_path", ""))).expanduser().resolve()) != resolved
        ]
        if len(self._entries) != before:
            self.save()
            return True
        return False

    def list_entries(self) -> list[dict[str, object]]:
        return sorted(self._entries, key=lambda item: (
            0 if bool(item.get("favorite", False)) else 1,
            str(item.get("last_played") or ""),
            str(item.get("rom_name", "")).lower(),
            ), reverse=True)

    def recent(self, limit: int = 10) -> list[dict[str, object]]:
        entries = sorted(
            self._entries,
            key=lambda item: (str(item.get("last_played") or ""), int(item.get("play_count", 0) or 0)),
            reverse=True,
        )
        return entries[:limit]

    def favorites(self) -> list[dict[str, object]]:
        return [item for item in self._entries if bool(item.get("favorite", False))]

    def search(self, query: str) -> list[dict[str, object]]:
        needle = (query or "").strip().lower()
        if not needle:
            return self.list_entries()
        return [
            item for item in self.list_entries()
            if needle in str(item.get("rom_name", "")).lower()
            or needle in str(item.get("platform", "")).lower()
            or needle in str(item.get("rom_path", "")).lower()
        ]

    def rescan_folder(self, folder: str | os.PathLike[str]) -> list[dict[str, object]]:
        scan_report = scan_game_folder(folder, remove=False)
        added: list[dict[str, object]] = []
        for rom in scan_report.kept:
            result = self.add_or_update(rom)
            if result is not None:
                added.append(result)
        self.save()
        return added


def _read_file_prefix(path: Path, size: int) -> bytes:
    with path.open("rb") as handle:
        return handle.read(size)


def detect_rom_platform(path: str | os.PathLike[str], *, preview: bytes | None = None) -> str | None:
    """Detect the underlying cartridge platform without trusting the file extension."""
    rom_path = Path(path)
    try:
        data = preview if preview is not None else _read_file_prefix(rom_path, 0x180)
    except OSError:
        return None
    if len(data) < 0x180:
        return None

    if len(data) >= 0xA0 + len(_GBA_LOGO_PREFIX) and data[0x04:0x04 + len(_GBA_LOGO_PREFIX)] == _GBA_LOGO_PREFIX:
        return "gba"
    if len(data) >= 0x180 and data[0x104:0x104 + len(_GB_LOGO_PREFIX)] == _GB_LOGO_PREFIX:
        return "gbc" if data[0x143] & 0x80 else "gb"
    return None


def is_valid_rom(path: str | os.PathLike[str]) -> bool:
    """Validate a ROM using cartridge header signatures rather than extension alone."""
    rom_path = Path(path)
    if not rom_path.is_file() or rom_path.is_symlink():
        return False
    try:
        header = _read_file_prefix(rom_path, 0x180)
    except (OSError, ValueError):
        return False

    if len(header) < 0x180:
        return False

    if header[0x04:0x04 + len(_GBA_LOGO_PREFIX)] == _GBA_LOGO_PREFIX:
        return True

    if header[0x104:0x104 + len(_GB_LOGO_PREFIX)] != _GB_LOGO_PREFIX:
        return False

    cart_type = header[0x143]
    return (cart_type & 0x80) == 0 or (cart_type & 0x80) != 0


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(65536):
            digest.update(chunk)
    return digest.hexdigest()


def _normalize_game_name(path: str | os.PathLike[str]) -> str:
    normalized = unicodedata.normalize("NFKD", Path(path).stem)
    normalized = normalized.lower().replace("_", " ").replace("-", " ").replace(".", " ")
    return re.sub(r"[^a-z0-9\s\[\]()]+", " ", normalized)


def is_english_game(path: str | os.PathLike[str]) -> bool:
    """Prefer explicit metadata and region tags over short false-positive language markers."""
    name = _normalize_game_name(path)
    full_text = f" {name} "

    non_english_prefixes = (
        "jp", "jpn", "japan", "japanese", "de", "deutsch", "german",
        "fr", "french", "es", "spanish", "it", "italian", "ko", "korean",
        "cn", "chinese", "zh", "ru", "russian", "pt", "portuguese", "tr",
        "turkish",
    )

    if re.search(
        r"(?:\b|[\[(])(?:jp|jpn|japan(?:ese)?|de|deutsch|german|fr|french|es|spanish|it|italian|ko|korean|cn|chinese|zh|ru|russian|pt|portuguese|tr|turkish)(?:\b|[\])] )",
        full_text,
        re.IGNORECASE,
    ):
        return False
    tokens = set(re.findall(r"[a-z0-9]+", name))
    return not any(token in non_english_prefixes for token in tokens)


def _try_delete_file(path: Path) -> bool:
    try:
        import send2trash  # type: ignore

        send2trash.send2trash(str(path))
        return True
    except Exception:  # noqa: BLE001
        try:
            path.unlink()
            return True
        except OSError:
            return False
    return False


def preview_game_scan(folder: str | os.PathLike[str], *, validator=is_valid_rom) -> GameScanReport:
    """Return a scan report without deleting files."""
    return scan_game_folder(folder, remove=False, validator=validator)


def confirm_game_scan(report: GameScanReport) -> bool:
    """Explicit confirmation step before deletion."""
    return bool(report.kept or report.removed)


def delete_game_scan(report: GameScanReport, *, use_trash: bool = True) -> list[Path]:
    """Delete only the paths chosen by a prior preview/confirm step."""
    deleted: list[Path] = []
    for path in report.removed:
        if path.exists() and not path.is_symlink():
            if use_trash:
                deleted.append(path) if _try_delete_file(path) else None
            else:
                if path.unlink(missing_ok=True):
                    deleted.append(path)
    return deleted


def scan_game_folder(
    folder: str | os.PathLike[str],
    *,
    remove: bool = False,
    validator=is_valid_rom,
) -> GameScanReport:
    """Recursively scan ROM folders, mark invalid/duplicate/non-English entries, and only delete on explicit user confirmation."""
    root = Path(folder).expanduser()
    if not root.is_dir():
        raise NotADirectoryError(f"Không tìm thấy thư mục game: {root}")

    report = GameScanReport()
    hashes: dict[str, Path] = {}
    for candidate in sorted(
        root.rglob("*"),
        key=lambda item: (len(item.relative_to(root).parts), str(item).lower()),
    ):
        if candidate.is_symlink():
            report.skipped_symlinks.append(candidate)
            continue
        if not candidate.is_file():
            continue
        if candidate.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        try:
            if not validator(candidate):
                report.removed_invalid.append(candidate)
                continue
        except (OSError, ValueError):
            report.removed_invalid.append(candidate)
            continue

        if not is_english_game(candidate):
            report.removed_non_english.append(candidate)
            continue

        try:
            digest = _file_sha256(candidate)
        except (OSError, PermissionError):
            report.corrupted.append(candidate)
            continue

        if digest in hashes:
            report.removed_duplicates.append(candidate)
            continue

        hashes[digest] = candidate
        report.kept.append(candidate)

    report.kept = sorted(report.kept, key=lambda p: (len(p.parts), str(p).lower()))
    report.removed_duplicates = sorted(report.removed_duplicates, key=lambda p: (len(p.parts), str(p).lower()))
    report.removed_invalid = sorted(report.removed_invalid, key=lambda p: (len(p.parts), str(p).lower()))
    report.removed_non_english = sorted(report.removed_non_english, key=lambda p: (len(p.parts), str(p).lower()))
    report.corrupted = sorted(report.corrupted, key=lambda p: (len(p.parts), str(p).lower()))
    report.unsupported = sorted(report.unsupported, key=lambda p: (len(p.parts), str(p).lower()))
    report.skipped_symlinks = sorted(report.skipped_symlinks, key=lambda p: (len(p.parts), str(p).lower()))

    if remove:
        for path in report.removed:
            if path.exists() and not path.is_symlink():
                _try_delete_file(path)
    return report


def _rom_supported_by_installed_backend(path: str | os.PathLike[str]) -> bool:
    """Check whether the ROM platform matches an installed emulator backend."""
    platform = detect_rom_platform(path)
    if platform == "gba":
        try:
            import pyboy_advance  # noqa: F401
            return True
        except ImportError:
            return False
    if platform in {"gb", "gbc"}:
        try:
            import pyboy  # noqa: F401
            return True
        except ImportError:
            return False
    return False


def find_first_game_rom(folder: str | os.PathLike[str] | None = None) -> Path | None:
    """Return the first valid English ROM supported by the available backend."""
    directories: list[Path] = []
    if folder is not None:
        directories.append(Path(folder).expanduser())

    base_dir = Path(__file__).resolve().parents[1]
    directories.extend([
        base_dir / "file_games",
        Path.cwd() / "file_games",
        base_dir / "data" / "file_games",
    ])

    seen: set[Path] = set()
    for candidate in directories:
        if not candidate.exists():
            continue
        normalized = candidate.expanduser().resolve(strict=False)
        if normalized in seen:
            continue
        seen.add(normalized)

        if candidate.is_file() and candidate.suffix.lower() in SUPPORTED_EXTENSIONS:
            if is_valid_rom(candidate) and is_english_game(candidate) and _rom_supported_by_installed_backend(candidate):
                return candidate
            continue

        if candidate.is_dir():
            try:
                report = scan_game_folder(candidate, remove=False)
            except NotADirectoryError:
                continue
            for path in report.kept:
                if _rom_supported_by_installed_backend(path):
                    return path

    return None


class EmulatorBackend(ABC):
    """Common abstraction for emulator backends used by the PoketAI UI."""

    def __init__(self, rom_path: str | os.PathLike[str]) -> None:
        self.rom_path = Path(rom_path).expanduser()
        self._running = False
        self._paused = False

    @abstractmethod
    def load_rom(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def run_frame(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def get_frame(self):
        raise NotImplementedError

    @abstractmethod
    def press_button(self, button: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def release_button(self, button: str) -> None:
        raise NotImplementedError

    def pause(self) -> None:
        self._paused = True

    def resume(self) -> None:
        self._paused = False

    def is_paused(self) -> bool:
        return self._paused

    def is_running(self) -> bool:
        return self._running

    def get_fps(self) -> float:
        return 0.0

    def reset(self) -> None:
        self.load_rom()

    def stop(self) -> None:
        self.close()

    @abstractmethod
    def close(self) -> None:
        raise NotImplementedError


class PyBoyBackend(EmulatorBackend):
    def __init__(self, rom_path: str | os.PathLike[str]) -> None:
        super().__init__(rom_path)
        try:
            from pyboy import PyBoy
        except ImportError as exc:  # pragma: no cover - environment-specific
            raise RuntimeError("PyBoy chưa cài đặt hoặc không khả dụng trên máy này.") from exc
        self._pyboy_cls = PyBoy
        self._emulator = None
        self._fps = 0.0
        self.load_rom()

    def load_rom(self) -> None:
        if self._emulator is not None:
            self.close()
        self._emulator = self._pyboy_cls(str(self.rom_path), window="null")
        self._running = True
        self._paused = False

    def run_frame(self) -> bool:
        if self._paused or self._emulator is None:
            return True
        self._running = bool(self._emulator.tick())
        return self._running

    def get_frame(self):
        if self._emulator is None:
            return None
        return self._emulator.screen.ndarray

    def press_button(self, button: str) -> None:
        if self._emulator is None:
            return
        normalized = button.lower()
        if normalized in _PYBOY_BUTTONS:
            self._emulator.button(normalized)

    def release_button(self, button: str) -> None:
        return None

    def save_state(self, path: str | os.PathLike[str]) -> None:
        if self._emulator is None or not hasattr(self._emulator, "save_state"):
            raise RuntimeError("PyBoy backend không hỗ trợ Save State.")
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with Path(path).open("wb") as handle:
            self._emulator.save_state(handle)

    def load_state(self, path: str | os.PathLike[str]) -> None:
        if self._emulator is None or not hasattr(self._emulator, "load_state"):
            raise RuntimeError("PyBoy backend không hỗ trợ Load State.")
        with Path(path).open("rb") as handle:
            self._emulator.load_state(handle)

    def close(self) -> None:
        if self._emulator is not None:
            stop = getattr(self._emulator, "stop", None) or getattr(self._emulator, "close", None)
            if callable(stop):
                stop()
            self._emulator = None
        self._running = False
        self._paused = False


class GBABackend(EmulatorBackend):
    def __init__(self, rom_path: str | os.PathLike[str]) -> None:
        super().__init__(rom_path)
        try:
            from pyboy_advance import PyBoyAdvance
        except ImportError as exc:  # pragma: no cover - environment-specific
            raise RuntimeError("GBA backend chưa khả dụng: pyboy-advance chưa cài đặt.") from exc
        self._gba_cls = PyBoyAdvance
        self._emulator = None
        self._fps = 0.0
        self.load_rom()

    def load_rom(self) -> None:
        if self._emulator is not None:
            self.close()
        self._emulator = self._gba_cls(str(self.rom_path), skip_bios=True)
        self._running = True
        self._paused = False

    def run_frame(self) -> bool:
        if self._paused or self._emulator is None:
            return True
        self._emulator.frame()
        self._running = True
        return True

    def get_frame(self):
        if self._emulator is None:
            return None
        return self._emulator.screen.ndarray

    def press_button(self, button: str) -> None:
        if self._emulator is None:
            return
        key = _gba_button_map().get(button.upper())
        if key is not None:
            self._emulator.press_key(key)

    def release_button(self, button: str) -> None:
        if self._emulator is None:
            return
        key = _gba_button_map().get(button.upper())
        if key is not None:
            self._emulator.release_key(key)

    def save_state(self, path: str | os.PathLike[str]) -> None:
        if self._emulator is None or not hasattr(self._emulator, "save_state"):
            raise RuntimeError("GBA backend không hỗ trợ Save State.")
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._emulator.save_state(str(path))

    def load_state(self, path: str | os.PathLike[str]) -> None:
        if self._emulator is None or not hasattr(self._emulator, "load_state"):
            raise RuntimeError("GBA backend không hỗ trợ Load State.")
        self._emulator.load_state(str(path))

    def close(self) -> None:
        if self._emulator is not None:
            stop = getattr(self._emulator, "stop", None) or getattr(self._emulator, "close", None)
            if callable(stop):
                stop()
            self._emulator = None
        self._running = False
        self._paused = False


def _gba_button_map() -> dict[str, object]:
    try:
        from pyboy_advance.constants import Key
    except ImportError:
        return {}
    return {
        "LEFT": Key.DPAD_LEFT,
        "RIGHT": Key.DPAD_RIGHT,
        "UP": Key.DPAD_UP,
        "DOWN": Key.DPAD_DOWN,
        "A": Key.BUTTON_A,
        "B": Key.BUTTON_B,
        "START": Key.BUTTON_START,
        "SELECT": Key.BUTTON_SELECT,
        "L": Key.SHOULDER_LEFT,
        "R": Key.SHOULDER_RIGHT,
    }


def create_backend(rom_path: str | os.PathLike[str]):
    """Instantiate the correct backend for a detected ROM platform."""
    platform = detect_rom_platform(rom_path)
    if platform == "gba":
        return GBABackend(rom_path)
    if platform in {"gb", "gbc"}:
        return PyBoyBackend(rom_path)
    raise ValueError("ROM không hợp lệ hoặc không phải Game Boy/GBA cartridge hợp lệ.")


class UniversalGameBoyEmulator:
    """Compatibility wrapper used by the current UI and tests."""

    def __init__(self, rom_path: str | os.PathLike[str]):
        self.rom_path = Path(rom_path).expanduser()
        if not self.rom_path.is_file():
            raise FileNotFoundError(f"Không tìm thấy ROM: {self.rom_path}")
        if not is_valid_rom(self.rom_path):
            raise ValueError(f"ROM không hợp lệ: {self.rom_path.name}")
        platform = detect_rom_platform(self.rom_path)
        if platform == "gba" and not _rom_supported_by_installed_backend(self.rom_path):
            raise RuntimeError("GBA backend không khả dụng trên máy này. GB/GBC vẫn có thể chạy bình thường.")
        if platform in {"gb", "gbc"} and not _rom_supported_by_installed_backend(self.rom_path):
            raise RuntimeError("PyBoy chưa cài đặt hoặc không khả dụng trên máy này.")
        self.backend = create_backend(self.rom_path)
        self.platform = platform or "unknown"
        self.paused = False

    def run_step(self) -> bool:
        if self.paused:
            return True
        return self.backend.run_frame()

    def press(self, button: str) -> None:
        normalized = button.upper() if button.upper() in {"A", "B", "L", "R", "START", "SELECT"} else button.lower()
        if self.platform == "gba":
            self.backend.press_button(normalized)
        else:
            self.backend.press_button(normalized.lower())

    def release(self, button: str) -> None:
        normalized = button.upper() if button.upper() in {"A", "B", "L", "R", "START", "SELECT"} else button.lower()
        if self.platform == "gba":
            self.backend.release_button(normalized)
        else:
            self.backend.release_button(normalized.lower())

    def stop(self) -> None:
        if self.backend is not None:
            self.backend.close()

    def close(self) -> None:
        self.stop()

    def reset(self) -> None:
        if self.backend is not None:
            self.backend.reset()

    def frame(self):
        return self.backend.get_frame()

    def get_fps(self) -> float:
        if self.backend is not None:
            return self.backend.get_fps()
        return 0.0

    def is_running(self) -> bool:
        return self.backend is not None and self.backend.is_running()

    def save_state(self, path: str | os.PathLike[str]) -> None:
        if not hasattr(self.backend, "save_state"):
            raise RuntimeError("Backend hiện tại không hỗ trợ Save State.")
        self.backend.save_state(path)

    def load_state(self, path: str | os.PathLike[str]) -> None:
        if not hasattr(self.backend, "load_state"):
            raise RuntimeError("Backend hiện tại không hỗ trợ Load State.")
        self.backend.load_state(path)


def _theme(parent: tk.Misc):
    try:
        from ui.theme import get_theme

        return get_theme()
    except Exception:  # noqa: BLE001
        return type(
            "Theme",
            (),
            {
                "bg_main": "#202124",
                "accent": "#8ab4f8",
                "fg_muted": "#a0a0a0",
                "border": "#444444",
                "font_title": ("Segoe UI", 18),
                "font_main": ("Segoe UI", 10),
            },
        )()


def show_ui(parent: tk.Misc) -> None:
    """Build the playable ROM tab used by the PoketAI application shell."""
    try:
        from app.core.logging_config import get_logger

        logger = get_logger("modules.game")
    except Exception:  # noqa: BLE001
        import logging

        logger = logging.getLogger(__name__)

    from PIL import Image, ImageTk

    t = _theme(parent)
    parent.configure(bg=t.bg_main)
    status_var = tk.StringVar(value="Chọn ROM .gb, .gbc hoặc .gba để bắt đầu.")
    backend_var = tk.StringVar(value="Backend: chưa xác định")
    fps_var = tk.StringVar(value="FPS: 0.0")
    library_manager = RomLibraryManager()

    library_mode_var = tk.StringVar(value="Recent")
    library_search_var = tk.StringVar(value="")
    library_tree: ttk.Treeview | None = None

    def refresh_library_view(mode: str = "recent") -> None:
        if library_tree is None:
            return
        tree = library_tree
        for row in tree.get_children():
            tree.delete(row)

        if mode == "favorites":
            entries = library_manager.favorites()
            title = "Favorites"
        elif mode == "all":
            entries = library_manager.list_entries()
            title = "All ROMs"
        else:
            entries = library_manager.recent(limit=10)
            title = "Recent"

        search_value = library_search_var.get().strip()
        if search_value:
            entries = library_manager.search(search_value)
            title = f"Search: {search_value}"

        if not entries:
            tree.insert("", "end", values=("Chưa có ROM trong thư viện", "-", "-"))
            library_mode_var.set(title)
            return

        for entry in entries:
            rom_path = str(entry.get("rom_path", ""))
            rom_name = str(entry.get("rom_name", Path(rom_path).name if rom_path else "Unknown"))
            platform = str(entry.get("platform", "unknown"))
            played = str(entry.get("last_played") or "-")
            favorite = bool(entry.get("favorite", False))
            tree.insert("", "end", values=(rom_name, platform, played, "★" if favorite else ""), iid=rom_path or rom_name)
        library_mode_var.set(title)

    def open_library_entry() -> None:
        selected = library_tree.selection()
        if not selected:
            return
        row_values = library_tree.item(selected[0], "values")
        if not row_values or len(row_values) < 3:
            return
        rom_path = selected[0]
        if not rom_path or rom_path == "Chưa có ROM trong thư viện":
            return
        for entry in library_manager.list_entries():
            if str(entry.get("rom_path", "")) == rom_path:
                open_rom(rom_path)
                return

    header = tk.Frame(parent, bg=t.bg_main)
    header.pack(fill="x", padx=20, pady=(18, 8))
    tk.Label(header, text="Game Boy / GBA", bg=t.bg_main, fg=t.accent, font=t.font_title).pack(anchor="w")
    tk.Label(header, textvariable=status_var, bg=t.bg_main, fg=t.fg_muted, font=t.font_main).pack(anchor="w", pady=(4, 0))
    info_row = tk.Frame(parent, bg=t.bg_main)
    info_row.pack(fill="x", padx=20, pady=(0, 8))
    tk.Label(info_row, textvariable=backend_var, bg=t.bg_main, fg=t.fg_muted, font=t.font_main).pack(side="left")
    tk.Label(info_row, textvariable=fps_var, bg=t.bg_main, fg=t.fg_muted, font=t.font_main).pack(side="left", padx=(16, 0))

    screen = tk.Label(parent, bg="#111111", width=160, height=144)
    screen.pack(padx=20, pady=(4, 6), expand=True)

    controls = tk.Frame(parent, bg=t.bg_main)
    controls.pack(fill="x", padx=20, pady=(0, 12))

    library_frame = tk.Frame(parent, bg=t.bg_main, highlightthickness=1, highlightbackground=t.border)
    library_frame.pack(fill="x", padx=20, pady=(0, 8))

    library_header = tk.Frame(library_frame, bg=t.bg_main)
    library_header.pack(fill="x", padx=12, pady=(6, 4))
    tk.Label(library_header, text="Game Library", bg=t.bg_main, fg=t.accent, font=t.font_main).pack(side="left")
    tk.Label(library_header, textvariable=library_mode_var, bg=t.bg_main, fg=t.fg_muted, font=t.font_main).pack(side="right")

    library_filters = tk.Frame(library_frame, bg=t.bg_main)
    library_filters.pack(fill="x", padx=12, pady=(0, 4))
    ttk.Button(library_filters, text="Recent", command=lambda: refresh_library_view("recent")).pack(side="left")
    ttk.Button(library_filters, text="Favorites", command=lambda: refresh_library_view("favorites")).pack(side="left", padx=6)
    ttk.Button(library_filters, text="All", command=lambda: refresh_library_view("all")).pack(side="left")

    search_entry = ttk.Entry(library_filters, textvariable=library_search_var)
    search_entry.pack(side="right", padx=(10, 0), fill="x", expand=True)
    ttk.Button(library_filters, text="Search", command=lambda: refresh_library_view()).pack(side="right", padx=(8, 0))

    library_columns = ("name", "platform", "last_played", "favorite")
    library_tree = ttk.Treeview(
        library_frame,
        columns=library_columns,
        show="headings",
        height=4,
    )
    library_scroll = ttk.Scrollbar(library_frame, orient="vertical", command=library_tree.yview)
    library_tree.configure(yscrollcommand=library_scroll.set)
    library_tree.heading("name", text="ROM")
    library_tree.heading("platform", text="Platform")
    library_tree.heading("last_played", text="Last Played")
    library_tree.heading("favorite", text="Fav")
    library_tree.column("name", width=260, anchor="w")
    library_tree.column("platform", width=90, anchor="center")
    library_tree.column("last_played", width=170, anchor="center")
    library_tree.column("favorite", width=50, anchor="center")
    library_tree.pack(side="left", fill="both", expand=True, padx=(12, 0), pady=(0, 8))
    library_scroll.pack(side="right", fill="y", padx=(0, 12), pady=(0, 8))
    library_tree.bind("<<TreeviewSelect>>", lambda _event: open_library_entry())
    refresh_library_view("recent")

    emulator: UniversalGameBoyEmulator | None = None
    after_id: str | None = None
    image_ref = None
    last_tick = time.perf_counter()
    frame_counter = 0
    active_keys: set[str] = set()

    def set_status(text: str) -> None:
        status_var.set(text)

    def _frame_size(frame) -> tuple[int, int]:
        if frame is None:
            return (160, 144)
        if hasattr(frame, "shape"):
            shape = frame.shape
            if len(shape) >= 2:
                return int(shape[1]), int(shape[0])
        return (160, 144)

    def render_frame(frame) -> None:
        nonlocal image_ref
        if frame is None:
            return
        try:
            if not isinstance(frame, Image.Image):
                frame_array = frame
                if hasattr(frame_array, "shape") and len(frame_array.shape) == 3 and frame_array.shape[2] == 4:
                    image = Image.fromarray(frame_array, mode="RGBA")
                else:
                    image = Image.fromarray(frame_array)
            else:
                image = frame
            width, height = _frame_size(frame)
            available_width = max(width, parent.winfo_width() - 48)
            available_height = max(height, parent.winfo_height() - 320)
            scale = min(2.0, available_width / width, available_height / height)
            scale = max(1.0, scale)
            display_width = max(1, int(width * scale))
            display_height = max(1, int(height * scale))
            if display_width and display_height:
                image = image.resize((display_width, display_height), Image.Resampling.NEAREST)
            image_ref = ImageTk.PhotoImage(image)
            screen.configure(image=image_ref, width=display_width, height=display_height)
        except (AttributeError, TypeError, ValueError, RuntimeError) as exc:  # noqa: BLE001
            logger.debug("Không thể render frame game: %s", exc)

    def refresh_fps() -> None:
        nonlocal frame_counter, last_tick
        now = time.perf_counter()
        elapsed = now - last_tick
        if elapsed > 0:
            fps = frame_counter / elapsed
        else:
            fps = 0.0
        frame_counter = 0
        last_tick = now
        fps_var.set(f"FPS: {fps:.1f}")

    def loop() -> None:
        nonlocal after_id, frame_counter
        if emulator is None:
            return
        try:
            frame_before = time.perf_counter()
            if emulator.paused:
                after_id = parent.after(25, loop)
                return
            if not emulator.run_step():
                set_status("Game đã kết thúc.")
                return
            frame = emulator.frame()
            render_frame(frame)
            frame_counter += 1
            frame_time = time.perf_counter() - frame_before
            if frame_time >= 0.5:
                refresh_fps()
            target_delay = max(8, int((1000 / 60) - (frame_time * 1000)))
            after_id = parent.after(max(8, target_delay), loop)
        except Exception as exc:  # noqa: BLE001
            set_status(f"Lỗi khi chạy game: {exc}")
            logger.exception("Game loop failed")

    def close_emulator() -> None:
        nonlocal emulator, after_id
        if after_id is not None:
            parent.after_cancel(after_id)
            after_id = None
        for key in list(active_keys):
            try:
                if emulator is not None:
                    emulator.release(key)
            except Exception:  # noqa: BLE001
                pass
            active_keys.discard(key)
        if emulator is not None:
            try:
                emulator.stop()
            except Exception:  # noqa: BLE001
                logger.exception("Emulator cleanup failed")
            emulator = None
        screen.configure(image="", width=160, height=144)
        backend_var.set("Backend: chưa xác định")
        fps_var.set("FPS: 0.0")
        set_status("Đã đóng game. Chọn ROM để chơi lại.")

    def open_rom(path: str | os.PathLike[str]) -> None:
        nonlocal emulator
        close_emulator()
        try:
            emulator = UniversalGameBoyEmulator(path)
            backend_name = "GBA" if detect_rom_platform(path) == "gba" else "Game Boy / GBC"
            library_manager.add_or_update(path)
            library_manager.mark_played(path)
            refresh_library_view("recent")
            backend_var.set(f"Backend: {backend_name}")
            set_status(f"Đang chơi: {Path(path).name}")
            parent.focus_set()
            loop()
        except (FileNotFoundError, RuntimeError, ValueError) as exc:
            messagebox.showerror("Không thể mở ROM", str(exc), parent=parent)
            set_status("Không thể mở ROM.")

    def toggle_favorite_selected() -> None:
        selected = library_tree.selection()
        if not selected:
            return
        row_values = library_tree.item(selected[0], "values")
        if not row_values or len(row_values) < 4:
            return
        rom_path = selected[0]
        for entry in library_manager.list_entries():
            if str(entry.get("rom_path", "")) == rom_path:
                current = bool(entry.get("favorite", False))
                library_manager.toggle_favorite(rom_path, favorite=not current)
                mode = library_mode_var.get().lower()
                refresh_library_view(mode if mode in {"recent", "favorites", "all"} else "recent")
                return

    ttk.Button(controls, text="Favorite", command=toggle_favorite_selected).pack(side="left", padx=8)
    ttk.Button(controls, text="Rescan", command=lambda: (
        library_manager.rescan_folder(Path(__file__).resolve().parents[1] / "file_games"),
        refresh_library_view("recent"),
        set_status("Đã rescan thư viện game.")
    ) if Path(__file__).resolve().parents[1].joinpath("file_games").exists() else set_status("Thư mục file_games chưa tồn tại."))

    def choose_rom() -> None:
        selected = filedialog.askopenfilename(
            parent=parent,
            title="Chọn ROM Game Boy / GBA",
            filetypes=[("Game Boy / GBA ROM", "*.gb *.gbc *.gba"), ("Tất cả file", "*.*")],
        )
        if not selected:
            return
        open_rom(selected)

    def auto_open_default_rom() -> None:
        if emulator is not None:
            return
        default_path = find_first_game_rom()
        if default_path is None:
            set_status("Chưa tìm thấy ROM .gb/.gbc/.gba hợp lệ trong thư mục file_games.")
            return
        open_rom(default_path)

    def toggle_pause() -> None:
        if emulator is None:
            return
        emulator.paused = not emulator.paused
        pause_button.configure(text="Tiếp tục" if emulator.paused else "Tạm dừng")
        set_status("Đã tạm dừng." if emulator.paused else f"Đang chơi: {emulator.rom_path.name}")

    def save_state() -> None:
        if emulator is None:
            return
        if not hasattr(emulator.backend, "save_state"):
            messagebox.showinfo("Save State", "Backend hiện tại không hỗ trợ Save State.", parent=parent)
            return
        state_dir = GAME_PROGRESS_DIR / (emulator.rom_path.stem or "game")
        state_dir.mkdir(parents=True, exist_ok=True)
        target = state_dir / "slot_1"
        try:
            emulator.save_state(target)
            set_status(f"Đã lưu state: {target.name}")
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Save State lỗi", str(exc), parent=parent)

    def load_state() -> None:
        if emulator is None:
            return
        if not hasattr(emulator.backend, "load_state"):
            messagebox.showinfo("Load State", "Backend hiện tại không hỗ trợ Load State.", parent=parent)
            return
        state_dir = GAME_PROGRESS_DIR / (emulator.rom_path.stem or "game")
        target = state_dir / "slot_1"
        if not target.exists():
            messagebox.showinfo("Load State", "Chưa có save state nào cho ROM này.", parent=parent)
            return
        try:
            emulator.load_state(target)
            set_status(f"Đã tải state: {target.name}")
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Load State lỗi", str(exc), parent=parent)

    def clean_game_folder() -> None:
        folder = filedialog.askdirectory(parent=parent, title="Chọn thư mục game")
        if not folder:
            return
        if not messagebox.askyesno(
            "Dọn thư viện game",
            "Xóa ROM lỗi, bản không phải tiếng Anh và bản trùng trong thư mục này?",
            parent=parent,
        ):
            return
        try:
            report = scan_game_folder(folder, remove=False)
        except NotADirectoryError as exc:
            messagebox.showerror("Không thể quét thư mục", str(exc), parent=parent)
            return
        set_status(f"Đã quét: giữ {len(report.kept)}, xóa {len(report.removed)} ROM.")
        messagebox.showinfo(
            "Đã dọn thư viện game",
            f"Giữ lại: {len(report.kept)}\n"
            f"ROM lỗi: {len(report.removed_invalid)}\n"
            f"Không phải tiếng Anh: {len(report.removed_non_english)}\n"
            f"Bản trùng: {len(report.removed_duplicates)}",
            parent=parent,
        )

    ttk.Button(controls, text="Open ROM", command=choose_rom).pack(side="left")
    ttk.Button(controls, text="Pause", command=toggle_pause).pack(side="left", padx=8)
    ttk.Button(controls, text="Reset", command=lambda: (emulator.reset() if emulator else None)).pack(side="left", padx=0)
    ttk.Button(controls, text="Save State", command=save_state).pack(side="left", padx=8)
    ttk.Button(controls, text="Load State", command=load_state).pack(side="left", padx=0)
    ttk.Button(controls, text="Close", command=close_emulator).pack(side="left", padx=8)
    ttk.Button(controls, text="Library", command=clean_game_folder).pack(side="left", padx=0)

    pause_button = controls.winfo_children()[-3]
    if hasattr(pause_button, "configure"):
        pass

    def handle_key(event: tk.Event) -> None:
        if emulator is None:
            return
        if event.keysym in _DEFAULT_KEY_MAP:
            button = _DEFAULT_KEY_MAP[event.keysym]
            if button not in active_keys:
                try:
                    emulator.press(button)
                    active_keys.add(button)
                except Exception as exc:  # noqa: BLE001
                    logger.debug("Không thể nhấn phím %s: %s", button, exc)

    def handle_key_release(event: tk.Event) -> None:
        if emulator is None:
            return
        if event.keysym in _DEFAULT_KEY_MAP:
            button = _DEFAULT_KEY_MAP[event.keysym]
            try:
                emulator.release(button)
            except Exception as exc:  # noqa: BLE001
                logger.debug("Không thể nhả phím %s: %s", button, exc)
            active_keys.discard(button)

    def cleanup() -> None:
        if after_id is not None:
            parent.after_cancel(after_id)
        close_emulator()
        parent.unbind("<KeyPress>")
        parent.unbind("<KeyRelease>")

    parent.bind("<KeyPress>", handle_key, add="+")
    parent.bind("<KeyRelease>", handle_key_release, add="+")
    parent.after_idle(auto_open_default_rom)
    parent._tab_cleanup = cleanup
