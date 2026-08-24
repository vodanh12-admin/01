"""
AI Tarot Reader — module trải bài Tarot + giải đoán bằng Gemini.

Kiến trúc:
  - TAROT_DECK: bộ bài đầy đủ 78 lá (Major + 4 chất Ẩn), nạp từ
    ``data/tarot_cards.json`` (xuôi/ngược + mô tả), fallback về bộ 22 lá
    Major Arcana rút gọn nếu file dữ liệu thiếu hoặc lỗi.
  - TarotService: bốc bài (kèm chiều xuôi/ngược ngẫu nhiên) + gọi Gemini
    (multi-key failover)
  - show_ui / build_tarot_ui: giao diện Tkinter (không block main thread)
"""

from __future__ import annotations

import json
import random
import threading
import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tkinter import messagebox, ttk

from app.clients.gemini_client import GeminiClient
from app.core.api_key_manager import ApiKeyManager, get_api_key_manager
from app.core.constants import DATA_DIR, DEFAULT_MODEL
from app.core.exceptions import ConfigurationError
from app.core.logging_config import get_logger
from module_AI.tarot_image_manager import get_tarot_image_manager

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------

TAROT_DATA_FILE: Path = DATA_DIR / "tarot_cards.json"

# Xác suất một lá bốc được rơi vào chiều Ngược (Reversed).
REVERSED_PROBABILITY = 0.3

# Bộ bài dự phòng (22 lá Major Arcana) — dùng khi TAROT_DATA_FILE thiếu
# hoặc không đọc được, để module luôn hoạt động được (đúng nguyên tắc
# "không được phá chức năng hiện tại").
_FALLBACK_DECK: list[dict[str, object]] = [
    {
        "name": name,
        "suit": "Major",
        "number": i,
        "meaning_up": meaning,
        "meaning_rev": meaning,
        "desc": "",
        "image": None,
    }
    for i, (name, meaning) in enumerate(
        [
            ("0. The Fool (Kẻ Khờ)", "Khởi đầu mới, tự do, phiêu lưu, tiềm năng."),
            ("I. The Magician (Phù Thủy)", "Sức mạnh, kỹ năng, sự tập trung, hành động."),
            ("II. The High Priestess (Nữ Tế)", "Trực giác, tri thức ẩn giấu, bí mật, tâm linh."),
            ("III. The Empress (Hoàng Hậu)", "Sự nuôi dưỡng, sáng tạo, trù phú, tự nhiên."),
            ("IV. The Emperor (Hoàng Đế)", "Quyền lực, cấu trúc, kỷ luật, sự kiểm soát."),
            ("V. The Hierophant (Giáo Hoàng)", "Truyền thống, niềm tin, giáo dục, sự phù hợp."),
            ("VI. The Lovers (Tình Nhân)", "Tình yêu, sự hòa hợp, mối quan hệ, lựa chọn."),
            ("VII. The Chariot (Cỗ Xe)", "Quyết tâm, chiến thắng, kiểm soát, tham vọng."),
            ("VIII. Strength (Sức Mạnh)", "Dũng cảm, kiên nhẫn, lòng trắc ẩn, tự chủ."),
            ("IX. The Hermit (Ẩn Sĩ)", "Chiêm nghiệm, tìm kiếm sự thật, cô độc, nội tâm."),
            ("X. Wheel of Fortune (Bánh Xe Vận Mệnh)", "May mắn, số phận, thay đổi, chu kỳ."),
            ("XI. Justice (Công Lý)", "Công bằng, sự thật, luật pháp, nguyên nhân - kết quả."),
            ("XII. The Hanged Man (Người Treo Cổ)", "Buông bỏ, góc nhìn mới, sự hy sinh, dừng lại."),
            ("XIII. Death (Cái Chết)", "Kết thúc, sự chuyển mình, thay đổi lớn, khởi đầu mới."),
            ("XIV. Temperance (Sự Chừng Mực)", "Cân bằng, kiên nhẫn, mục đích, sự dung hòa."),
            ("XV. The Devil (Ác Quỷ)", "Ràng buộc, cám dỗ, sự ám ảnh, vật chất."),
            ("XVI. The Tower (Tòa Tháp)", "Sự sụp đổ thấu suốt, hỗn loạn, thức tỉnh, biến cố."),
            ("XVII. The Star (Ngôi Sao)", "Hy vọng, niềm tin, sự chữa lành, cảm hứng."),
            ("XVIII. The Moon (Mặt Trăng)", "Ảo tưởng, sợ hãi, lo âu, tiềm thức."),
            ("XIX. The Sun (Mặt Trời)", "Vui vẻ, thành công, năng lượng, sự rõ ràng."),
            ("XX. Judgement (Phán Xét)", "Tỉnh thức, sự tha thứ, quyết định lớn, lời kêu gọi."),
            ("XXI. The World (Thế Giới)", "Hoàn thành, viên mãn, hành trình mới, kết nối."),
        ]
    )
]


def _load_tarot_deck(path: Path = TAROT_DATA_FILE) -> list[dict[str, object]]:
    """Nạp bộ bài 78 lá từ JSON. Trả về bộ dự phòng nếu file thiếu/hỏng.

    Mỗi lá có dạng:
      name, suit, number, meaning_up, meaning_rev, desc, image
    """
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        logger.warning("Không đọc được tarot_cards.json (%s), dùng bộ dự phòng.", exc)
        return _FALLBACK_DECK

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        logger.warning("tarot_cards.json không hợp lệ (%s), dùng bộ dự phòng.", exc)
        return _FALLBACK_DECK

    if not isinstance(data, list) or not data:
        logger.warning("tarot_cards.json rỗng hoặc sai định dạng, dùng bộ dự phòng.")
        return _FALLBACK_DECK

    deck: list[dict[str, object]] = []
    for entry in data:
        if not isinstance(entry, dict) or "name" not in entry:
            continue
        deck.append(
            {
                "name": entry.get("name", "Unknown"),
                "suit": entry.get("suit", "Major"),
                "number": entry.get("number", 0),
                "meaning_up": entry.get("meaning_up", "") or "",
                "meaning_rev": entry.get("meaning_rev", "") or "",
                "desc": entry.get("desc", "") or "",
                "image": entry.get("image"),
            }
        )
    return deck or _FALLBACK_DECK

TAROT_DECK: list[dict[str, object]] = _load_tarot_deck()

# (label hiển thị, số lá)
SPREADS: list[tuple[str, int]] = [
    ("1 Lá (Thông điệp nhanh / Lời khuyên ngày)", 1),
    ("3 Lá (Quá khứ - Hiện tại - Tương lai)", 3),
    ("3 Lá (Tình trạng - Thách thức - Lời khuyên)", 3),
    ("5 Lá (Tình huống - Trở ngại - Nền tảng - Lời khuyên - Kết quả)", 5),
]

DARK_BG = "#131314"
PANEL_BG = "#1E1E1F"
INPUT_BG = "#2D2D2E"
ACCENT = "#E2B714"
PURPLE = "#6200EE"
PURPLE_ACTIVE = "#3700B3"
TEXT_FG = "#E0E0E0"

PROMPT_TEMPLATE = """Bạn là một nhà đọc bài Tarot (Tarot Reader) chuyên nghiệp, tinh tế và đầy thấu cảm.

Câu hỏi của người dùng: "{question}"
Kiểu trải bài: {spread_type}
Các lá bài bốc được:
{cards_info}

Hãy phân tích và giải đoán chi tiết trải bài trên cho người dùng bằng tiếng Việt.
Cấu trúc bài đọc bao gồm:
1. Ý nghĩa ngắn gọn từng lá bài trong bối cảnh câu hỏi.
2. Sự kết nối và thông điệp tổng quan từ trải bài.
3. Lời khuyên chân thành và hướng đi tích cực cho người dùng.
"""


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


@dataclass
class TarotReading:
    ok: bool
    drawn_cards: list[dict[str, object]]
    text: str = ""
    error: str | None = None
    key_masked: str | None = None


class TarotService:
    """Bốc bài + gọi Gemini với failover multi-key."""

    def __init__(self, model: str | None = None) -> None:
        self.model = model or DEFAULT_MODEL
        self._manager = get_api_key_manager()

    def draw_cards(self, num_cards: int) -> list[dict[str, object]]:
        """Bốc `num_cards` lá không trùng lặp, mỗi lá kèm chiều xuôi/ngược
        được xác định ngẫu nhiên (xem REVERSED_PROBABILITY)."""
        n = max(1, min(num_cards, len(TAROT_DECK)))
        drawn = random.sample(TAROT_DECK, n)
        result: list[dict[str, object]] = []
        for card in drawn:
            reversed_ = random.random() < REVERSED_PROBABILITY
            result.append({
                **card,
                "reversed": reversed_,
                "orientation": "reversed" if reversed_ else "upright",
            })
        return result

    def interpret_sync(
        self,
        question: str,
        drawn_cards: list[dict[str, object]],
        spread_type: str,
    ) -> TarotReading:
        if not question.strip():
            return TarotReading(
                ok=False,
                drawn_cards=drawn_cards,
                error="Câu hỏi trống.",
            )
        if not self._manager.has_keys():
            return TarotReading(
                ok=False,
                drawn_cards=drawn_cards,
                error=(
                    "Chưa cấu hình GEMINI_API_KEY. "
                    "Mở Chat Bot → 🔑 API Keys hoặc tạo file .env."
                ),
            )

        cards_info = "\n".join(_format_card_line(c) for c in drawn_cards)
        prompt = PROMPT_TEMPLATE.format(
            question=question.strip(),
            spread_type=spread_type,
            cards_info=cards_info,
        )

        max_attempts = max(1, self._manager.key_count())
        last_error: str | None = None

        try:
            client = GeminiClient()
        except ConfigurationError as exc:
            return TarotReading(ok=False, drawn_cards=drawn_cards, error=str(exc))

        for attempt in range(max_attempts):
            try:
                response = client.generate_content(self.model, prompt)
                text = getattr(response, "text", None) or ""
                if not text.strip():
                    text = "Gemini không trả về nội dung nào."
                return TarotReading(
                    ok=True,
                    drawn_cards=drawn_cards,
                    text=text,
                    key_masked=client.current_key_masked(),
                )
            except Exception as exc:
                last_error = str(exc)
                logger.warning(
                    "Tarot Gemini failed (attempt %s/%s): %s",
                    attempt + 1,
                    max_attempts,
                    exc,
                )
                if not ApiKeyManager.is_quota_or_auth_error(exc):
                    break
                if attempt >= max_attempts - 1:
                    break
                if not client.rotate_key():
                    break

        return TarotReading(
            ok=False,
            drawn_cards=drawn_cards,
            error=f"Lỗi khi kết nối với Gemini API: {last_error}",
            key_masked=client.current_key_masked() if client else None,
        )

    def interpret_async(
        self,
        question: str,
        drawn_cards: list[dict[str, object]],
        spread_type: str,
        on_done: Callable[[TarotReading], None],
    ) -> None:
        def worker() -> None:
            result = self.interpret_sync(question, drawn_cards, spread_type)
            on_done(result)

        threading.Thread(target=worker, daemon=True, name="tarot-gemini").start()


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------


def _spread_count(label: str) -> int:
    for name, count in SPREADS:
        if name == label:
            return count
    return 3 if "3 Lá" in label else 1


def _format_card_line(card: dict[str, object]) -> str:
    """Một dòng mô tả lá bài cho prompt Gemini, gồm chiều xuôi/ngược,
    ý nghĩa tương ứng và mô tả ngắn (nếu có)."""
    reversed_ = bool(card.get("reversed"))
    orientation = "Ngược (Reversed)" if reversed_ else "Xuôi (Upright)"
    meaning = card.get("meaning_rev") if reversed_ else card.get("meaning_up")
    meaning = meaning or card.get("meaning") or ""
    desc = card.get("desc") or ""
    line = f"- {card['name']} ({orientation}): {meaning}"
    if desc:
        line += f"\n  Mô tả: {desc}"
    return line


def build_tarot_ui(parent: tk.Misc) -> tk.Frame:
    """Tạo giao diện Tarot nhúng vào tab Notebook."""
    service = TarotService()

    container = tk.Frame(parent, bg=DARK_BG)
    container.pack(fill="both", expand=True, padx=15, pady=15)

    # Title
    tk.Label(
        container,
        text="🔮 AI TAROT READER (GEMINI)",
        fg=ACCENT,
        bg=DARK_BG,
        font=("Arial", 16, "bold"),
    ).pack(pady=(0, 10))

    # Question
    input_frame = tk.Frame(container, bg=PANEL_BG, bd=1, relief="solid")
    input_frame.pack(fill="x", pady=5)

    tk.Label(
        input_frame,
        text="Nhập câu hỏi hoặc băn khoăn của bạn:",
        fg="#FFFFFF",
        bg=PANEL_BG,
        font=("Arial", 10, "bold"),
    ).pack(anchor="w", padx=10, pady=(10, 2))

    entry_question = tk.Entry(
        input_frame,
        font=("Arial", 11),
        bg=INPUT_BG,
        fg="#FFFFFF",
        insertbackground="white",
        relief="flat",
    )
    entry_question.pack(fill="x", padx=10, pady=(0, 10), ipady=4)

    # Controls
    ctrl_frame = tk.Frame(container, bg=DARK_BG)
    ctrl_frame.pack(fill="x", pady=5)

    tk.Label(
        ctrl_frame,
        text="Kiểu trải bài:",
        fg="#CCCCCC",
        bg=DARK_BG,
        font=("Arial", 10),
    ).pack(side="left", padx=(0, 5))

    spread_var = tk.StringVar(value=SPREADS[1][0])
    spread_combo = ttk.Combobox(
        ctrl_frame,
        textvariable=spread_var,
        state="readonly",
        values=[s[0] for s in SPREADS],
        width=40,
    )
    spread_combo.pack(side="left", padx=5)

    btn_draw = tk.Button(
        ctrl_frame,
        text="✨ Bốc Bài & Giải Đáp",
        bg=PURPLE,
        fg="#FFFFFF",
        font=("Arial", 10, "bold"),
        activebackground=PURPLE_ACTIVE,
        activeforeground="#FFFFFF",
        cursor="hand2",
        bd=0,
        padx=12,
        pady=4,
    )
    btn_draw.pack(side="right", padx=5)

    # Drawn cards
    cards_frame = tk.Frame(container, bg=PANEL_BG)
    cards_frame.pack(fill="x", pady=10)

    # Result
    output_frame = tk.Frame(container, bg=DARK_BG)
    output_frame.pack(fill="both", expand=True, pady=5)

    txt_result = tk.Text(
        output_frame,
        wrap="word",
        bg=PANEL_BG,
        fg=TEXT_FG,
        font=("Arial", 10),
        padx=10,
        pady=10,
        relief="flat",
        highlightthickness=0,
    )
    scrollbar = ttk.Scrollbar(output_frame, command=txt_result.yview)
    txt_result.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side="right", fill="y")
    txt_result.pack(side="left", fill="both", expand=True)

    status_var = tk.StringVar(value="")
    tk.Label(
        container,
        textvariable=status_var,
        fg="#A8C7FA",
        bg=DARK_BG,
        font=("Arial", 9),
        anchor="w",
    ).pack(fill="x", pady=(4, 0))

    def set_busy(busy: bool) -> None:
        state = "disabled" if busy else "normal"
        btn_draw.configure(
            state=state,
            text="🔮 Đang bốc bài & giải mã..." if busy else "✨ Bốc Bài & Giải Đáp",
        )
        entry_question.configure(state=state)
        spread_combo.configure(state="disabled" if busy else "readonly")

    def clear_cards() -> None:
        for widget in cards_frame.winfo_children():
            widget.destroy()
        # Giữ reference ảnh để PhotoImage không bị GC
        cards_frame._photos = []  # type: ignore[attr-defined]

    def show_cards(cards: list[dict[str, object]]) -> None:
        clear_cards()
        img_mgr = get_tarot_image_manager()
        photos: list = []
        for card in cards:
            reversed_ = bool(card.get("reversed"))
            cell = tk.Frame(cards_frame, bg=PANEL_BG)
            cell.pack(side="left", expand=True, fill="both", padx=6, pady=6)

            photo = img_mgr.get_photo(card, size=(110, 176))
            if photo is not None:
                photos.append(photo)
                tk.Label(cell, image=photo, bg=PANEL_BG).pack(pady=(4, 2))
            else:
                tk.Label(
                    cell,
                    text="🃏",
                    bg=PANEL_BG,
                    fg=ACCENT,
                    font=("Arial", 28),
                ).pack(pady=(4, 2))

            label_text = f"{card['name']}"
            label_text += "\n(Ngược)" if reversed_ else "\n(Xuôi)"
            meaning = card.get("meaning_rev") if reversed_ else card.get("meaning_up")
            tk.Label(
                cell,
                text=label_text,
                bg=PANEL_BG,
                fg="#FF8A80" if reversed_ else ACCENT,
                font=("Arial", 9, "bold"),
                justify="center",
                wraplength=120,
            ).pack()
            if meaning:
                tk.Label(
                    cell,
                    text=str(meaning)[:80] + ("…" if len(str(meaning)) > 80 else ""),
                    bg=PANEL_BG,
                    fg=TEXT_FG,
                    font=("Arial", 8),
                    justify="center",
                    wraplength=120,
                ).pack(pady=(2, 4))
        cards_frame._photos = photos  # type: ignore[attr-defined]

    def on_result(reading: TarotReading) -> None:
        def update() -> None:
            set_busy(False)
            txt_result.delete("1.0", tk.END)
            if reading.ok:
                txt_result.insert(tk.END, reading.text)
                if reading.key_masked:
                    status_var.set(f"Đã giải bằng key: {reading.key_masked}")
            else:
                txt_result.insert(tk.END, reading.error or "Lỗi không xác định.")
                status_var.set("Thất bại — kiểm tra API key hoặc thử lại.")
                messagebox.showerror(
                    "Lỗi Tarot",
                    reading.error or "Không thể giải bài.",
                    parent=parent,
                )

        try:
            parent.after(0, update)
        except tk.TclError:
            # Tab đã đóng
            pass

    def on_draw_click() -> None:
        question = entry_question.get().strip()
        if not question:
            messagebox.showwarning(
                "Cảnh báo",
                "Vui lòng nhập câu hỏi trước khi bốc bài!",
                parent=parent,
            )
            return

        spread_type = spread_var.get()
        num_cards = _spread_count(spread_type)
        drawn = service.draw_cards(num_cards)

        set_busy(True)
        status_var.set("Đang kết nối Gemini…")
        txt_result.delete("1.0", tk.END)
        txt_result.insert(tk.END, "Đang kết nối tới trí tuệ AI Tarot...\n\n")
        show_cards(drawn)

        service.interpret_async(question, drawn, spread_type, on_result)

    btn_draw.configure(command=on_draw_click)
    entry_question.bind("<Return>", lambda _e: on_draw_click())

    return container


def show_ui(parent: tk.Misc) -> tk.Frame:
    """Entry point chuẩn cho TabManager (giống weather, wiki_search…)."""
    return build_tarot_ui(parent)
