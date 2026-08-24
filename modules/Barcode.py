"""
Barcode — tạo mã vạch (Code128, EAN13, …) với Tkinter UI.

Phụ thuộc: python-barcode, Pillow.
"""

from __future__ import annotations

import io
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any

from app.core.logging_config import get_logger
from ui.theme import get_theme

logger = get_logger(__name__)

# (label, barcode type name for python-barcode)
BARCODE_TYPES: list[tuple[str, str]] = [
    ("Code 128", "code128"),
    ("Code 39", "code39"),
    ("EAN-13", "ean13"),
    ("EAN-8", "ean8"),
    ("ISBN-13", "isbn13"),
    ("UPC-A", "upca"),
]


def _generate_barcode(data: str, barcode_type: str) -> Any:
    """Trả về PIL Image của mã vạch.

    Raises:
        ImportError: thiếu python-barcode / Pillow.
        ValueError / TypeError: dữ liệu không hợp lệ với loại mã
            (python-barcode.BarcodeError kế thừa ValueError).
        OSError: lỗi I/O buffer.
    """
    import barcode
    from barcode.writer import ImageWriter
    from PIL import Image

    cls = barcode.get_barcode_class(barcode_type)
    # python-barcode ghi ra file-like hoặc path; dùng BytesIO
    buffer = io.BytesIO()
    instance = cls(data, writer=ImageWriter())
    instance.write(buffer, options={"write_text": True, "module_height": 12.0})
    buffer.seek(0)
    return Image.open(buffer).convert("RGB")


def show_ui(parent: tk.Misc) -> tk.Frame:
    t = get_theme()
    container = tk.Frame(parent, bg=t.bg_main)
    container.pack(fill="both", expand=True, padx=16, pady=16)

    tk.Label(
        container,
        text="🏷️ Barcode Generator",
        fg=t.warning,
        bg=t.bg_main,
        font=("Arial", 16, "bold"),
    ).pack(anchor="w", pady=(0, 12))

    form = tk.Frame(container, bg=t.bg_card)
    form.pack(fill="x", pady=4)

    tk.Label(
        form,
        text="Dữ liệu:",
        fg=t.fg_text,
        bg=t.bg_card,
        font=("Arial", 10),
    ).grid(row=0, column=0, sticky="w", padx=10, pady=(12, 4))

    data_var = tk.StringVar(value="PRODUCT-SKU-2026")
    entry = tk.Entry(
        form,
        textvariable=data_var,
        font=("Arial", 11),
        bg=t.bg_input,
        fg=t.fg_text,
        insertbackground="white",
        relief="flat",
    )
    entry.grid(row=1, column=0, columnspan=2, sticky="ew", padx=10, pady=(0, 8), ipady=4)

    tk.Label(
        form,
        text="Loại mã:",
        fg=t.fg_text,
        bg=t.bg_card,
        font=("Arial", 10),
    ).grid(row=2, column=0, sticky="w", padx=10, pady=(4, 4))

    type_var = tk.StringVar(value=BARCODE_TYPES[0][0])
    type_combo = ttk.Combobox(
        form,
        textvariable=type_var,
        values=[t[0] for t in BARCODE_TYPES],
        state="readonly",
        width=20,
    )
    type_combo.grid(row=3, column=0, sticky="w", padx=10, pady=(0, 12))
    form.columnconfigure(0, weight=1)

    hint = tk.Label(
        container,
        text="Gợi ý: EAN-13 cần đúng 12 chữ số (số kiểm tra tự tính). Code 128 nhận chữ + số.",
        fg=t.fg_muted,
        bg=t.bg_main,
        font=("Arial", 9),
        wraplength=700,
        justify="left",
    )
    hint.pack(anchor="w", pady=(0, 8))

    preview_label = tk.Label(container, bg=t.bg_card, text="(Chưa có ảnh)", fg=t.fg_muted)
    preview_label.pack(pady=12, fill="x")

    state: dict[str, Any] = {"image": None, "photo": None}

    def _type_key() -> str:
        label = type_var.get()
        for name, key in BARCODE_TYPES:
            if name == label:
                return key
        return "code128"

    def do_generate() -> None:
        data = data_var.get().strip()
        if not data:
            messagebox.showwarning("Cảnh báo", "Vui lòng nhập dữ liệu.", parent=parent)
            return
        try:
            img = _generate_barcode(data, _type_key())
        except ImportError:
            messagebox.showerror(
                "Thiếu thư viện",
                "Cần cài: pip install python-barcode Pillow",
                parent=parent,
            )
            return
        except (ValueError, TypeError, OSError) as exc:
            # python-barcode.BarcodeError kế thừa ValueError trên hầu hết phiên bản
            messagebox.showerror(
                "Lỗi",
                f"Không tạo được barcode:\n{exc}\n\n"
                "Kiểm tra định dạng dữ liệu phù hợp loại mã đã chọn.",
                parent=parent,
            )
            return
        state["image"] = img
        try:
            from PIL import ImageTk

            # Scale preview to fit width ~480
            w, h = img.size
            scale = min(480 / max(w, 1), 120 / max(h, 1), 1.0)
            if scale < 1.0:
                display = img.resize((max(1, int(w * scale)), max(1, int(h * scale))))
            else:
                display = img
            photo = ImageTk.PhotoImage(display)
            state["photo"] = photo
            preview_label.configure(image=photo, text="")
        except (OSError, ValueError, tk.TclError) as exc:
            logger.warning("Preview failed: %s", exc)
            preview_label.configure(image="", text="Đã tạo barcode (không xem trước được)")

    def do_save() -> None:
        if state["image"] is None:
            messagebox.showinfo("Thông báo", "Hãy tạo barcode trước.", parent=parent)
            return
        path = filedialog.asksaveasfilename(
            parent=parent,
            defaultextension=".png",
            filetypes=[("PNG", "*.png"), ("All", "*.*")],
            title="Lưu barcode",
        )
        if not path:
            return
        try:
            state["image"].save(path)
            messagebox.showinfo("Thành công", f"Đã lưu:\n{path}", parent=parent)
        except OSError as exc:
            messagebox.showerror("Lỗi", f"Không thể lưu file:\n{exc}", parent=parent)

    btn_row = tk.Frame(container, bg=t.bg_main)
    btn_row.pack(pady=8)
    tk.Button(
        btn_row,
        text="✨ Tạo Barcode",
        command=do_generate,
        bg=t.warning,
        fg=t.fg_on_accent,
        bd=0,
        font=("Arial", 10, "bold"),
        padx=14,
        pady=6,
    ).pack(side="left", padx=4)
    tk.Button(
        btn_row,
        text="💾 Lưu ảnh",
        command=do_save,
        bg=t.bg_card,
        fg=t.fg_on_accent,
        bd=0,
        font=("Arial", 10, "bold"),
        padx=14,
        pady=6,
    ).pack(side="left", padx=4)

    return container
