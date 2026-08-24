"""
Chatbot Tkinter view.

Owns widgets, markdown rendering, and event handlers.
Business logic goes through ChatController → ChatService.
"""

from __future__ import annotations

import os
import queue
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any

from app.ai.async_runtime import get_shared_async_loop
from app.controllers.chat_controller import ChatController, get_chat_controller
from app.core.api_key_manager import get_api_key_manager
from app.core.constants import AVAILABLE_MODELS
from app.core.exceptions import ValidationError
from app.core.file_validation import validate_upload_file
from app.core.logging_config import get_logger
from app.ui.markdown_renderer import build_reveal_tokens

logger = get_logger(__name__)

# Theme / timing (UI-only)
TYPING_DELAY_MS = 18
LOADING_TICK_MS = 400
DARK_BG = "#131314"
INPUT_BG = "#1E1E1F"
CODE_BG = "#2A2A2C"
SIDEBAR_BG = "#1A1A1B"


# ---------------------------------------------------------------------------
# Text widget helpers
# ---------------------------------------------------------------------------
def configure_text_tags(text_widget: tk.Text) -> None:
    text_widget.tag_configure(
        "user_name",
        justify="right",
        foreground="#A8C7FA",
        font=("Arial", 11, "bold"),
        spacing1=15,
    )
    text_widget.tag_configure(
        "user_msg",
        justify="right",
        foreground="#FFFFFF",
        font=("Arial", 11),
        spacing3=15,
    )
    text_widget.tag_configure(
        "user_msg_bold",
        justify="right",
        foreground="#FFFFFF",
        font=("Arial", 11, "bold"),
        spacing3=15,
    )
    text_widget.tag_configure(
        "user_msg_italic",
        justify="right",
        foreground="#FFFFFF",
        font=("Arial", 11, "italic"),
        spacing3=15,
    )
    text_widget.tag_configure(
        "bot_name",
        justify="left",
        foreground="#E2ABF9",
        font=("Arial", 11, "bold"),
        spacing1=15,
    )
    text_widget.tag_configure(
        "bot_msg",
        justify="left",
        foreground="#E3E3E3",
        font=("Arial", 11),
        spacing3=15,
    )
    text_widget.tag_configure(
        "bot_msg_bold",
        justify="left",
        foreground="#E3E3E3",
        font=("Arial", 11, "bold"),
        spacing3=15,
    )
    text_widget.tag_configure(
        "bot_msg_italic",
        justify="left",
        foreground="#E3E3E3",
        font=("Arial", 11, "italic"),
        spacing3=15,
    )
    text_widget.tag_configure(
        "inline_code",
        foreground="#F7C948",
        font=("Consolas", 10),
        background=CODE_BG,
    )
    text_widget.tag_configure(
        "code_block",
        foreground="#9CDCFE",
        font=("Consolas", 10),
        background=CODE_BG,
        lmargin1=20,
        lmargin2=20,
        spacing1=6,
        spacing3=6,
    )
    text_widget.tag_configure(
        "sys_msg",
        justify="center",
        foreground="#888888",
        font=("Arial", 10, "italic"),
        spacing1=10,
        spacing3=10,
    )
    text_widget.tag_configure(
        "loading_indicator",
        justify="center",
        foreground="#888888",
        font=("Arial", 10, "italic"),
        spacing1=10,
        spacing3=10,
    )


def append_plain(text_widget: tk.Text, text: str, tag: str) -> None:
    text_widget.configure(state="normal")
    text_widget.insert("end", text, tag)
    text_widget.see("end")
    text_widget.configure(state="disabled")


def clear_output(text_widget: tk.Text) -> None:
    text_widget.configure(state="normal")
    text_widget.delete("1.0", "end")
    text_widget.configure(state="disabled")


def render_static_message(text_widget: tk.Text, text: str, role_tag: str) -> None:
    tokens = build_reveal_tokens(text, role_tag)
    text_widget.configure(state="normal")
    for piece, tags in tokens:
        text_widget.insert("end", piece, tags)
    text_widget.see("end")
    text_widget.configure(state="disabled")


def reveal_next_chunk(text_widget: tk.Text, tokens: list, index: int) -> None:
    if index >= len(tokens):
        text_widget.see("end")
        return
    piece, tags = tokens[index]
    text_widget.configure(state="normal")
    text_widget.insert("end", piece, tags)
    text_widget.see("end")
    text_widget.configure(state="disabled")
    text_widget.after(TYPING_DELAY_MS, lambda: reveal_next_chunk(text_widget, tokens, index + 1))


def start_loading_indicator(text_widget: tk.Text):
    frames = [
        "⏳ Đang trả lời",
        "⏳ Đang trả lời.",
        "⏳ Đang trả lời..",
        "⏳ Đang trả lời...",
    ]
    state = {"running": True, "frame": 0}

    text_widget.configure(state="normal")
    text_widget.insert("end", frames[0] + "\n", ("sys_msg", "loading_indicator"))
    text_widget.see("end")
    text_widget.configure(state="disabled")

    def tick() -> None:
        if not state["running"]:
            return
        ranges = text_widget.tag_ranges("loading_indicator")
        if ranges:
            start, end = ranges[0], ranges[1]
            text_widget.configure(state="normal")
            text_widget.delete(start, end)
            state["frame"] = (state["frame"] + 1) % len(frames)
            text_widget.insert(
                start,
                frames[state["frame"]] + "\n",
                ("sys_msg", "loading_indicator"),
            )
            text_widget.see("end")
            text_widget.configure(state="disabled")
        text_widget.after(LOADING_TICK_MS, tick)

    text_widget.after(LOADING_TICK_MS, tick)

    def stop() -> None:
        state["running"] = False
        ranges = text_widget.tag_ranges("loading_indicator")
        if ranges:
            text_widget.configure(state="normal")
            text_widget.delete(ranges[0], ranges[1])
            text_widget.configure(state="disabled")

    return stop


# ---------------------------------------------------------------------------
# Event handlers
# ---------------------------------------------------------------------------
def set_inputs_enabled(ui: dict[str, Any], enabled: bool) -> None:
    state = "normal" if enabled else "disabled"
    ui["send_button"].configure(state=state)
    ui["attach_btn"].configure(state=state)


def refresh_conversation_list(ui: dict[str, Any], select_id: str | None = None) -> None:
    controller: ChatController = ui["controller"]
    index = controller.list_conversations()
    ui["conversation_ids"] = [entry["id"] for entry in index]

    listbox = ui["conv_listbox"]
    listbox.delete(0, "end")
    for entry in index:
        listbox.insert("end", entry.get("title") or "Cuộc trò chuyện")

    if select_id and select_id in ui["conversation_ids"]:
        position = ui["conversation_ids"].index(select_id)
        listbox.selection_clear(0, "end")
        listbox.selection_set(position)
        listbox.see(position)


def load_conversation_into_ui(ui: dict[str, Any], conv_id: str) -> None:
    controller: ChatController = ui["controller"]
    history = controller.load_history(conv_id)
    if not history:
        append_plain(
            ui["output"],
            "Cuộc trò chuyện mới. Hãy bắt đầu nhắn tin!\n",
            "sys_msg",
        )
        return
    for message in history:
        role = message.get("role")
        text = message.get("text", "")
        if role == "user":
            append_plain(ui["output"], "Bạn\n", "user_name")
            render_static_message(ui["output"], text + "\n", "user_msg")
        elif role == "model":
            append_plain(ui["output"], "✨ Gemini\n", "bot_name")
            render_static_message(ui["output"], text + "\n", "bot_msg")


def handle_attach_file(ui: dict[str, Any]) -> None:
    file_path = filedialog.askopenfilename(title="Chọn tệp đính kèm")
    if not file_path:
        return
    try:
        validated = validate_upload_file(file_path)
    except (ValidationError, ValueError) as exc:
        messagebox.showerror("Tệp không hợp lệ", str(exc))
        return
    ui["attached_file"]["path"] = str(validated)
    ui["file_label"].config(text=f"📎 Đã đính kèm: {validated.name}")
    ui["remove_file_btn"].pack(side="right", padx=(6, 0))


def clear_attached_file(ui: dict[str, Any]) -> None:
    ui["attached_file"]["path"] = None
    ui["file_label"].config(text="")
    remove_btn = ui.get("remove_file_btn")
    if remove_btn:
        remove_btn.pack_forget()


def handle_remove_attached_file(ui: dict[str, Any]) -> None:
    clear_attached_file(ui)


def handle_enter_key(event: Any, ui: dict[str, Any]):
    if event.state & 0x0001:
        return None
    handle_send_click(ui)
    return "break"


def handle_send_click(ui: dict[str, Any]) -> None:
    message = ui["input_widget"].get("1.0", "end-1c").strip()
    file_path = ui["attached_file"]["path"]

    if (not message and not file_path) or ui["bot_state"] is None:
        return

    ui["input_widget"].delete("1.0", "end")
    set_inputs_enabled(ui, False)

    append_plain(ui["output"], "Bạn\n", "user_name")
    if file_path:
        filename = os.path.basename(file_path)
        display_msg = f"[Tệp: {filename}]\n{message}" if message else f"[Tệp: {filename}]"
    else:
        display_msg = message
    render_static_message(ui["output"], display_msg + "\n", "user_msg")

    append_plain(ui["output"], "✨ Gemini\n", "bot_name")
    ui["loading_stop"] = start_loading_indicator(ui["output"])

    controller: ChatController = ui["controller"]
    controller.submit_send(ui, message, file_path)
    clear_attached_file(ui)


def handle_model_change(ui: dict[str, Any]) -> None:
    selected_model = ui["model_var"].get()
    if ui["bot_state"] is None:
        return
    set_inputs_enabled(ui, False)
    ui["controller"].submit_change_model(ui, selected_model)


def switch_conversation(ui: dict[str, Any], conv_id: str) -> None:
    if ui["bot_state"] and ui["bot_state"].get("conv_id") == conv_id:
        return
    set_inputs_enabled(ui, False)
    ui["bot_state"] = None
    clear_attached_file(ui)
    clear_output(ui["output"])
    append_plain(ui["output"], "Đang tải cuộc trò chuyện...\n", "sys_msg")
    load_conversation_into_ui(ui, conv_id)

    model = ui["model_var"].get()
    ui["controller"].submit_init(ui, model, conv_id)


def handle_new_conversation(ui: dict[str, Any]) -> None:
    entry = ui["controller"].create_conversation()
    refresh_conversation_list(ui, select_id=entry["id"])
    switch_conversation(ui, entry["id"])


def handle_select_conversation(event: Any, ui: dict[str, Any]) -> None:
    listbox = ui["conv_listbox"]
    selection = listbox.curselection()
    if not selection:
        return
    position = selection[0]
    if position >= len(ui["conversation_ids"]):
        return
    conv_id = ui["conversation_ids"][position]
    switch_conversation(ui, conv_id)


def handle_delete_conversation(ui: dict[str, Any]) -> None:
    selection = ui["conv_listbox"].curselection()
    if not selection:
        if not ui.get("bot_state"):
            return
        conv_id = ui["bot_state"]["conv_id"]
    else:
        position = selection[0]
        conv_id = ui["conversation_ids"][position]

    index = ui["controller"].delete_conversation(conv_id)
    if not index:
        handle_new_conversation(ui)
    else:
        refresh_conversation_list(ui, select_id=index[0]["id"])
        switch_conversation(ui, index[0]["id"])


# ---------------------------------------------------------------------------
# Async result handlers
# ---------------------------------------------------------------------------
def handle_init_result(ui: dict[str, Any], ok: bool, payload: Any) -> None:
    if ok:
        ui["bot_state"] = payload
        set_inputs_enabled(ui, True)
        append_plain(ui["output"], "Sẵn sàng trò chuyện.\n", "sys_msg")
    else:
        append_plain(ui["output"], f"Lỗi khởi tạo: {payload}\n", "sys_msg")


def handle_send_result(ui: dict[str, Any], ok: bool, payload: Any) -> None:
    stop = ui.get("loading_stop")
    if stop:
        stop()
        ui["loading_stop"] = None

    if ok:
        if payload.get("ok"):
            tokens = build_reveal_tokens(payload["answer"] + "\n", "bot_msg")
            reveal_next_chunk(ui["output"], tokens, 0)
            if payload.get("compressed"):
                append_plain(
                    ui["output"],
                    "--- Bộ nhớ hội thoại đã được nén tự động để tiết kiệm token ---\n",
                    "sys_msg",
                )
            if ui["bot_state"]:
                refresh_conversation_list(ui, select_id=ui["bot_state"].get("conv_id"))
        else:
            append_plain(ui["output"], f"{payload.get('error')}\n", "sys_msg")
    else:
        append_plain(ui["output"], f"⚠️ Lỗi kết nối tới Gemini: {payload}\n", "sys_msg")

    set_inputs_enabled(ui, True)


def handle_change_model_result(ui: dict[str, Any], ok: bool, payload: Any) -> None:
    if ok:
        append_plain(ui["output"], f"Đã chuyển sang mô hình: {payload}\n", "sys_msg")
    else:
        append_plain(ui["output"], f"⚠️ Lỗi khi đổi mô hình: {payload}\n", "sys_msg")
    set_inputs_enabled(ui, True)


def poll_result_queue(ui: dict[str, Any]) -> None:
    frame = ui.get("frame")
    if frame is None or not frame.winfo_exists():
        return  # frame đã bị đóng — dừng vòng lặp, không lên lịch lại (BUG-003)
    try:
        while True:
            tag, ok, payload = ui["result_queue"].get_nowait()
            if tag == "init_bot":
                handle_init_result(ui, ok, payload)
            elif tag == "send_message":
                handle_send_result(ui, ok, payload)
            elif tag == "change_model":
                handle_change_model_result(ui, ok, payload)
    except queue.Empty:
        pass
    except tk.TclError:
        return  # widget con đã bị hủy giữa chừng khi xử lý kết quả
    if frame.winfo_exists():
        frame.after(50, lambda: poll_result_queue(ui))


# ---------------------------------------------------------------------------
# UI construction
# ---------------------------------------------------------------------------
def build_sidebar(frame: tk.Misc, ui: dict[str, Any]) -> None:
    sidebar = tk.Frame(frame, bg=SIDEBAR_BG, width=220)
    sidebar.pack(side="left", fill="y")
    sidebar.pack_propagate(False)

    new_chat_btn = tk.Button(
        sidebar,
        text="+ Cuộc trò chuyện mới",
        command=lambda: handle_new_conversation(ui),
        bg="#2D2D2E",
        fg="#FFFFFF",
        bd=0,
        activebackground="#3A3A3B",
        activeforeground="#FFFFFF",
        font=("Arial", 10, "bold"),
        pady=8,
    )
    new_chat_btn.pack(fill="x", padx=8, pady=8)

    tk.Label(
        sidebar,
        text="Lịch sử hội thoại",
        bg=SIDEBAR_BG,
        fg="#888888",
        font=("Arial", 9, "bold"),
        anchor="w",
    ).pack(fill="x", padx=10, pady=(4, 2))

    list_frame = tk.Frame(sidebar, bg=SIDEBAR_BG)
    list_frame.pack(fill="both", expand=True, padx=8, pady=(0, 8))

    scrollbar = ttk.Scrollbar(list_frame, orient="vertical")
    conv_listbox = tk.Listbox(
        list_frame,
        bg=SIDEBAR_BG,
        fg="#E3E3E3",
        bd=0,
        highlightthickness=0,
        selectbackground="#3A3A3B",
        selectforeground="#FFFFFF",
        font=("Arial", 10),
        activestyle="none",
        yscrollcommand=scrollbar.set,
    )
    scrollbar.configure(command=conv_listbox.yview)
    scrollbar.pack(side="right", fill="y")
    conv_listbox.pack(side="left", fill="both", expand=True)
    conv_listbox.bind("<<ListboxSelect>>", lambda event: handle_select_conversation(event, ui))

    ui["conv_listbox"] = conv_listbox
    ui["conversation_ids"] = []

    delete_btn = tk.Button(
        sidebar,
        text="🗑 Xóa cuộc trò chuyện",
        command=lambda: handle_delete_conversation(ui),
        bg="#FF4B4B",
        fg="#FFFFFF",
        bd=0,
        activebackground="#FF6B6B",
        activeforeground="#FFFFFF",
        font=("Arial", 10, "bold"),
        pady=8,
    )
    delete_btn.pack(fill="x", side="bottom", padx=8, pady=8)



def open_api_keys_dialog(ui: dict[str, Any]) -> None:
    """Hộp thoại nhập / quản lý nhiều Gemini API key."""
    manager = get_api_key_manager()
    parent = ui.get("frame")

    dialog = tk.Toplevel(parent)
    dialog.title("Cấu hình Gemini API Keys")
    dialog.configure(bg=DARK_BG)
    dialog.geometry("520x380")
    dialog.transient(parent.winfo_toplevel() if parent else None)
    dialog.grab_set()

    tk.Label(
        dialog,
        text="Nhập một hoặc nhiều API key (mỗi dòng một key).",
        bg=DARK_BG,
        fg="#E3E3E3",
        font=("Arial", 11),
        justify="left",
    ).pack(anchor="w", padx=16, pady=(16, 4))

    tk.Label(
        dialog,
        text="Khi key hiện tại hết quota / bị rate-limit, app sẽ tự chuyển sang key khác.",
        bg=DARK_BG,
        fg="#A0A0A0",
        font=("Arial", 9),
        justify="left",
        wraplength=480,
    ).pack(anchor="w", padx=16, pady=(0, 8))

    text_frame = tk.Frame(dialog, bg=DARK_BG)
    text_frame.pack(fill="both", expand=True, padx=16, pady=4)

    scroll = ttk.Scrollbar(text_frame)
    scroll.pack(side="right", fill="y")
    keys_text = tk.Text(
        text_frame,
        height=10,
        wrap="none",
        bg=INPUT_BG,
        fg="#FFFFFF",
        insertbackground="white",
        bd=0,
        highlightthickness=1,
        highlightbackground="#3A3A3B",
        font=("Consolas", 11),
        yscrollcommand=scroll.set,
    )
    keys_text.pack(side="left", fill="both", expand=True)
    scroll.configure(command=keys_text.yview)

    # Điền key hiện có (mỗi dòng 1 key)
    existing = manager.get_keys()
    if existing:
        keys_text.insert("1.0", "\n".join(existing))

    status_var = tk.StringVar()
    def _refresh_status() -> None:
        count = manager.key_count()
        masked = manager.mask_key()
        idx = manager.current_index() + 1 if count else 0
        status_var.set(
            f"Đang dùng: {count} key(s) | Hiện tại #{idx}: {masked}"
        )

    _refresh_status()
    status_label = tk.Label(
        dialog,
        textvariable=status_var,
        bg=DARK_BG,
        fg="#A8C7FA",
        font=("Arial", 10),
        anchor="w",
    )
    status_label.pack(fill="x", padx=16, pady=(4, 0))

    btn_row = tk.Frame(dialog, bg=DARK_BG)
    btn_row.pack(fill="x", padx=16, pady=16)

    def on_save() -> None:
        raw = keys_text.get("1.0", "end")
        # Hỗ trợ: mỗi dòng 1 key, hoặc nhiều key cách nhau bằng dấu phẩy
        tokens: list[str] = []
        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue
            if "," in line:
                tokens.extend(part.strip() for part in line.split(",") if part.strip())
            else:
                tokens.append(line)
        cleaned = manager.set_keys(tokens, persist=True)
        _refresh_status()

        # Cập nhật bot_state nếu đang chạy
        bot_state = ui.get("bot_state")
        if bot_state and cleaned:
            try:
                from app.clients.gemini_client import GeminiClient

                gemini = GeminiClient()
                history = ui["controller"].load_history(bot_state["conv_id"]) if bot_state.get("conv_id") else []
                bot_state["gemini"] = gemini
                bot_state["client"] = gemini.raw
                bot_state["api_keys"] = gemini.api_keys
                bot_state["key_index"] = gemini.key_index
                bot_state["chat"] = gemini.create_chat(bot_state.get("model") or AVAILABLE_MODELS[0], history)
                append_plain(
                    ui["output"],
                    f"✓ Đã cập nhật {len(cleaned)} API key. Key hiện tại: {gemini.current_key_masked()}\n",
                    "sys_msg",
                )
            except Exception as exc:
                logger.warning("Không recreate client sau khi lưu key: %s", exc)
                messagebox.showwarning(
                    "Cảnh báo",
                    f"Đã lưu {len(cleaned)} key nhưng chưa áp dụng ngay vào phiên chat:\n{exc}",
                    parent=dialog,
                )
        elif not cleaned:
            messagebox.showinfo(
                "Thông báo",
                "Danh sách key trống. App sẽ dùng key từ biến môi trường (.env) nếu có.",
                parent=dialog,
            )
        else:
            messagebox.showinfo(
                "Thành công",
                f"Đã lưu {len(cleaned)} API key.",
                parent=dialog,
            )
        dialog.destroy()

    def on_clear() -> None:
        if not messagebox.askyesno(
            "Xác nhận",
            "Xóa toàn bộ key đã lưu trên UI?\n(Key trong .env vẫn được giữ.)",
            parent=dialog,
        ):
            return
        manager.clear_user_keys(persist=True)
        keys_text.delete("1.0", "end")
        # Nạp lại key còn lại từ env
        remaining = manager.get_keys()
        if remaining:
            keys_text.insert("1.0", "\n".join(remaining))
        _refresh_status()

    save_btn = tk.Button(
        btn_row,
        text="💾 Lưu",
        command=on_save,
        bg="#3B82F6",
        fg="#FFFFFF",
        bd=0,
        activebackground="#2563EB",
        font=("Arial", 10, "bold"),
        padx=16,
        pady=6,
    )
    save_btn.pack(side="left", padx=(0, 8))

    clear_btn = tk.Button(
        btn_row,
        text="🗑 Xóa key UI",
        command=on_clear,
        bg="#4B5563",
        fg="#FFFFFF",
        bd=0,
        activebackground="#6B7280",
        font=("Arial", 10),
        padx=12,
        pady=6,
    )
    clear_btn.pack(side="left", padx=(0, 8))

    cancel_btn = tk.Button(
        btn_row,
        text="Đóng",
        command=dialog.destroy,
        bg="#2D2D2E",
        fg="#FFFFFF",
        bd=0,
        activebackground="#3A3A3B",
        font=("Arial", 10),
        padx=12,
        pady=6,
    )
    cancel_btn.pack(side="right")


def build_top_bar(frame: tk.Misc, ui: dict[str, Any]) -> None:
    top_frame = tk.Frame(frame, bg=DARK_BG)
    top_frame.pack(fill="x", padx=12, pady=(10, 0))

    tk.Label(top_frame, text="Mô hình:", bg=DARK_BG, fg="#FFFFFF", font=("Arial", 11)).pack(
        side="left", padx=(0, 5)
    )

    model_var = tk.StringVar(value=AVAILABLE_MODELS[0])
    model_combo = ttk.Combobox(
        top_frame,
        textvariable=model_var,
        values=AVAILABLE_MODELS,
        state="readonly",
        width=25,
    )
    model_combo.pack(side="left")
    model_combo.bind("<<ComboboxSelected>>", lambda event: handle_model_change(ui))

    ui["model_var"] = model_var
    ui["model_combo"] = model_combo

    api_btn = tk.Button(
        top_frame,
        text="🔑 API Keys",
        command=lambda: open_api_keys_dialog(ui),
        bg="#2D2D2E",
        fg="#FFFFFF",
        bd=0,
        activebackground="#3A3A3B",
        activeforeground="#FFFFFF",
        font=("Arial", 10, "bold"),
        padx=10,
        pady=2,
    )
    api_btn.pack(side="right", padx=(8, 0))


def build_output_area(frame: tk.Misc, ui: dict[str, Any]) -> None:
    container = tk.Frame(frame, bg=DARK_BG)
    container.pack(fill="both", expand=True, padx=(20, 20), pady=10)

    scrollbar = ttk.Scrollbar(container, orient="vertical")
    output = tk.Text(
        container,
        wrap="word",
        state="disabled",
        bg=DARK_BG,
        fg="#F4F4F5",
        insertbackground="white",
        bd=0,
        highlightthickness=0,
        font=("Arial", 11),
        yscrollcommand=scrollbar.set,
    )
    scrollbar.configure(command=output.yview)
    scrollbar.pack(side="right", fill="y")
    output.pack(side="left", fill="both", expand=True)

    configure_text_tags(output)
    ui["output"] = output


def build_input_area(frame: tk.Misc, ui: dict[str, Any]) -> None:
    input_container = tk.Frame(frame, bg=INPUT_BG)
    input_container.pack(fill="x", padx=40, pady=(0, 20))

    file_row = tk.Frame(input_container, bg=INPUT_BG)
    file_row.pack(fill="x", padx=10, pady=(5, 0))

    file_label = tk.Label(
        file_row, text="", bg=INPUT_BG, fg="#A8C7FA", font=("Arial", 9), anchor="w"
    )
    file_label.pack(side="left", fill="x", expand=True)

    remove_file_btn = tk.Button(
        file_row,
        text="✕",
        command=lambda: handle_remove_attached_file(ui),
        bg=INPUT_BG,
        fg="#FF6B6B",
        bd=0,
        activebackground=INPUT_BG,
        activeforeground="#FF9B9B",
        font=("Arial", 9, "bold"),
    )

    input_row = tk.Frame(input_container, bg=INPUT_BG)
    input_row.pack(fill="x", padx=10, pady=(5, 10))

    attach_btn = tk.Button(
        input_row,
        text="📎",
        command=lambda: handle_attach_file(ui),
        state="disabled",
        bg=INPUT_BG,
        fg="#FFFFFF",
        bd=0,
        activebackground="#2D2D2E",
        activeforeground="#FFFFFF",
        font=("Arial", 14),
    )
    attach_btn.pack(side="left", padx=(0, 10))

    input_widget = tk.Text(
        input_row,
        height=3,
        bg=INPUT_BG,
        fg="#FFFFFF",
        bd=0,
        insertbackground="white",
        font=("Arial", 11),
        wrap="word",
    )
    input_widget.pack(side="left", fill="x", expand=True)
    input_widget.bind("<Return>", lambda event: handle_enter_key(event, ui))

    send_button = tk.Button(
        input_row,
        text="➤",
        command=lambda: handle_send_click(ui),
        state="disabled",
        bg=INPUT_BG,
        fg="#FFFFFF",
        bd=0,
        activebackground="#2D2D2E",
        activeforeground="#FFFFFF",
        font=("Arial", 14),
    )
    send_button.pack(side="right", padx=(10, 0))

    ui["file_label"] = file_label
    ui["remove_file_btn"] = remove_file_btn
    ui["input_widget"] = input_widget
    ui["attach_btn"] = attach_btn
    ui["send_button"] = send_button


def build_chatbot_ui(parent: tk.Misc) -> ttk.Frame:
    """Public entry used by main_ui (via Chat_bot compatibility layer)."""
    controller = get_chat_controller()

    frame = ttk.Frame(parent)
    try:
        frame.configure(style="Chat.TFrame")
    except tk.TclError:
        pass

    active_conv_id = controller.ensure_active_conversation()

    ui: dict[str, Any] = {
        "frame": frame,
        "attached_file": {"path": None},
        "bot_state": None,
        "async_loop": get_shared_async_loop(),
        "result_queue": queue.Queue(),
        "loading_stop": None,
        "conversation_ids": [],
        "controller": controller,
    }

    build_sidebar(frame, ui)

    content_frame = tk.Frame(frame, bg=DARK_BG)
    content_frame.pack(side="left", fill="both", expand=True)

    build_top_bar(content_frame, ui)
    build_output_area(content_frame, ui)
    build_input_area(content_frame, ui)

    refresh_conversation_list(ui, select_id=active_conv_id)

    append_plain(ui["output"], "Đang kết nối hệ thống...\n", "sys_msg")
    load_conversation_into_ui(ui, active_conv_id)

    controller.submit_init(ui, ui["model_var"].get(), active_conv_id)
    poll_result_queue(ui)

    return frame
