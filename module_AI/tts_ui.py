"""
Text-to-Speech (Audiobook) — giao diện Tkinter bọc module_AI.text_to_speech.

Pipeline gốc là CLI nặng (Gemini + VieNeu). UI này:
  - chọn file input (.txt / .docx)
  - chọn file output (.wav)
  - chạy pipeline trên thread nền
  - hiển thị log

Nếu thiếu dependency (vieneu, librosa, …) sẽ báo rõ cách cài.
"""

from __future__ import annotations

import io
import threading
import tkinter as tk
import traceback
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Any

from app.core.logging_config import get_logger

logger = get_logger(__name__)

DARK_BG = "#131314"
PANEL_BG = "#1E1E1F"
INPUT_BG = "#2D2D2E"
ACCENT = "#A78BFA"
TEXT_FG = "#E3E3E3"


def _check_deps() -> tuple[bool, str]:
    missing: list[str] = []
    for mod, pip_name in (
        ("numpy", "numpy"),
        ("soundfile", "soundfile"),
        ("librosa", "librosa"),
        ("docx", "python-docx"),
        ("pydantic", "pydantic"),
    ):
        try:
            __import__(mod)
        except ImportError:
            missing.append(pip_name)
    try:
        __import__("vieneu")
    except ImportError:
        missing.append("vieneu")
    if missing:
        return False, (
            "Thiếu thư viện TTS:\n  pip install "
            + " ".join(missing)
            + "\n\n(Xem ghi chú trong requirements.txt — nhóm TTS/audio.)"
        )
    return True, ""


def show_ui(parent: tk.Misc) -> tk.Frame:
    container = tk.Frame(parent, bg=DARK_BG)
    container.pack(fill="both", expand=True, padx=16, pady=16)

    tk.Label(
        container,
        text="🎙️ Text-to-Speech (Audiobook)",
        fg=ACCENT,
        bg=DARK_BG,
        font=("Arial", 16, "bold"),
    ).pack(anchor="w", pady=(0, 8))

    tk.Label(
        container,
        text=(
            "Chuyển văn bản (.txt / .docx) thành audio kể chuyện bằng Gemini + VieNeu.\n"
            "Cần GEMINI_API_KEY và cài đủ dependency TTS (xem requirements.txt)."
        ),
        fg="#94A3B8",
        bg=DARK_BG,
        font=("Arial", 9),
        justify="left",
        wraplength=720,
    ).pack(anchor="w", pady=(0, 12))

    form = tk.Frame(container, bg=PANEL_BG)
    form.pack(fill="x", pady=4)

    input_var = tk.StringVar()
    output_var = tk.StringVar()

    def row(label: str, var: tk.StringVar, browse_cmd: Any, r: int) -> None:
        tk.Label(form, text=label, fg=TEXT_FG, bg=PANEL_BG, font=("Arial", 10)).grid(
            row=r, column=0, sticky="w", padx=10, pady=(10, 2)
        )
        ent = tk.Entry(
            form,
            textvariable=var,
            font=("Arial", 10),
            bg=INPUT_BG,
            fg="#FFFFFF",
            insertbackground="white",
            relief="flat",
        )
        ent.grid(row=r + 1, column=0, sticky="ew", padx=10, pady=(0, 8), ipady=3)
        tk.Button(
            form,
            text="Chọn…",
            command=browse_cmd,
            bg="#334155",
            fg="white",
            bd=0,
            font=("Arial", 9),
            padx=10,
            pady=2,
        ).grid(row=r + 1, column=1, padx=(0, 10), pady=(0, 8))

    def pick_input() -> None:
        path = filedialog.askopenfilename(
            parent=parent,
            filetypes=[
                ("Văn bản", "*.txt *.docx"),
                ("Text", "*.txt"),
                ("Word", "*.docx"),
                ("All", "*.*"),
            ],
            title="Chọn file văn bản",
        )
        if path:
            input_var.set(path)
            if not output_var.get():
                output_var.set(str(Path(path).with_suffix(".wav")))

    def pick_output() -> None:
        path = filedialog.asksaveasfilename(
            parent=parent,
            defaultextension=".wav",
            filetypes=[("WAV", "*.wav"), ("All", "*.*")],
            title="Chọn file audio đầu ra",
        )
        if path:
            output_var.set(path)

    row("File đầu vào:", input_var, pick_input, 0)
    row("File đầu ra:", output_var, pick_output, 2)
    form.columnconfigure(0, weight=1)

    opts = tk.Frame(container, bg=DARK_BG)
    opts.pack(fill="x", pady=6)
    debug_var = tk.BooleanVar(value=False)
    tk.Checkbutton(
        opts,
        text="Debug log",
        variable=debug_var,
        fg=TEXT_FG,
        bg=DARK_BG,
        selectcolor=INPUT_BG,
        activebackground=DARK_BG,
        activeforeground=TEXT_FG,
        font=("Arial", 9),
    ).pack(side="left")

    btn_run = tk.Button(
        container,
        text="▶️  Chạy chuyển đổi",
        bg="#7C3AED",
        fg="white",
        bd=0,
        font=("Arial", 11, "bold"),
        padx=16,
        pady=8,
        cursor="hand2",
    )
    btn_run.pack(anchor="w", pady=8)

    log_box = tk.Text(
        container,
        height=16,
        wrap="word",
        bg=PANEL_BG,
        fg=TEXT_FG,
        font=("Consolas", 9),
        relief="flat",
    )
    log_box.pack(fill="both", expand=True, pady=4)

    def append_log(msg: str) -> None:
        log_box.insert("end", msg)
        log_box.see("end")

    def set_busy(busy: bool) -> None:
        btn_run.configure(
            state="disabled" if busy else "normal",
            text="⏳ Đang xử lý…" if busy else "▶️  Chạy chuyển đổi",
        )

    def on_run() -> None:
        ok, msg = _check_deps()
        if not ok:
            messagebox.showerror("Thiếu dependency", msg, parent=parent)
            append_log(msg + "\n")
            return

        inp = input_var.get().strip()
        out = output_var.get().strip()
        if not inp or not Path(inp).is_file():
            messagebox.showwarning("Cảnh báo", "Chọn file đầu vào hợp lệ.", parent=parent)
            return
        if not out:
            messagebox.showwarning("Cảnh báo", "Chọn đường dẫn file đầu ra.", parent=parent)
            return

        set_busy(True)
        log_box.delete("1.0", "end")
        append_log(f"Input : {inp}\nOutput: {out}\n\n")

        def worker() -> None:
            buf = io.StringIO()
            err: str | None = None
            try:
                from module_AI.text_to_speech import AudiobookTTS, setup_logging

                setup_logging(debug=debug_var.get())
                with redirect_stdout(buf), redirect_stderr(buf):
                    pipeline = AudiobookTTS(debug=debug_var.get())
                    pipeline.run(inp, out)
            except Exception:
                err = traceback.format_exc()
                buf.write(err)

            text = buf.getvalue()

            def done() -> None:
                set_busy(False)
                append_log(text if text else "(không có log)\n")
                if err:
                    messagebox.showerror(
                        "Lỗi TTS",
                        "Chuyển đổi thất bại. Xem log bên dưới.",
                        parent=parent,
                    )
                else:
                    messagebox.showinfo(
                        "Hoàn tất",
                        f"Đã tạo audio:\n{out}",
                        parent=parent,
                    )

            try:
                parent.after(0, done)
            except tk.TclError:
                pass

        threading.Thread(target=worker, daemon=True, name="tts-pipeline").start()

    btn_run.configure(command=on_run)
    return container
