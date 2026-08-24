"""Tarot module unit tests: deck loading, drawing, fallback, formatting."""

from __future__ import annotations

import json

from module_AI import tarot


def test_deck_loads_from_data_file():
    # data/tarot_cards.json ships a full 78-card deck (Major + 4 suits).
    assert len(tarot.TAROT_DECK) == 78
    names = {c["name"] for c in tarot.TAROT_DECK}
    assert "The Fool" in names
    assert "The World" in names


def test_load_tarot_deck_missing_file_falls_back(tmp_path):
    missing = tmp_path / "does_not_exist.json"
    deck = tarot._load_tarot_deck(missing)
    assert deck == tarot._FALLBACK_DECK
    assert len(deck) == 22


def test_load_tarot_deck_invalid_json_falls_back(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{not valid json", encoding="utf-8")
    deck = tarot._load_tarot_deck(bad)
    assert deck == tarot._FALLBACK_DECK


def test_load_tarot_deck_empty_list_falls_back(tmp_path):
    empty = tmp_path / "empty.json"
    empty.write_text("[]", encoding="utf-8")
    deck = tarot._load_tarot_deck(empty)
    assert deck == tarot._FALLBACK_DECK


def test_load_tarot_deck_skips_malformed_entries(tmp_path):
    path = tmp_path / "mixed.json"
    path.write_text(
        json.dumps(
            [
                {"name": "The Fool", "meaning_up": "New beginnings"},
                {"no_name": "invalid"},
                "not-a-dict",
            ]
        ),
        encoding="utf-8",
    )
    deck = tarot._load_tarot_deck(path)
    assert len(deck) == 1
    assert deck[0]["name"] == "The Fool"


def test_draw_cards_count_and_uniqueness():
    service = tarot.TarotService()
    drawn = service.draw_cards(5)
    assert len(drawn) == 5
    names = [c["name"] for c in drawn]
    assert len(set(names)) == 5  # no duplicates


def test_draw_cards_clamps_to_deck_size():
    service = tarot.TarotService()
    drawn = service.draw_cards(10_000)
    assert len(drawn) == len(tarot.TAROT_DECK)


def test_draw_cards_clamps_minimum_to_one():
    service = tarot.TarotService()
    drawn = service.draw_cards(0)
    assert len(drawn) == 1


def test_draw_cards_attaches_reversed_flag():
    service = tarot.TarotService()
    drawn = service.draw_cards(3)
    for card in drawn:
        assert "reversed" in card
        assert isinstance(card["reversed"], bool)


def test_format_card_line_upright_vs_reversed():
    card = {
        "name": "The Fool",
        "meaning_up": "New beginnings",
        "meaning_rev": "Recklessness",
        "desc": "A card about fresh starts.",
    }
    upright = tarot._format_card_line({**card, "reversed": False})
    reversed_ = tarot._format_card_line({**card, "reversed": True})
    assert "Xuôi" in upright
    assert "New beginnings" in upright
    assert "Ngược" in reversed_
    assert "Recklessness" in reversed_
    assert "A card about fresh starts." in upright


def test_interpret_sync_rejects_empty_question():
    service = tarot.TarotService()
    drawn = service.draw_cards(1)
    result = service.interpret_sync("   ", drawn, "1 Lá")
    assert result.ok is False
    assert result.error


def test_spreads_cover_common_layouts():
    counts = {count for _, count in tarot.SPREADS}
    assert 1 in counts
    assert 3 in counts
    assert 5 in counts
