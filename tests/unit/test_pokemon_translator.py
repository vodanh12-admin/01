from modules.pokemon.translator import (
    format_card_info,
    translate_rarity,
    translate_type,
)


def test_translate_type_single():
    assert "Lửa" in translate_type("Fire")


def test_translate_type_list():
    result = translate_type(["Fire", "Water"])
    assert "Lửa" in result and "Nước" in result


def test_translate_rarity():
    assert translate_rarity("Rare") == "Hiếm"


def test_format_card_info():
    class Card:
        name = "Pikachu"
        id = "base1-58"
        localId = "58"
        illustrator = "Mitsuhiro Arita"
        rarity = "Common"
        hp = 40
        stage = "Basic"
        types = ["Lightning"]
        set = None
        attacks = None
        abilities = None
        weaknesses = None
        resistances = None
        retreat = 1

    text = format_card_info(Card())
    assert "PIKACHU" in text
    assert "base1-58" in text
    assert "Phổ thông" in text
