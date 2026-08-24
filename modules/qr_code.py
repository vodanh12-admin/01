"""
QR Code — tạo và đọc mã QR (Tkinter UI).

Phụ thuộc: qrcode[pil], Pillow; đọc QR dùng opencv nếu có.
"""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any

from app.core.logging_config import get_logger
from ui.theme import get_theme

logger = get_logger(__name__)


def _generate_qr_image(data: str, box_size: int = 8, border: int = 2) -> Any:
    """Tạo ảnh QR.

    Raises:
        ImportError: thiếu qrcode / Pillow.
        ValueError / TypeError: dữ liệu không hợp lệ.
    """
    import qrcode
    from qrcode.constants import ERROR_CORRECT_M

    qr = qrcode.QRCode(
        version=None,
        error_correction=ERROR_CORRECT_M,
        box_size=box_size,
        border=border,
    )
    qr.add_data(data)
    qr.make(fit=True)
    return qr.make_image(fill_color="black", back_color="white")


def _decode_qr_from_path(path: str) -> list[str]:
    """Đọc QR từ ảnh. Ưu tiên opencv; fallback pyzbar nếu có.

    Không raise — trả list rỗng nếu không decode được.
    Lỗi optional dependency / I/O chỉ log ở debug.
    """
    results: list[str] = []
    try:
        import cv2

        img = cv2.imread(path)
        if img is None:
            raise ValueError(f"Không đọc được ảnh: {path}")
        detector = cv2.QRCodeDetector()
        ok, decoded, _pts, _ = detector.detectAndDecodeMulti(img)
        if ok and decoded:
            results.extend(s for s in decoded if s)
        if not results:
            data, _, _ = detector.detectAndDecode(img)
            if data:
                results.append(data)
        if results:
            return results
    except (ImportError, OSError, ValueError, AttributeError) as exc:
        # ImportError: thiếu opencv; OSError/ValueError: file hỏng;
        # AttributeError: API cv2 thay đổi giữa phiên bản.
        logger.debug("OpenCV QR decode failed: %s", exc)

    try:
        from PIL import Image
        from pyzbar import pyzbar

        img = Image.open(path)
        for obj in pyzbar.decode(img):
            results.append(obj.data.decode("utf-8", errors="replace"))
    except (ImportError, OSError, ValueError) as exc:
        logger.debug("pyzbar decode failed: %s", exc)

    return results


def show_ui(parent: tk.Misc) -> tk.Frame:
    t = get_theme()
    container = tk.Frame(parent, bg=t.bg_main)
    container.pack(fill="both", expand=True, padx=16, pady=16)

    tk.Label(
        container,
        text="📱 QR Code",
        fg=t.accent,
        bg=t.bg_main,
        font=("Arial", 16, "bold"),
    ).pack(anchor="w", pady=(0, 12))

    notebook = ttk.Notebook(container)
    notebook.pack(fill="both", expand=True)

    # ----- Tab tạo -----
    gen_tab = tk.Frame(notebook, bg=t.bg_main)
    notebook.add(gen_tab, text="Tạo QR")

    tk.Label(
        gen_tab,
        text="Nội dung (URL, text, …):",
        fg=t.fg_text,
        bg=t.bg_main,
        font=("Arial", 10),
    ).pack(anchor="w", padx=8, pady=(12, 4))

    text_in = tk.Text(
        gen_tab,
        height=5,
        wrap="word",
        bg=t.bg_input,
        fg=t.fg_text,
        insertbackground="white",
        font=("Arial", 11),
        relief="flat",
    )
    text_in.pack(fill="x", padx=8, pady=4)

    preview_label = tk.Label(gen_tab, bg=t.bg_card, text="(Chưa có ảnh)", fg=t.fg_muted)
    preview_label.pack(pady=12)

    state: dict[str, Any] = {"image": None, "photo": None}

    def do_generate() -> None:
        data = text_in.get("1.0", "end").strip()
        if not data:
            messagebox.showwarning("Cảnh báo", "Vui lòng nhập nội dung.", parent=parent)
            return
        try:
            img = _generate_qr_image(data)
        except ImportError:
            messagebox.showerror(
                "Thiếu thư viện",
                "Cần cài: pip install 'qrcode[pil]' Pillow",
                parent=parent,
            )
            return
        except (ValueError, TypeError) as exc:
            messagebox.showerror("Lỗi", f"Không tạo được QR:\n{exc}", parent=parent)
            return
        state["image"] = img
        try:
            from PIL import ImageTk

            display = img.resize((220, 220))
            photo = ImageTk.PhotoImage(display)
            state["photo"] = photo
            preview_label.configure(image=photo, text="")
        except (OSError, ValueError, tk.TclError) as exc:
            logger.warning("Preview failed: %s", exc)
            preview_label.configure(image="", text="Đã tạo QR (không xem trước được)")

    def do_save() -> None:
        if state["image"] is None:
            messagebox.showinfo("Thông báo", "Hãy tạo QR trước.", parent=parent)
            return
        path = filedialog.asksaveasfilename(
            parent=parent,
            defaultextension=".png",
            filetypes=[("PNG", "*.png"), ("All", "*.*")],
            title="Lưu mã QR",
        )
        if not path:
            return
        try:
            state["image"].save(path)
            messagebox.showinfo("Thành công", f"Đã lưu:\n{path}", parent=parent)
        except OSError as exc:
            messagebox.showerror("Lỗi", f"Không thể lưu file:\n{exc}", parent=parent)

    btn_row = tk.Frame(gen_tab, bg=t.bg_main)
    btn_row.pack(pady=8)
    tk.Button(
        btn_row,
        text="✨ Tạo QR",
        command=do_generate,
        bg=t.accent,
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

    # ----- Tab đọc -----
    read_tab = tk.Frame(notebook, bg=t.bg_main)
    notebook.add(read_tab, text="Đọc QR")

    tk.Label(
        read_tab,
        text="Chọn ảnh chứa mã QR để giải mã:",
        fg=t.fg_text,
        bg=t.bg_main,
        font=("Arial", 10),
    ).pack(anchor="w", padx=8, pady=(12, 4))

    path_var = tk.StringVar(value="")
    tk.Label(
        read_tab,
        textvariable=path_var,
        fg=t.fg_muted,
        bg=t.bg_main,
        font=("Arial", 9),
        wraplength=600,
        justify="left",
    ).pack(anchor="w", padx=8)

    result_box = tk.Text(
        read_tab,
        height=8,
        wrap="word",
        bg=t.bg_card,
        fg=t.fg_text,
        font=("Consolas", 11),
        relief="flat",
    )
    result_box.pack(fill="both", expand=True, padx=8, pady=8)

    def do_read() -> None:
        path = filedialog.askopenfilename(
            parent=parent,
            filetypes=[
                ("Ảnh", "*.png *.jpg *.jpeg *.bmp *.webp"),
                ("All", "*.*"),
            ],
            title="Chọn ảnh QR",
        )
        if not path:
            return
        path_var.set(path)
        result_box.delete("1.0", "end")
        result_box.insert("end", "Đang giải mã…\n")

        def worker() -> None:
            # _decode_qr_from_path không raise; chỉ phòng thủ OSError
            try:
                decoded = _decode_qr_from_path(path)
                err: str | None = None
            except OSError as exc:
                decoded = []
                err = str(exc)

            def update() -> None:
                result_box.delete("1.0", "end")
                if err:
                    result_box.insert("end", f"Lỗi: {err}")
                elif not decoded:
                    result_box.insert(
                        "end",
                        "Không tìm thấy mã QR trong ảnh.\n"
                        "(Cần opencv-python để đọc QR.)",
                    )
                else:
                    for i, text in enumerate(decoded, 1):
                        result_box.insert("end", f"[{i}] {text}\n")

            try:
                parent.after(0, update)
            except tk.TclError:
                pass

        threading.Thread(target=worker, daemon=True).start()

    tk.Button(
        read_tab,
        text="📂 Chọn ảnh & Đọc",
        command=do_read,
        bg=t.accent,
        fg=t.fg_on_accent,
        bd=0,
        font=("Arial", 10, "bold"),
        padx=14,
        pady=6,
    ).pack(anchor="w", padx=8, pady=4)

    return container
