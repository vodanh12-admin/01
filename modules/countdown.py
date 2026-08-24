import tkinter as tk
from tkinter import messagebox

from ui.theme import get_theme


def show_ui(parent):
    theme = get_theme()
    remaining = [0]
    timer_id = [None]
    running = [False]
    mode = ["Tùy chỉnh"]
    frame = tk.Frame(parent, bg=theme.bg_main, padx=24, pady=20)
    frame.pack(fill="both", expand=True)
    frame.columnconfigure(0, weight=2)
    frame.columnconfigure(1, weight=1)

    display = tk.Label(frame, text="00:00:00", bg=theme.bg_card, fg=theme.accent,
                       font=("Segoe UI", 42, "bold"), padx=30, pady=28)
    display.grid(row=0, column=0, sticky="ew", padx=(0, 18))
    status = tk.Label(frame, text="Sẵn sàng", bg=theme.bg_main, fg=theme.fg_muted,
                      font=theme.font_main)
    status.grid(row=1, column=0, sticky="w", pady=(8, 0))

    controls = tk.Frame(frame, bg=theme.bg_card, padx=18, pady=18)
    controls.grid(row=0, column=1, rowspan=2, sticky="nsew")
    tk.Label(controls, text="HẸN GIỜ TẬP TRUNG", bg=theme.bg_card, fg=theme.fg_text,
             font=theme.font_bold).pack(anchor="w")
    tk.Label(controls, text="Phút", bg=theme.bg_card, fg=theme.fg_muted,
             font=theme.font_main).pack(anchor="w", pady=(18, 4))
    minutes = tk.Spinbox(controls, from_=0, to=999, width=8, font=theme.font_main,
                         bg=theme.bg_input, fg=theme.fg_text, buttonbackground=theme.bg_hover)
    minutes.pack(anchor="w")
    tk.Label(controls, text="Giây", bg=theme.bg_card, fg=theme.fg_muted,
             font=theme.font_main).pack(anchor="w", pady=(10, 4))
    seconds = tk.Spinbox(controls, from_=0, to=59, width=8, font=theme.font_main,
                         bg=theme.bg_input, fg=theme.fg_text, buttonbackground=theme.bg_hover)
    seconds.pack(anchor="w")

    def render():
        hours, remainder = divmod(max(remaining[0], 0), 3600)
        mins, secs = divmod(remainder, 60)
        display.config(text=f"{hours:02}:{mins:02}:{secs:02}")

    def tick():
        if not running[0]:
            return
        if remaining[0] <= 0:
            running[0] = False
            timer_id[0] = None
            status.config(text=f"{mode[0]} đã hoàn thành")
            display.config(fg=theme.success)
            return
        remaining[0] -= 1
        render()
        timer_id[0] = parent.after(1000, tick)

    def start():
        if remaining[0] <= 0:
            try:
                remaining[0] = int(minutes.get()) * 60 + int(seconds.get())
            except ValueError:
                messagebox.showerror("Lỗi", "Thời gian không hợp lệ.")
                return
        if remaining[0] <= 0:
            messagebox.showwarning("Thiếu thời gian", "Hãy nhập thời gian lớn hơn 0.")
            return
        running[0] = True
        display.config(fg=theme.accent)
        status.config(text=f"Đang chạy: {mode[0]}")
        if timer_id[0] is None:
            tick()

    def pause():
        running[0] = False
        if timer_id[0] is not None:
            parent.after_cancel(timer_id[0])
            timer_id[0] = None
        status.config(text="Đã tạm dừng")

    def reset():
        pause()
        remaining[0] = 0
        display.config(fg=theme.accent)
        status.config(text="Sẵn sàng")
        render()

    def set_pomodoro():
        pause()
        mode[0] = "Pomodoro 25 phút"
        remaining[0] = 25 * 60
        minutes.delete(0, "end")
        minutes.insert(0, "25")
        seconds.delete(0, "end")
        seconds.insert(0, "0")
        status.config(text="Sẵn sàng cho một phiên tập trung")
        render()

    actions = tk.Frame(controls, bg=theme.bg_card)
    actions.pack(fill="x", pady=(18, 0))
    for label, command, color in (("Bắt đầu", start, theme.accent),
                                  ("Tạm dừng", pause, theme.bg_hover),
                                  ("Đặt lại", reset, theme.bg_hover)):
        tk.Button(actions, text=label, command=command, bg=color, fg=theme.fg_on_accent,
                  activebackground=theme.accent_hover, relief="flat", bd=0,
                  font=theme.font_bold, padx=8, pady=7).pack(fill="x", pady=3)
    tk.Button(controls, text="🍅  Pomodoro 25:00", command=set_pomodoro,
              bg=theme.accent_secondary, fg=theme.fg_on_accent,
              activebackground=theme.accent_hover, relief="flat", bd=0,
              font=theme.font_bold, pady=8).pack(fill="x", pady=(14, 0))