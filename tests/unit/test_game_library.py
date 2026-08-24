from __future__ import annotations

from pathlib import Path

from modules.game import (
    DEFAULT_KEY_MAP,
    KEY_MAP,
    RomLibraryManager,
    _GBA_LOGO_PREFIX,
    _GB_LOGO_PREFIX,
    create_backend,
    detect_rom_platform,
    is_english_game,
    is_valid_rom,
    scan_game_folder,
)


def _gb_rom_bytes() -> bytes:
    header = bytearray(0x180)
    header[0x104:0x104 + len(_GB_LOGO_PREFIX)] = _GB_LOGO_PREFIX
    header[0x143] = 0x00
    return bytes(header)


def _gbc_rom_bytes() -> bytes:
    header = bytearray(0x180)
    header[0x104:0x104 + len(_GB_LOGO_PREFIX)] = _GB_LOGO_PREFIX
    header[0x143] = 0x80
    return bytes(header)


def _gba_rom_bytes() -> bytes:
    payload = bytearray(0x180)
    payload[0x04:0x04 + len(_GBA_LOGO_PREFIX)] = _GBA_LOGO_PREFIX
    return bytes(payload)


def test_english_filename_detection() -> None:
    assert is_english_game("Pokemon Emerald (USA).gb")
    assert not is_english_game("Pokemon Emerald (Japan).gb")
    assert not is_english_game("Pokemon Emerald [Spanish].gb")
    assert not is_english_game("Pokemon Emerald [FR].gb")
    assert is_english_game("The Legend of Zelda - Minish Cap.gb")


def test_rom_validation_does_not_trust_extensions() -> None:
    fake_gba = Path("fake_game.gba")
    fake_gba.write_bytes(_gb_rom_bytes())
    try:
        assert is_valid_rom(fake_gba)
        assert detect_rom_platform(fake_gba) == "gb"
    finally:
        fake_gba.unlink(missing_ok=True)


def test_detect_platforms() -> None:
    gb = Path("test_gb.gb")
    gbc = Path("test_gbc.gbc")
    gba = Path("test_gba.gba")
    gb.write_bytes(_gb_rom_bytes())
    gbc.write_bytes(_gbc_rom_bytes())
    gba.write_bytes(_gba_rom_bytes())
    try:
        assert detect_rom_platform(gb) == "gb"
        assert detect_rom_platform(gbc) == "gbc"
        assert detect_rom_platform(gba) == "gba"
    finally:
        for path in (gb, gbc, gba):
            path.unlink(missing_ok=True)


def test_scan_removes_invalid_foreign_and_duplicate_roms_only_when_requested(tmp_path: Path) -> None:
    nested = tmp_path / "nested"
    nested.mkdir()
    kept = tmp_path / "Pokemon Emerald (USA).gb"
    duplicate = nested / "Pokemon Emerald (USA) copy.gb"
    foreign = tmp_path / "Pokemon Emerald (Japan).gb"
    invalid = tmp_path / "broken.gb"
    ignored = tmp_path / "readme.txt"

    kept.write_bytes(_gb_rom_bytes())
    duplicate.write_bytes(_gb_rom_bytes())
    foreign.write_bytes(b"japanese-rom")
    invalid.write_bytes(b"bad-rom")
    ignored.write_text("not a rom", encoding="utf-8")

    report = scan_game_folder(
        tmp_path,
        remove=False,
        validator=lambda path: path.name != "broken.gb",
    )

    assert report.kept == [kept]
    assert report.removed_duplicates == [duplicate]
    assert report.removed_non_english == [foreign]
    assert report.removed_invalid == [invalid]
    assert duplicate.exists()
    assert foreign.exists()
    assert invalid.exists()
    assert ignored.exists()

    deletion_report = scan_game_folder(
        tmp_path,
        remove=True,
        validator=lambda path: path.name != "broken.gb",
    )
    assert deletion_report.kept == [kept]
    assert not duplicate.exists()
    assert not foreign.exists()
    assert not invalid.exists()


def test_find_first_valid_rom_in_file_games_library(tmp_path: Path) -> None:
    library = tmp_path / "file_games"
    library.mkdir()
    chosen = library / "Pokemon Gold (USA).gb"
    chosen.write_bytes(_gb_rom_bytes())
    ignored = library / "Pokemon Emerald (USA).gba"
    ignored.write_bytes(b"not a valid gba")
    other = library / "Pokemon Silver (USA).gb"
    other.write_bytes(_gb_rom_bytes())

    from modules.game import find_first_game_rom

    assert find_first_game_rom(library) == chosen


def test_scan_accepts_valid_gba_rom(tmp_path: Path) -> None:
    rom = tmp_path / "Pokemon Emerald (USA).gba"
    rom.write_bytes(_gba_rom_bytes())

    report = scan_game_folder(tmp_path, remove=False)

    assert report.kept == [rom]


def test_keyboard_mapping() -> None:
    assert DEFAULT_KEY_MAP["Up"] == "UP"
    assert KEY_MAP["Return"] == "START"
    assert KEY_MAP["z"] == "A"
    assert KEY_MAP["x"] == "B"


def test_backend_selection_uses_detected_platform(tmp_path: Path, monkeypatch) -> None:
    gb_rom = tmp_path / "test.gb"
    gbc_rom = tmp_path / "test.gbc"
    gba_rom = tmp_path / "test.gba"
    gb_rom.write_bytes(_gb_rom_bytes())
    gbc_rom.write_bytes(_gbc_rom_bytes())
    gba_rom.write_bytes(_gba_rom_bytes())

    class FakePyBoyBackend:
        def __init__(self, rom_path):
            self.rom_path = rom_path

    class FakeGBABackend:
        def __init__(self, rom_path):
            self.rom_path = rom_path

    monkeypatch.setattr("modules.game.PyBoyBackend", FakePyBoyBackend)
    monkeypatch.setattr("modules.game.GBABackend", FakeGBABackend)

    assert detect_rom_platform(gb_rom) == "gb"
    assert detect_rom_platform(gbc_rom) == "gbc"
    assert detect_rom_platform(gba_rom) == "gba"

    assert isinstance(create_backend(gb_rom), FakePyBoyBackend)
    assert isinstance(create_backend(gbc_rom), FakePyBoyBackend)
    assert isinstance(create_backend(gba_rom), FakeGBABackend)


def test_rom_library_manager_tracks_recent_favorites_and_search(tmp_path: Path) -> None:
    library_path = tmp_path / "library.json"
    manager = RomLibraryManager(library_path)
    rom = tmp_path / "Pokemon Gold (USA).gb"
    rom.write_bytes(_gb_rom_bytes())

    manager.add_or_update(rom)
    manager.mark_played(rom)
    manager.toggle_favorite(rom)

    recent = manager.recent(limit=5)
    favorites = manager.favorites()
    search = manager.search("gold")

    assert recent[0]["rom_name"] == "Pokemon Gold (USA).gb"
    assert favorites[0]["favorite"] is True
    assert search and search[0]["rom_name"] == "Pokemon Gold (USA).gb"
