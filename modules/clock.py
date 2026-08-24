import calendar
import tkinter as tk
from datetime import datetime

from ui.theme import get_theme


def show_ui(parent):
    theme = get_theme()
    month_state = [datetime.now().year, datetime.now().month]
    frame = tk.Frame(parent, bg=theme.bg_main, padx=24, pady=20)
    frame.pack(fill="both", expand=True)
    frame.columnconfigure(0, weight=1)
    frame.columnconfigure(1, weight=2)
    left = tk.Frame(frame, bg=theme.bg_card, padx=22, pady=22)
    left.grid(row=0, column=0, sticky="nsew", padx=(0, 18))
    tk.Label(left, text="ĐỒNG HỒ", bg=theme.bg_card, fg=theme.accent,
             font=theme.font_title).pack(anchor="w")
    hom_nay = tk.Label(left, text="", bg=theme.bg_card, fg=theme.fg_muted,
                       font=theme.font_bold)
    hom_nay.pack(anchor="w", pady=(28, 8))
    thoi_gian = tk.Label(left, text="", bg=theme.bg_card, fg=theme.fg_text,
                         font=("Segoe UI", 32, "bold"))
    thoi_gian.pack(anchor="w")
    tk.Label(left, text="Giờ địa phương", bg=theme.bg_card, fg=theme.fg_muted,
             font=theme.font_main).pack(anchor="w", pady=(4, 22))

    calendar_box = tk.Frame(frame, bg=theme.bg_card, padx=20, pady=18)
    calendar_box.grid(row=0, column=1, sticky="nsew")
    calendar_box.columnconfigure(1, weight=1)
    title = tk.Label(calendar_box, text="", bg=theme.bg_card, fg=theme.fg_text,
                     font=theme.font_title)
    title.grid(row=0, column=1, pady=(0, 12))
    calendar_label = tk.Label(calendar_box, text="", justify=tk.LEFT, anchor="nw",
                              bg=theme.bg_card, fg=theme.fg_text, font=theme.font_code)
    calendar_label.grid(row=1, column=0, columnspan=3, sticky="nsew")

    def render_calendar():
        year, month = month_state
        title.config(text=f"{calendar.month_name[month]} {year}")
        lines = [" T2  T3  T4  T5  T6  T7  CN"]
        lines.extend(" ".join(f"{day:2}" if day else "  " for day in week)
                     for week in calendar.monthcalendar(year, month))
        calendar_label.config(text="\n".join(lines))

    def move_month(delta):
        month_state[1] += delta
        if month_state[1] == 0:
            month_state[:] = [month_state[0] - 1, 12]
        elif month_state[1] == 13:
            month_state[:] = [month_state[0] + 1, 1]
        render_calendar()

    nav = tk.Frame(calendar_box, bg=theme.bg_card)
    nav.grid(row=0, column=0, sticky="w")
    for text, delta in (("<", -1), (">", 1)):
        tk.Button(nav, text=text, command=lambda d=delta: move_month(d),
                  bg=theme.bg_hover, fg=theme.fg_text, activebackground=theme.accent,
                  relief="flat", bd=0, width=3, font=theme.font_title).pack(side="left", padx=2)

    def show_today():
        month_state[:] = [datetime.now().year, datetime.now().month]
        render_calendar()

    tk.Button(calendar_box, text="Hôm nay", command=show_today, bg=theme.accent,
              fg=theme.fg_on_accent, activebackground=theme.accent_hover,
              relief="flat", bd=0, font=theme.font_bold).grid(row=0, column=2, sticky="e")

    def update_clock():
        now = datetime.now()
        hom_nay.config(text=now.strftime("%A, %d tháng %m năm %Y"))
        thoi_gian.config(text=now.strftime("%H:%M:%S"))
        if parent.winfo_exists():
            parent.after(1000, update_clock)

    render_calendar()
    update_clock()