import tkinter as tk
from tkinter import END, Entry, messagebox

from modules.calculator_engine import CalculatorError, evaluate_expression
from ui.theme import get_theme


def show_ui(parent):
    expression = ""
    history = []
    theme = get_theme()

    def update_entry(value):
        nonlocal expression
        expression += str(value)
        entry.delete(0, END)
        entry.insert(0, expression)

    def clear_entry():
        nonlocal expression
        expression = ""
        entry.delete(0, END)

    def calculate_result():
        nonlocal expression
        try:
            result = evaluate_expression(expression)
            history.insert(0, f"{expression} = {result}")
            history[:] = history[:8]
            history_list.delete(0, END)
            history_list.insert(0, *history)
            entry.delete(0, END)
            entry.insert(0, result)
            expression = result
        except CalculatorError as e:
            messagebox.showerror("Lỗi", str(e))
            expression = ""

    def delete_last_char():
        nonlocal expression
        expression = expression[:-1]
        entry.delete(0, END)
        entry.insert(0, expression)

    def calculate_percent():
        nonlocal expression
        try:
            value = float(evaluate_expression(expression)) / 100
            expression = str(value).rstrip("0").rstrip(".")
            entry.delete(0, END)
            entry.insert(0, expression)
        except CalculatorError as e:
            messagebox.showerror("Lỗi", str(e))

    def use_history(_event=None):
        nonlocal expression
        selected = history_list.curselection()
        if selected:
            expression = history[selected[0]].split(" = ", 1)[-1]
            entry.delete(0, END)
            entry.insert(0, expression)

    def handle_key(event):
        if event.keysym in ("Return", "KP_Enter"):
            calculate_result()
            return "break"
        if event.keysym == "Escape":
            clear_entry()
            return "break"
        if event.keysym == "BackSpace":
            delete_last_char()
            return "break"

    tinh_nang_4 = tk.Frame(parent, bg=theme.bg_main, padx=20, pady=18)
    tinh_nang_4.pack(fill="both", expand=True)

    tinh_nang_4.columnconfigure(0, weight=3)
    tinh_nang_4.columnconfigure(1, weight=2)
    tinh_nang_4.rowconfigure(2, weight=1)
    tk.Label(tinh_nang_4, text="MÁY TÍNH", bg=theme.bg_main, fg=theme.accent,
             font=theme.font_title).grid(row=0, column=0, sticky="w", pady=(0, 10))
    entry = Entry(tinh_nang_4, width=25, font=("Segoe UI", 22, "bold"), justify="right",
                  bg=theme.bg_input, fg=theme.fg_text, insertbackground=theme.fg_text,
                  relief="flat", bd=0)
    entry.grid(row=1, column=0, sticky="ew", pady=(0, 12), ipadx=8, ipady=10)
    history_panel = tk.Frame(tinh_nang_4, bg=theme.bg_card, padx=12, pady=12)
    history_panel.grid(row=0, column=1, rowspan=3, sticky="nsew", padx=(18, 0))
    tk.Label(history_panel, text="Lịch sử", bg=theme.bg_card, fg=theme.fg_text,
             font=theme.font_bold).pack(anchor="w")
    history_list = tk.Listbox(history_panel, height=12, bg=theme.bg_input,
                              fg=theme.fg_text, selectbackground=theme.accent,
                              selectforeground=theme.fg_on_accent, relief="flat",
                              bd=0, highlightthickness=0, activestyle="none")
    history_list.pack(fill="both", expand=True, pady=(8, 0))
    history_list.bind("<Double-Button-1>", use_history)
    keypad = tk.Frame(tinh_nang_4, bg=theme.bg_main)
    keypad.grid(row=2, column=0, sticky="nsew")
    for col in range(4):
        keypad.grid_columnconfigure(col, weight=1)

    def button(text, command, row, column, columnspan=1):
        accent_button = text in ("=", "+", "-", "x", ":")
        tk.Button(keypad, text=text, command=command, font=theme.font_bold,
                  bg=theme.accent if accent_button else theme.bg_card,
                  fg=theme.fg_on_accent if accent_button else theme.fg_text,
                  activebackground=theme.accent_hover, relief="flat", bd=0,
                  padx=4, pady=9, cursor="hand2").grid(
                      row=row, column=column, columnspan=columnspan,
                      padx=3, pady=3, sticky="nsew")

    values = [
        ("AC", clear_entry, 0, 0), ("(", lambda: update_entry("("), 0, 1),
        (")", lambda: update_entry(")"), 0, 2), (":", lambda: update_entry(":"), 0, 3),
        ("7", lambda: update_entry("7"), 1, 0), ("8", lambda: update_entry("8"), 1, 1),
        ("9", lambda: update_entry("9"), 1, 2), ("x", lambda: update_entry("x"), 1, 3),
        ("4", lambda: update_entry("4"), 2, 0), ("5", lambda: update_entry("5"), 2, 1),
        ("6", lambda: update_entry("6"), 2, 2), ("-", lambda: update_entry("-"), 2, 3),
        ("1", lambda: update_entry("1"), 3, 0), ("2", lambda: update_entry("2"), 3, 1),
        ("3", lambda: update_entry("3"), 3, 2), ("+", lambda: update_entry("+"), 3, 3),
        ("0", lambda: update_entry("0"), 4, 0), (".", lambda: update_entry("."), 4, 1),
        ("%", calculate_percent, 4, 2), ("=", calculate_result, 4, 3),
        ("Xóa", delete_last_char, 5, 0),
    ]
    for text, command, row, column in values:
        button(text, command, row, column)
    entry.bind("<Key>", handle_key)
    entry.focus_set()