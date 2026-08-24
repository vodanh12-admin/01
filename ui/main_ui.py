"""Main application shell — tabbed UI + theme-aware styling."""

from __future__ import annotations

import sys
import tkinter as tk
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, ttk

project_root = Path(__file__).resolve().parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

# Runtime dirs + logging (fail-soft)
try:
    (project_root / "data").mkdir(parents=True, exist_ok=True)
    (project_root / "logs").mkdir(parents=True, exist_ok=True)
    from app.core.logging_config import get_logger, setup_logging

    setup_logging()
    _logger = get_logger("ui.main_ui")
except Exception:  # noqa: BLE001 — logging bootstrap
    import logging

    _logger = logging.getLogger("ui.main_ui")

import about as about_app
from module_AI.AI_Waifu import build_ai_waifu_ui
from module_AI.Chat_bot import build_chatbot_ui
from module_AI import tarot, tts_ui
from modules import (
    Barcode,
    calculator,
    camera,
    clock,
    countdown,
    media_player,
    game,
    periodic_table,
    pokemon,
    qr_code,
    video_music_dowloader,
    weather,
    wiki_search,
)
from ui.theme import apply_to_root, get_theme, list_presets, on_theme_change, set_theme, ThemeTokens
from app.core.api_key_manager import get_api_key_manager

root: tk.Tk | None = None
notebook: ttk.Notebook | None = None
open_tabs: dict = {}
tab_counter = 0
tab_manager = None  # set after root init


class TabManager:
    CLOSE_WIDTH = 34

    def __init__(self, notebook_widget: ttk.Notebook) -> None:
        self.notebook = notebook_widget
        self.tabs: dict = {}

    def create_tab(self, title: str, builder=None):
        t = get_theme()
        frame = tk.Frame(self.notebook, bg=t.bg_main)
        self.notebook.add(frame, text=f"{title}   ×", padding=0)
        tab_id = str(frame)
        self.tabs[tab_id] = {"frame": frame, "title": title, "builder": builder}
        self.notebook.select(frame)
        if builder:
            try:
                builder(frame)
            except Exception as exc:  # noqa: BLE001 — module boundary
                self.show_error(frame, title, exc)
                _logger.exception("Failed to build tab %s", title)
        return frame

    @staticmethod
    def show_error(frame: tk.Misc, title: str, exc: BaseException) -> None:
        t = get_theme()
        error_frame = tk.Frame(frame, bg=t.bg_main)
        error_frame.pack(fill="both", expand=True)
        tk.Label(
            error_frame,
            text=f"Lỗi khởi tạo module: {title}",
            fg=t.danger,
            bg=t.bg_main,
            font=t.font_title,
        ).pack(pady=(40, 10))
        tk.Label(
            error_frame,
            text=str(exc),
            fg=t.fg_muted,
            bg=t.bg_main,
            font=t.font_main,
            wraplength=900,
            justify="left",
        ).pack(padx=30, pady=10)

    def get_tab_index(self, x: int, y: int):
        try:
            return self.notebook.index(f"@{x},{y}")
        except tk.TclError:
            return None

    def is_close_click(self, index: int, x: int, y: int) -> bool:
        try:
            bbox = self.notebook.bbox(index)
            if not bbox:
                return False
            tab_x, _, tab_width, _ = bbox
            local_x = x - tab_x
            return tab_width - self.CLOSE_WIDTH <= local_x <= tab_width
        except tk.TclError:
            return False

    def close_tab_by_index(self, index: int) -> None:
        try:
            tabs = self.notebook.tabs()
            if not (0 <= index < len(tabs)):
                return
            tab_id = tabs[index]
            frame = (
                self.notebook.nametowidget(tab_id)
                if tab_id in self.notebook.children
                else None
            )
            if frame is not None:
                cleanup = getattr(frame, "_tab_cleanup", None)
                if callable(cleanup):
                    try:
                        cleanup()
                    except Exception as exc:  # noqa: BLE001 — cleanup boundary
                        _logger.warning("Tab cleanup failed: %s", exc, exc_info=True)
            self.notebook.forget(tab_id)
            self.tabs.pop(tab_id, None)
            if frame:
                frame.destroy()
            remaining = self.notebook.tabs()
            if remaining:
                new_index = min(index, len(remaining) - 1)
                self.notebook.select(remaining[new_index])
        except tk.TclError:
            pass

    def close_current_tab(self) -> None:
        try:
            current = self.notebook.select()
            if current:
                self.close_tab_by_index(self.notebook.tabs().index(current))
        except (ValueError, tk.TclError):
            pass

    def on_middle_click(self, event) -> str | None:
        index = self.get_tab_index(event.x, event.y)
        if index is not None:
            self.close_tab_by_index(index)
            return "break"
        return None

    def on_left_click(self, event) -> str | None:
        index = self.get_tab_index(event.x, event.y)
        if index is not None and self.is_close_click(index, event.x, event.y):
            self.close_tab_by_index(index)
            return "break"
        return None

    def bind_events(self) -> None:
        self.notebook.bind("<Button-1>", self.on_left_click, add="+")
        self.notebook.bind("<Button-2>", self.on_middle_click, add="+")
        if root is not None:
            root.bind(
                "<Control-w>",
                lambda _e: (self.close_current_tab(), "break"),
            )


# ---------------------------------------------------------------------------
# Module builders
# ---------------------------------------------------------------------------

def build_pokemon_ui(parent: tk.Misc) -> None:
    t = get_theme()
    if pokemon and hasattr(pokemon, "PokemonApp"):
        pokemon.PokemonApp(parent)
    elif pokemon and hasattr(pokemon, "show_ui"):
        pokemon.show_ui(parent)
    else:
        tk.Label(
            parent,
            text="Module Pokemon đã được kết nối!",
            fg=t.fg_text,
            bg=t.bg_main,
            font=t.font_title,
        ).pack(expand=True)


def open_pokemon_card() -> None:
    global tab_counter
    tab_counter += 1
    tab_manager.create_tab(
        title=f"Card Pokemon {tab_counter}", builder=build_pokemon_ui
    )


def build_video_music_downloader_ui(parent: tk.Misc) -> None:
    t = get_theme()
    if video_music_dowloader and hasattr(
        video_music_dowloader, "VideoMusicDownloaderApp"
    ):
        video_music_dowloader.VideoMusicDownloaderApp(parent)
    elif video_music_dowloader and hasattr(video_music_dowloader, "show_ui"):
        video_music_dowloader.show_ui(parent)
    else:
        tk.Label(
            parent,
            text="Module Video Music Downloader đã được kết nối!",
            fg=t.fg_text,
            bg=t.bg_main,
            font=t.font_title,
        ).pack(expand=True)


def build_periodic_table_ui(parent: tk.Misc) -> None:
    t = get_theme()
    if getattr(periodic_table, "_MENDELEEV_IMPORT_ERROR", None):
        tk.Label(
            parent,
            text=(
                "Thiếu thư viện 'mendeleev'. Chạy:\n"
                "    pip install mendeleev"
            ),
            fg=t.danger,
            bg=t.bg_main,
            font=t.font_main,
        ).pack(expand=True)
        return
    periodic_table.PeriodicTableApp(parent)


def open_chat_bot() -> None:
    tab_manager.create_tab(
        title="Chat Bot",
        builder=lambda parent: build_chatbot_ui(parent).pack(
            fill="both", expand=True
        ),
    )


def open_ai_waifu() -> None:
    tab_manager.create_tab(title="AI Waifu", builder=build_ai_waifu_ui)


def open_video_music_downloader() -> None:
    tab_manager.create_tab(
        title="Video Music Downloader", builder=build_video_music_downloader_ui
    )


def open_game() -> None:
    tab_manager.create_tab(title="Game Boy", builder=game.show_ui)


def build_api_keys_ui(parent: tk.Misc) -> None:
    """Trang quản lý Gemini API keys, dùng cùng style với shell chính."""
    t = get_theme()
    manager = get_api_key_manager()
    parent.configure(bg=t.bg_main)

    header = tk.Frame(parent, bg=t.bg_main)
    header.pack(fill="x", padx=24, pady=(22, 10))
    tk.Label(header, text="Gemini API", bg=t.bg_main, fg=t.accent,
             font=t.font_title).pack(anchor="w")
    tk.Label(header, text="Mỗi dòng một key. Key hết quota sẽ tự chuyển sang key tiếp theo.",
             bg=t.bg_main, fg=t.fg_muted, font=t.font_main,
             wraplength=760, justify="left").pack(anchor="w", pady=(4, 0))

    body = tk.Frame(parent, bg=t.bg_main)
    body.pack(fill="both", expand=True, padx=24, pady=8)
    body.columnconfigure(0, weight=1)
    body.rowconfigure(1, weight=1)
    tk.Label(body, text="Danh sách API key", bg=t.bg_main, fg=t.fg_text,
             font=t.font_bold).grid(row=0, column=0, sticky="w", pady=(0, 6))

    text_frame = tk.Frame(body, bg=t.bg_card, highlightthickness=1,
                          highlightbackground=t.border)
    text_frame.grid(row=1, column=0, sticky="nsew")
    text_frame.rowconfigure(0, weight=1)
    text_frame.columnconfigure(0, weight=1)
    scroll = ttk.Scrollbar(text_frame)
    scroll.grid(row=0, column=1, sticky="ns")
    keys_text = tk.Text(text_frame, wrap="none", bg=t.bg_input, fg=t.fg_text,
                        insertbackground=t.fg_text, bd=0, highlightthickness=0,
                        font=t.font_code, yscrollcommand=scroll.set)
    keys_text.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)
    scroll.configure(command=keys_text.yview)
    existing = manager.get_keys()
    if existing:
        keys_text.insert("1.0", "\n".join(existing))

    footer = tk.Frame(parent, bg=t.bg_main)
    footer.pack(fill="x", padx=24, pady=(8, 22))
    status = tk.StringVar()
    tk.Label(footer, textvariable=status, bg=t.bg_main, fg=t.fg_muted,
             font=t.font_main).pack(side="left", fill="x", expand=True, anchor="w")

    def refresh_status() -> None:
        count = manager.key_count()
        current = manager.current_index() + 1 if count else 0
        status.set(f"{count} key(s) | Đang dùng #{current}: {manager.mask_key()}")

    def save_keys() -> None:
        tokens: list[str] = []
        for line in keys_text.get("1.0", "end").splitlines():
            tokens.extend(part.strip() for part in line.split(",") if part.strip())
        manager.set_keys(tokens, persist=True)
        refresh_status()

    tk.Button(footer, text="Lưu API", command=save_keys, bg=t.accent,
              fg=t.fg_on_accent, activebackground=t.accent_hover,
              activeforeground=t.fg_on_accent, bd=0, font=t.font_bold,
              padx=16, pady=7, cursor="hand2").pack(side="right")
    refresh_status()


def build_settings_ui(parent: tk.Misc) -> None:
    """Trang cài đặt chung cho theme, Gemini và OpenWeather."""
    t = get_theme()
    manager = get_api_key_manager()
    weather_key = weather.load_api_key()
    parent.configure(bg=t.bg_main)

    scroll_container = tk.Frame(parent, bg=t.bg_main)
    scroll_container.pack(fill="both", expand=True)
    canvas = tk.Canvas(scroll_container, bg=t.bg_main, highlightthickness=0,
                       bd=0)
    scrollbar = ttk.Scrollbar(scroll_container, orient="vertical",
                              command=canvas.yview)
    canvas.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side="right", fill="y")
    canvas.pack(side="left", fill="both", expand=True)

    content = tk.Frame(canvas, bg=t.bg_main)
    content_window = canvas.create_window((24, 22), window=content,
                                          anchor="nw")

    def update_scroll_region(_event=None) -> None:
        canvas.configure(scrollregion=canvas.bbox("all"))

    def resize_content(event) -> None:
        canvas.itemconfigure(content_window, width=max(event.width - 48, 1))

    content.bind("<Configure>", update_scroll_region)
    canvas.bind("<Configure>", resize_content)
    tk.Label(content, text="Cài đặt", bg=t.bg_main, fg=t.accent,
             font=t.font_title).pack(anchor="w")
    tk.Label(content, text="Chủ đề và khóa API dùng chung cho toàn bộ ứng dụng.",
             bg=t.bg_main, fg=t.fg_muted, font=t.font_main).pack(anchor="w", pady=(4, 18))

    panel = tk.Frame(content, bg=t.bg_card, highlightthickness=1,
                     highlightbackground=t.border)
    panel.pack(fill="x", anchor="n")
    selected = tk.StringVar(value=t.name)
    tk.Label(panel, text="Chủ đề màu", bg=t.bg_card, fg=t.fg_text,
             font=t.font_bold).pack(anchor="w", padx=18, pady=(16, 8))
    for name in list_presets():
        tk.Radiobutton(panel, text=name, variable=selected, value=name,
                       bg=t.bg_card, fg=t.fg_text, selectcolor=t.bg_input,
                       activebackground=t.bg_hover, activeforeground=t.fg_text,
                       font=t.font_main, anchor="w").pack(fill="x", padx=18, pady=2)

    custom_frame = tk.Frame(panel, bg=t.bg_card)
    custom_frame.pack(fill="x", padx=18, pady=(10, 16))
    custom_color = tk.StringVar(value=t.bg_main)

    def choose_custom_color():
        result = colorchooser.askcolor(color=custom_color.get(), parent=parent)
        if result[1]:
            custom_color.set(result[1])
            color_button.config(bg=result[1])
            selected.set("Màu riêng")

    tk.Label(custom_frame, text="Tùy chỉnh riêng", bg=t.bg_card, fg=t.fg_text,
             font=t.font_bold).pack(anchor="w", pady=(0, 6))
    color_row = tk.Frame(custom_frame, bg=t.bg_card)
    color_row.pack(fill="x", pady=2)
    tk.Label(color_row, text="Màu nền", bg=t.bg_card, fg=t.fg_muted,
             font=t.font_main).pack(side="left")
    color_button = tk.Button(color_row, bg=custom_color.get(), width=5,
                             relief="flat", bd=0, command=choose_custom_color)
    color_button.pack(side="left", padx=10)

    api_panel = tk.Frame(content, bg=t.bg_card, highlightthickness=1,
                         highlightbackground=t.border)
    api_panel.pack(fill="x", pady=(16, 0))
    tk.Label(api_panel, text="API Gemini", bg=t.bg_card, fg=t.fg_text,
             font=t.font_bold).pack(anchor="w", padx=18, pady=(14, 6))
    gemini_text = tk.Text(api_panel, height=4, wrap="none", bg=t.bg_input,
                          fg=t.fg_text, insertbackground=t.fg_text, bd=0,
                          highlightthickness=0, font=t.font_code)
    gemini_text.pack(fill="x", padx=18, pady=(0, 12))
    gemini_keys = manager.get_keys()
    if gemini_keys:
        gemini_text.insert("1.0", "\n".join(gemini_keys))
    tk.Label(api_panel, text="API thời tiết (OpenWeather)", bg=t.bg_card,
             fg=t.fg_text, font=t.font_bold).pack(anchor="w", padx=18, pady=(14, 6))
    weather_var = tk.StringVar(value=weather_key)
    tk.Entry(api_panel, textvariable=weather_var, show="*", bg=t.bg_input,
             fg=t.fg_text, insertbackground=t.fg_text, relief="flat",
             font=t.font_main).pack(fill="x", padx=18, pady=(0, 14), ipady=6)

    def apply_theme() -> None:
        if selected.get() == "Màu riêng":
            base = get_theme()
            theme_to_apply = ThemeTokens(
                **{**base.__dict__, "name": "Custom",
                   "bg_main": custom_color.get()}
            )
            set_theme(theme_to_apply, persist=True)
        else:
            set_theme(selected.get(), persist=True)
        gemini_tokens = [line.strip() for line in gemini_text.get("1.0", "end").splitlines()
                         if line.strip()]
        manager.set_keys(gemini_tokens, persist=True)
        weather.save_api_key(weather_var.get().strip())
        apply_to_root(root)

    apply_button = tk.Button(content, text="Áp dụng", command=apply_theme, bg=t.accent,
              fg=t.fg_on_accent, activebackground=t.accent_hover,
              activeforeground=t.fg_on_accent, bd=0, font=t.font_bold,
              padx=16, pady=7, cursor="hand2")
    apply_button.pack(anchor="w", pady=(0, 14), before=panel)


# ---------------------------------------------------------------------------
# Theme settings dialog
# ---------------------------------------------------------------------------

def open_theme_settings() -> None:
    """Dialog chọn preset theme — áp dụng ngay + persist."""
    t = get_theme()
    win = tk.Toplevel(root)
    win.title("Tùy chỉnh giao diện")
    win.geometry("420x380")
    win.minsize(380, 320)
    win.configure(bg=t.bg_main)
    win.transient(root)
    win.grab_set()

    tk.Label(
        win,
        text="🎨 Chọn chủ đề màu",
        fg=t.accent,
        bg=t.bg_main,
        font=t.font_title,
    ).pack(anchor="w", padx=20, pady=(18, 8))

    tk.Label(
        win,
        text="Theme áp dụng cho cửa sổ chính và tab mới.\n"
        "Một số module đã mở có thể cần đóng/mở lại để nhận màu mới.",
        fg=t.fg_muted,
        bg=t.bg_main,
        font=t.font_main,
        justify="left",
    ).pack(anchor="w", padx=20, pady=(0, 12))

    # Preview swatches
    preview = tk.Frame(win, bg=t.bg_card, highlightthickness=1, highlightbackground=t.border)
    preview.pack(fill="x", padx=20, pady=8)

    swatch_row = tk.Frame(preview, bg=t.bg_card)
    swatch_row.pack(fill="x", padx=12, pady=12)

    def _swatch(parent, color: str, label: str) -> None:
        cell = tk.Frame(parent, bg=t.bg_card)
        cell.pack(side="left", padx=6)
        box = tk.Frame(cell, bg=color, width=36, height=36, highlightthickness=1, highlightbackground=t.border)
        box.pack()
        box.pack_propagate(False)
        tk.Label(cell, text=label, fg=t.fg_muted, bg=t.bg_card, font=("Segoe UI", 8)).pack()

    _swatch(swatch_row, t.bg_main, "Main")
    _swatch(swatch_row, t.bg_card, "Card")
    _swatch(swatch_row, t.bg_input, "Input")
    _swatch(swatch_row, t.accent, "Accent")
    _swatch(swatch_row, t.fg_text, "Text")

    selected = tk.StringVar(value=t.name)
    chosen_color = tk.StringVar(value=t.bg_main)
    custom_row = tk.Frame(win, bg=t.bg_main)
    custom_row.pack(fill="x", padx=20, pady=(0, 8))

    def choose_color():
        result = colorchooser.askcolor(color=chosen_color.get(), parent=win)
        if result[1]:
            chosen_color.set(result[1])
            color_preview.config(bg=result[1])

    tk.Label(custom_row, text="Màu nền", bg=t.bg_main, fg=t.fg_text,
             font=t.font_bold).pack(side="left")
    color_preview = tk.Button(custom_row, bg=chosen_color.get(), width=4,
                              relief="flat", command=choose_color)
    color_preview.pack(side="left", padx=8)

    list_frame = tk.Frame(win, bg=t.bg_main)
    list_frame.pack(fill="both", expand=True, padx=20, pady=8)

    for name in list_presets():
        rb = tk.Radiobutton(
            list_frame,
            text=name,
            variable=selected,
            value=name,
            bg=t.bg_main,
            fg=t.fg_text,
            selectcolor=t.bg_input,
            activebackground=t.bg_hover,
            activeforeground=t.fg_text,
            font=t.font_main,
            anchor="w",
        )
        rb.pack(fill="x", pady=2)

    def apply_and_close() -> None:
        name = selected.get()
        base = get_theme() if name == t.name else set_theme(name, persist=False)
        new_t = ThemeTokens(**{**base.__dict__, "name": "Custom", "bg_main": chosen_color.get()})
        set_theme(new_t, persist=True)
        apply_to_root(root)
        # Refresh menu colors if possible
        try:
            root.config(menu=root["menu"])  # force redraw
        except tk.TclError:
            pass
        messagebox.showinfo(
            "Đã áp dụng",
            f"Theme «{new_t.name}» đã được lưu.\n"
            "Tab mới sẽ dùng màu mới ngay.\n"
            "Đóng/mở lại tab cũ nếu cần đồng bộ màu.",
            parent=win,
        )
        win.destroy()

    btn_row = tk.Frame(win, bg=t.bg_main)
    btn_row.pack(fill="x", padx=20, pady=(4, 16))

    tk.Button(
        btn_row,
        text="Áp dụng",
        command=apply_and_close,
        bg=t.accent,
        fg=t.fg_on_accent,
        activebackground=t.accent_hover,
        activeforeground=t.fg_on_accent,
        bd=0,
        font=t.font_bold,
        padx=16,
        pady=8,
        cursor="hand2",
    ).pack(side="left")

    tk.Button(
        btn_row,
        text="Hủy",
        command=win.destroy,
        bg=t.bg_card,
        fg=t.fg_text,
        activebackground=t.bg_hover,
        bd=0,
        font=t.font_main,
        padx=14,
        pady=8,
        cursor="hand2",
    ).pack(side="left", padx=8)


# ---------------------------------------------------------------------------
# Bootstrap
# ---------------------------------------------------------------------------

root = tk.Tk()
root.title("Poket_AI")
root.geometry("980x640")
root.minsize(640, 420)

# Theme already loaded at import of ui.theme; apply to root + ttk
apply_to_root(root)

notebook = ttk.Notebook(root)
notebook.pack(fill="both", expand=True)

tab_manager = TabManager(notebook)
tab_manager.bind_events()

# Re-apply ttk when theme changes (open tabs keep old colors until reopened)
def refresh_theme(_theme=None) -> None:
    apply_to_root(root)


on_theme_change(refresh_theme)

# ----- Menu -----
menu_bar = tk.Menu(root)

file_menu = tk.Menu(menu_bar, tearoff=0)
file_menu.add_command(label="Thoát", command=root.destroy)
menu_bar.add_cascade(label="File", menu=file_menu)

module_ai_menu = tk.Menu(menu_bar, tearoff=0)
module_ai_menu.add_command(label="Chat Bot", command=open_chat_bot)
module_ai_menu.add_command(label="AI Waifu", command=open_ai_waifu)
module_ai_menu.add_command(
    label="AI Tarot Reader",
    command=lambda: tab_manager.create_tab("AI Tarot", tarot.show_ui),
)
module_ai_menu.add_command(
    label="Text-to-Speech (Audiobook)",
    command=lambda: tab_manager.create_tab("Text-to-Speech", tts_ui.show_ui),
)
menu_bar.add_cascade(label="AI Modules", menu=module_ai_menu)

tools_menu = tk.Menu(menu_bar, tearoff=0)
tools_menu.add_command(label="Card Pokemon", command=open_pokemon_card)
tools_menu.add_command(label="Game Boy", command=open_game)
tools_menu.add_command(
    label="Video Music Downloader", command=open_video_music_downloader
)
tools_menu.add_command(
    label="Máy tính",
    command=lambda: tab_manager.create_tab("Máy tính", calculator.show_ui),
)
tools_menu.add_command(
    label="Đồng hồ",
    command=lambda: tab_manager.create_tab("Đồng hồ", clock.show_ui),
)
tools_menu.add_command(
    label="Đếm ngược",
    command=lambda: tab_manager.create_tab("Đếm ngược", countdown.show_ui),
)
tools_menu.add_command(
    label="Camera",
    command=lambda: tab_manager.create_tab("Camera", camera.show_ui),
)
tools_menu.add_command(
    label="Wikipedia",
    command=lambda: tab_manager.create_tab("Wikipedia", wiki_search.show_ui),
)
tools_menu.add_command(
    label="Phát nhạc & Video",
    command=lambda: tab_manager.create_tab(
        "Phát nhạc & Video", media_player.show_ui
    ),
)
tools_menu.add_command(
    label="Thời tiết",
    command=lambda: tab_manager.create_tab("Thời tiết", weather.show_ui),
)
tools_menu.add_command(
    label="Bảng tuần hoàn",
    command=lambda: tab_manager.create_tab(
        "Bảng tuần hoàn", build_periodic_table_ui
    ),
)
tools_menu.add_separator()
tools_menu.add_command(
    label="QR Code",
    command=lambda: tab_manager.create_tab("QR Code", qr_code.show_ui),
)
tools_menu.add_command(
    label="Barcode",
    command=lambda: tab_manager.create_tab("Barcode", Barcode.show_ui),
)
tools_menu.add_command(
    label="Text-to-Speech",
    command=lambda: tab_manager.create_tab("Text-to-Speech", tts_ui.show_ui),
)
menu_bar.add_cascade(label="Tools", menu=tools_menu)

settings_menu = tk.Menu(menu_bar, tearoff=0)
settings_menu.add_command(
    label="Cài đặt giao diện và API",
    command=lambda: tab_manager.create_tab("Cài đặt", build_settings_ui),
)
menu_bar.add_cascade(label="Cài đặt", menu=settings_menu)

help_menu = tk.Menu(menu_bar, tearoff=0)
help_menu.add_command(
    label="Lời nhắn từ nhà phát triển",
    command=lambda: tab_manager.create_tab("Lời nhắn", about_app.show_ui),
)
menu_bar.add_cascade(label="Help", menu=help_menu)

root.config(menu=menu_bar)

if __name__ == "__main__":
    root.mainloop()
