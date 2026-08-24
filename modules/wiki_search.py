"""Wikipedia search module.

Note on network timeout: the third-party `wikipedia` package does not
expose a way to pass a connect/read timeout through to its internal
`requests` session, so unlike modules/weather.py we cannot enforce a
hard timeout here without monkeypatching a third-party library
internals (out of scope for this fix). What we *can* and do fix is
running the call off the Tk main thread, so a slow/stuck network no
longer freezes the whole UI (same BUG-011-style issue weather.py had).
"""

import threading
import queue
import tkinter as tk
from tkinter import END, WORD, Button, Entry, Label
from tkinter.scrolledtext import ScrolledText

import wikipedia
from ui.theme import get_theme


def show_ui(parent):
    wikipedia.set_lang("vi")
    theme = get_theme()

    container = tk.Frame(parent, bg=theme.bg_main, padx=20, pady=18)
    container.pack(fill="both", expand=True)

    container.grid_columnconfigure(0, weight=1)
    container.grid_rowconfigure(2, weight=1)

    def lay_thong_tin():
        noi_dung_tim_kiem = o_nhap.get().strip()
        if not noi_dung_tim_kiem:
            o_ket_qua.delete(1.0, END)
            o_ket_qua.insert(END, "Vui lòng nhập từ khóa tìm kiếm.")
            return

        nut_tim_kiem.config(state="disabled")
        o_ket_qua.delete(1.0, END)
        o_ket_qua.insert(END, "Đang tìm kiếm...")
        result_queue = queue.Queue()

        def worker():
            try:
                text = wikipedia.summary(noi_dung_tim_kiem)
                outcome = ("ok", text)
            except wikipedia.exceptions.PageError:
                outcome = (
                    "not_found",
                    f"Rất tiếc, tôi không tìm thấy thông tin về "
                    f"'{noi_dung_tim_kiem}'. Vui lòng thử từ khóa khác.",
                )
            except wikipedia.exceptions.DisambiguationError as e:
                outcome = (
                    "ambiguous",
                    f"'{noi_dung_tim_kiem}' có thể có nhiều nghĩa. "
                    f"Vui lòng cụ thể hơn. Các lựa chọn: {e.options[:5]}...",
                )
            except (
                wikipedia.exceptions.HTTPTimeoutError,
                ConnectionError,
                TimeoutError,
            ) as e:
                outcome = ("network", f"Lỗi kết nối tới Wikipedia: {e}")
            except wikipedia.exceptions.WikipediaException as e:
                outcome = ("error", f"Đã xảy ra lỗi: {e}")

            result_queue.put(outcome)

        def poll_result():
            if not parent.winfo_exists():
                return
            try:
                outcome = result_queue.get_nowait()
            except queue.Empty:
                parent.after(50, poll_result)
                return
            nut_tim_kiem.config(state="normal")
            o_ket_qua.delete(1.0, END)
            o_ket_qua.insert(END, outcome[1])

        threading.Thread(target=worker, daemon=True, name="wiki-search").start()
        parent.after(50, poll_result)

    nhan_huong_dan = Label(container, text="WIKI | Nhập nội dung bạn muốn tìm hiểu:",
                           bg=theme.bg_main, fg=theme.fg_text, font=theme.font_bold)
    nhan_huong_dan.grid(row=0, column=0, padx=5, pady=5, sticky="w")

    o_nhap = Entry(container, width=50, bg=theme.bg_input, fg=theme.fg_text,
                   insertbackground=theme.fg_text, relief="flat")
    o_nhap.grid(row=1, column=0, padx=5, pady=5, sticky="ew")
    o_nhap.bind("<Return>", lambda event=None: lay_thong_tin())

    nut_tim_kiem = Button(container, text="Tìm kiếm", command=lay_thong_tin,
                          bg=theme.accent, fg=theme.fg_on_accent,
                          activebackground=theme.accent_hover, relief="flat", bd=0,
                          font=theme.font_bold)
    nut_tim_kiem.grid(row=1, column=0, padx=5, pady=5, sticky="e")

    o_ket_qua = ScrolledText(container, wrap=WORD, width=70, height=15,
                             bg=theme.bg_card, fg=theme.fg_text,
                             insertbackground=theme.fg_text, relief="flat",
                             font=theme.font_main)
    o_ket_qua.grid(row=2, column=0, padx=5, pady=10, sticky="nsew")
