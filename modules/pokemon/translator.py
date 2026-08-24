"""Vietnamese translations for Pokémon TCG fields."""

from __future__ import annotations

from typing import Any

TYPE_TRANSLATIONS = {
    "Colorless": "Không màu (Thường)",
    "Darkness": "Bóng tối",
    "Dragon": "Rồng",
    "Fairy": "Tiên",
    "Fighting": "Đấu sĩ",
    "Fire": "Lửa",
    "Grass": "Cỏ",
    "Lightning": "Sét",
    "Metal": "Thép",
    "Psychic": "Tâm linh",
    "Water": "Nước",
}

RARITY_TRANSLATIONS = {
    "Common": "Phổ thông",
    "Uncommon": "Khá hiếm",
    "Rare": "Hiếm",
    "Ultra Rare": "Cực hiếm",
    "Secret Rare": "Bí mật",
    "Illustration Rare": "Họa sĩ đặc biệt",
    "Special Illustration Rare": "Cực hiếm đặc biệt",
}


def translate_type(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return ", ".join(TYPE_TRANSLATIONS.get(str(item), str(item)) for item in value)
    return TYPE_TRANSLATIONS.get(str(value), str(value))


def translate_rarity(value: Any) -> str:
    return RARITY_TRANSLATIONS.get(str(value), str(value))


def format_card_info(card: Any) -> str:
    """Build the multi-line info panel text for a card object."""
    info: list[str] = []

    name = getattr(card, "name", "Không rõ")
    card_id = getattr(card, "id", "N/A")
    local_id = getattr(card, "localId", "N/A")
    illustrator = getattr(card, "illustrator", "Chưa rõ")
    rarity = getattr(card, "rarity", "Chưa rõ")
    hp = getattr(card, "hp", "N/A")
    stage = getattr(card, "stage", "N/A")
    types = getattr(card, "types", None)

    info.append(f"📌 {str(name).upper()}")
    info.append("━" * 35)
    info.append(f"• Mã thẻ (ID)    : {card_id}")
    info.append(f"• Mã nội bộ      : {local_id}")
    info.append(f"• Họa sĩ         : {illustrator}")
    info.append(f"• Độ hiếm        : {translate_rarity(rarity)}")
    info.append(f"• Máu (HP)       : {hp}")

    if types:
        translated_types = [translate_type(t) for t in types]
        info.append(f"• Hệ             : {', '.join(translated_types)}")
    else:
        info.append("• Hệ             : N/A")

    info.append(f"• Cấp độ         : {stage}")
    info.append("")

    card_set = getattr(card, "set", None)
    if card_set:
        info.append(f"📦 BỘ THẺ (SET): {getattr(card_set, 'name', 'N/A')}")
        info.append(f"• Mã bộ thẻ      : {getattr(card_set, 'id', 'N/A')}")
        info.append("")

    attacks = getattr(card, "attacks", None)
    if attacks:
        info.append("⚔️ CHIÊU THỨC:")
        for attack in attacks:
            attack_name = getattr(attack, "name", "Không rõ")
            costs = getattr(attack, "cost", []) or []
            damage = getattr(attack, "damage", "0")
            effect = getattr(attack, "effect", "")
            translated_costs = ", ".join(translate_type(c) for c in costs) if costs else "Không tốn"
            info.append(f"  ▸ {attack_name} [{translated_costs}] | Sát thương: {damage}")
            if effect:
                info.append(f"    Chi tiết: {effect}")
        info.append("")

    abilities = getattr(card, "abilities", None)
    if abilities:
        info.append("🌟 KHẢ NĂNG ĐẶC BIỆT:")
        for ability in abilities:
            ability_name = getattr(ability, "name", "Không rõ")
            ability_type = getattr(ability, "type", "Kỹ năng")
            effect = getattr(ability, "effect", "")
            info.append(f"  ▸ {ability_name} ({ability_type}): {effect}")
        info.append("")

    weaknesses = getattr(card, "weaknesses", None)
    if weaknesses:
        info.append("🛡️ ĐIỂM YẾU:")
        for weakness in weaknesses:
            info.append(
                f"  ▸ Hệ: {translate_type(getattr(weakness, 'type', ''))} | "
                f"Hệ số: {getattr(weakness, 'value', '')}"
            )
        info.append("")

    resistances = getattr(card, "resistances", None)
    if resistances:
        info.append("🛡️ KHÁNG:")
        for resistance in resistances:
            info.append(
                f"  ▸ Hệ: {translate_type(getattr(resistance, 'type', ''))} | "
                f"Hệ số: {getattr(resistance, 'value', '')}"
            )
        info.append("")

    retreat = getattr(card, "retreat", None)
    if retreat is not None:
        info.append(f"🏃 Chi phí rút lui: {retreat}")

    return "\n".join(info)
