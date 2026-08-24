"""Pokémon TCG card viewer UI (Tkinter)."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from PIL import Image, ImageTk

from modules.pokemon.service import PokemonService, SearchResult
from modules.pokemon.translator import format_card_info
from ui.theme import get_theme


def show_ui(parent):
    theme = get_theme()
    # =========================================================
    # KHỞI TẠO
    # =========================================================
    service = PokemonService()

    raw_pil_image = None
    display_image = None
    current_scale = 1.0
    pan_x = pan_y = 0
    drag_start_x = drag_start_y = 0

    search_running = False
    destroyed = False

    # =========================================================
    # FRAME CHÍNH
    # =========================================================
    main_frame = tk.Frame(parent, bg=theme.bg_main)
    main_frame.pack(fill="both", expand=True, padx=15, pady=15)

    # =========================================================
    # SEARCH BAR
    # =========================================================
    search_bar_frame = tk.Frame(
        main_frame, bg=theme.bg_card, highlightbackground=theme.border, highlightthickness=1
    )
    search_bar_frame.pack(fill="x", pady=(0, 15), ipady=5, ipadx=5)

    tk.Label(
        search_bar_frame,
        text="🔍 Tìm kiếm (Tên / ID):",
        fg=theme.fg_muted,
        bg=theme.bg_card,
        font=("Segoe UI", 10, "bold"),
    ).pack(side="left", padx=(15, 10))

    entry_container = tk.Frame(search_bar_frame, bg="#1E1E22")
    entry_container.pack(side="left", fill="x", expand=True, padx=(0, 10))

    search_entry = tk.Entry(
        entry_container,
        bg="#2A2A30",
        fg="#FFFFFF",
        insertbackground="#FFFFFF",
        font=("Segoe UI", 11),
        relief="flat",
        bd=5,
    )
    search_entry.pack(fill="x", expand=True)

    suggestion_box = tk.Listbox(
        parent,
        bg="#25252B",
        fg="#FFFFFF",
        selectbackground="#4F46E5",
        selectforeground="#FFFFFF",
        font=("Segoe UI", 10),
        relief="flat",
        bd=0,
        highlightthickness=1,
        highlightbackground="#3F3F46",
    )

    btn_search = tk.Button(
        search_bar_frame,
        text="Tìm kiếm",
        bg="#6366F1",
        fg="#FFFFFF",
        activebackground="#4F46E5",
        activeforeground="#FFFFFF",
        font=("Segoe UI", 10, "bold"),
        relief="flat",
        cursor="hand2",
        padx=15,
        pady=3,
    )
    btn_search.pack(side="left", padx=(0, 10))

    status_label = tk.Label(
        search_bar_frame, text="", fg="#10B981", bg="#1E1E22", font=("Segoe UI", 10, "italic")
    )
    status_label.pack(side="left", padx=5)

    # =========================================================
    # CONTENT
    # =========================================================
    content_frame = tk.Frame(main_frame, bg=theme.bg_main)
    content_frame.pack(fill="both", expand=True)

    # =========================================================
    # LEFT - IMAGE
    # =========================================================
    left_frame = tk.Frame(
        content_frame, bg=theme.bg_card, highlightbackground=theme.border, highlightthickness=1
    )
    left_frame.pack(side="left", fill="both", expand=True, padx=(0, 10))

    zoom_toolbar = tk.Frame(left_frame, bg=theme.bg_card)
    zoom_toolbar.pack(fill="x", padx=10, pady=8)

    tk.Label(
        zoom_toolbar, text="Thu phóng:", fg=theme.fg_muted, bg=theme.bg_card, font=theme.font_main
    ).pack(side="left", padx=(0, 5))

    btn_zoom_out = tk.Button(
        zoom_toolbar,
        text=" ➖ ",
        bg="#27272A",
        fg="#FFFFFF",
        relief="flat",
        font=("Segoe UI", 8, "bold"),
        cursor="hand2",
    )
    btn_zoom_out.pack(side="left", padx=2)

    zoom_slider = ttk.Scale(zoom_toolbar, from_=0.5, to=3.0, value=1.0, orient="horizontal")
    zoom_slider.pack(side="left", fill="x", expand=True, padx=5)

    btn_zoom_in = tk.Button(
        zoom_toolbar,
        text=" ➕ ",
        bg="#27272A",
        fg="#FFFFFF",
        relief="flat",
        font=("Segoe UI", 8, "bold"),
        cursor="hand2",
    )
    btn_zoom_in.pack(side="left", padx=2)

    btn_zoom_reset = tk.Button(
        zoom_toolbar,
        text="Đặt lại",
        bg="#27272A",
        fg="#A0A0AB",
        relief="flat",
        font=("Segoe UI", 9),
        cursor="hand2",
    )
    btn_zoom_reset.pack(side="left", padx=(5, 0))

    image_canvas = tk.Canvas(left_frame, bg=theme.bg_code, highlightthickness=0)
    image_canvas.pack(fill="both", expand=True, padx=10, pady=(0, 10))

    tk.Label(
        left_frame,
        text="💡 Cuộn chuột để Zoom • Giữ chuột trái để Kéo rê ảnh",
        fg=theme.fg_muted,
        bg=theme.bg_card,
        font=("Segoe UI", 8),
    ).pack(pady=(0, 5))

    # =========================================================
    # RIGHT - INFO
    # =========================================================
    right_frame = tk.Frame(
        content_frame, bg=theme.bg_card, width=450, highlightbackground=theme.border, highlightthickness=1
    )
    right_frame.pack(side="right", fill="both", padx=(10, 0))
    right_frame.pack_propagate(False)

    info_text = tk.Text(
        right_frame,
        bg=theme.bg_card,
        fg=theme.fg_text,
        font=theme.font_main,
        relief="flat",
        padx=15,
        pady=15,
        wrap="word",
    )
    info_text.pack(fill="both", expand=True)

    # =========================================================
    # HELPER
    # =========================================================
    def alive():
        return not destroyed and bool(parent.winfo_exists())

    def safe_after(callback, delay=0):
        if alive():
            try:
                parent.after(delay, callback)
            except tk.TclError:
                pass

    def set_status(text="", color="#10B981"):
        if not alive():
            return
        try:
            status_label.config(text=text, fg=color)
        except tk.TclError:
            pass

    def set_search_state(enabled=True):
        if not alive():
            return
        try:
            btn_search.config(state="normal" if enabled else "disabled")
        except tk.TclError:
            pass

    # =========================================================
    # IMAGE RENDER
    # =========================================================
    def render_image():
        nonlocal display_image

        if not alive():
            return

        image_canvas.delete("all")

        if raw_pil_image is None:
            width = max(image_canvas.winfo_width(), 300)
            height = max(image_canvas.winfo_height(), 300)

            image_canvas.create_text(
                width // 2,
                height // 2,
                text="Chưa có ảnh thẻ bài",
                fill="#52525B",
                font=("Segoe UI", 11),
            )
            return

        width = image_canvas.winfo_width()
        height = image_canvas.winfo_height()

        if width <= 1 or height <= 1:
            return

        orig_w, orig_h = raw_pil_image.size

        new_w = max(1, int(orig_w * current_scale))
        new_h = max(1, int(orig_h * current_scale))

        resized = raw_pil_image.resize((new_w, new_h), Image.Resampling.LANCZOS)

        display_image = ImageTk.PhotoImage(resized)

        center_x = width // 2 + pan_x
        center_y = height // 2 + pan_y

        image_canvas.create_image(center_x, center_y, image=display_image, anchor="center")

    # =========================================================
    # ZOOM
    # =========================================================
    def update_zoom(value):
        nonlocal current_scale
        current_scale = max(0.5, min(float(value), 3.0))
        render_image()

    def on_mouse_wheel(event):
        nonlocal current_scale

        if raw_pil_image is None:
            return

        if getattr(event, "delta", 0) > 0 or getattr(event, "num", 0) == 4:
            current_scale = min(current_scale + 0.15, 3.0)
        else:
            current_scale = max(current_scale - 0.15, 0.5)

        zoom_slider.set(current_scale)
        render_image()

    def reset_zoom():
        nonlocal current_scale, pan_x, pan_y

        current_scale = 1.0
        pan_x = 0
        pan_y = 0

        zoom_slider.set(1.0)
        render_image()

    def start_pan(event):
        nonlocal drag_start_x, drag_start_y

        drag_start_x = event.x
        drag_start_y = event.y

    def do_pan(event):
        nonlocal pan_x, pan_y
        nonlocal drag_start_x, drag_start_y

        if raw_pil_image is None:
            return

        pan_x += event.x - drag_start_x
        pan_y += event.y - drag_start_y

        drag_start_x = event.x
        drag_start_y = event.y

        render_image()

    zoom_slider.config(command=update_zoom)

    btn_zoom_in.config(command=lambda: zoom_slider.set(min(zoom_slider.get() + 0.2, 3.0)))

    btn_zoom_out.config(command=lambda: zoom_slider.set(max(zoom_slider.get() - 0.2, 0.5)))

    btn_zoom_reset.config(command=reset_zoom)

    image_canvas.bind("<MouseWheel>", on_mouse_wheel)
    image_canvas.bind("<Button-4>", on_mouse_wheel)
    image_canvas.bind("<Button-5>", on_mouse_wheel)
    image_canvas.bind("<ButtonPress-1>", start_pan)
    image_canvas.bind("<B1-Motion>", do_pan)
    image_canvas.bind("<Configure>", lambda _: render_image())

    # =========================================================
    # AUTOCOMPLETE CACHE
    # =========================================================
    def on_typing(event):
        if event.keysym in {"Up", "Down", "Return", "Escape"}:
            return

        query = search_entry.get().strip().lower()

        if not query:
            suggestion_box.place_forget()
            return

        service.ensure_cache()

        if not service.cache.is_ready:
            suggestion_box.place_forget()
            return

        try:
            matches = service.suggest(query)

            if not matches:
                suggestion_box.place_forget()
                return

            suggestion_box.delete(0, tk.END)

            for item in matches:
                suggestion_box.insert(tk.END, item)

            x = entry_container.winfo_rootx() - parent.winfo_rootx()

            y = (
                entry_container.winfo_rooty()
                - parent.winfo_rooty()
                + entry_container.winfo_height()
            )

            suggestion_box.place(x=x, y=y, width=entry_container.winfo_width())

            suggestion_box.lift()

        except tk.TclError:
            pass

    # =========================================================
    # SEARCH
    # =========================================================
    def handle_error(message):
        nonlocal raw_pil_image

        set_search_state(True)
        set_status("", "#10B981")

        raw_pil_image = None
        reset_zoom()

        info_text.delete("1.0", tk.END)

        info_text.insert(tk.END, "Không tìm thấy dữ liệu.")

        try:
            messagebox.showerror("Thông báo", message, parent=parent)
        except tk.TclError:
            pass

    def fetch_data():
        nonlocal search_running

        suggestion_box.place_forget()

        query = search_entry.get().strip()

        if not query:
            messagebox.showwarning("Cảnh báo", "Vui lòng nhập Tên hoặc Mã thẻ!", parent=parent)
            return

        if search_running:
            return

        search_running = True

        set_search_state(False)
        set_status("🔍 Đang tìm kiếm...", "#60A5FA")

        info_text.delete("1.0", tk.END)

        def on_success(result: SearchResult):
            safe_after(lambda: load_single_card(result))

        def on_error(message: str):
            safe_after(lambda m=message: handle_error(m))

        service.search_async(query, on_success=on_success, on_error=on_error)

    # =========================================================
    # LOAD CARD
    # =========================================================
    def load_single_card(result):
        nonlocal raw_pil_image
        nonlocal search_running

        search_running = False

        set_search_state(True)
        set_status("✅ Tải thành công!", "#10B981")

        raw_pil_image = result.image

        reset_zoom()
        info_text.delete("1.0", tk.END)
        info_text.insert(tk.END, result.info_text or format_card_info(result.card))

    # =========================================================
    # AUTOCOMPLETE EVENTS
    # =========================================================
    def select_suggestion(event=None):
        if not suggestion_box.curselection():
            return

        selected = suggestion_box.get(suggestion_box.curselection())

        if "(" in selected and selected.endswith(")"):
            card_id = selected[selected.rfind("(") + 1 : -1]
            value = card_id
        else:
            value = selected

        search_entry.delete(0, tk.END)
        search_entry.insert(0, value)

        suggestion_box.place_forget()
        fetch_data()

    # =========================================================
    # EVENTS
    # =========================================================
    search_entry.bind("<KeyRelease>", on_typing)

    search_entry.bind("<Return>", lambda _: fetch_data())

    search_entry.bind("<Escape>", lambda _: suggestion_box.place_forget())

    suggestion_box.bind("<ButtonRelease-1>", select_suggestion)

    btn_search.config(command=fetch_data)

    # Ẩn autocomplete khi click ra ngoài
    def hide_suggestion(event):
        if event.widget not in (search_entry, suggestion_box):
            suggestion_box.place_forget()

    parent.bind("<Button-1>", hide_suggestion, add="+")

    # =========================================================
    # KHỞI TẠO TRẠNG THÁI BAN ĐẦU
    # =========================================================
    render_image()

    info_text.insert(
        tk.END,
        "Nhập tên Pokémon hoặc mã thẻ rồi nhấn "
        '"Tìm kiếm" hoặc Enter.\n\n'
        "Ví dụ:\n"
        "• Pikachu\n"
        "• swsh4-44\n"
        "• base1-4",
    )

    # =========================================================
    # CLEANUP
    # =========================================================
    def cleanup():
        nonlocal destroyed
        destroyed = True

        try:
            suggestion_box.place_forget()
        except tk.TclError:
            pass

    parent.bind("<Destroy>", lambda _: cleanup(), add="+")

    return main_frame
