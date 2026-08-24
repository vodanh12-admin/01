import configparser
import os
import queue
import threading
from pathlib import Path
from tkinter import (
    END,
    LEFT,
    RIGHT,
    Button,
    Entry,
    Frame,
    Label,
    Listbox,
    messagebox,
)

import requests
from unidecode import unidecode
from ui.theme import get_theme

# Prefer data/ for local config (gitignored). Fallback to cwd for compatibility.
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_DATA_DIR = _PROJECT_ROOT / "data"
CONFIG_FILE = str(_DATA_DIR / "weather_config.ini")
VALID_CITIES_FILE = str(_DATA_DIR / "valid_cities.txt")
# Legacy paths (pre-Phase-1)
_LEGACY_CONFIG = "config.ini"
_LEGACY_CITIES = "valid_cities.txt"


def save_api_key(api_key):
    """Persist the OpenWeather key in local configuration.

    This file is for local development only; environment configuration is
    preferred so secrets do not end up in the data directory.
    """
    try:
        _DATA_DIR.mkdir(parents=True, exist_ok=True)
        config = configparser.ConfigParser()
        config["Settings"] = {"API_Key": api_key}
        with open(CONFIG_FILE, "w", encoding="utf-8") as configfile:
            config.write(configfile)
    except OSError as e:
        messagebox.showerror("Lỗi lưu", f"Không thể lưu khóa API: {e}")


def load_api_key():
    """Load the shared OpenWeather key, preferring environment configuration."""
    env_key = os.getenv("OPENWEATHER_API_KEY", "").strip()
    if env_key:
        return env_key
    for path in (CONFIG_FILE, _LEGACY_CONFIG):
        if os.path.exists(path):
            config = configparser.ConfigParser()
            config.read(path, encoding="utf-8")
            key = config.get("Settings", "API_Key", fallback="").strip()
            if key:
                return key
    return ""


def show_ui(parent):
    theme = get_theme()
    parent.configure(bg=theme.bg_main)

    def save_valid_city(city):
        try:
            _DATA_DIR.mkdir(parents=True, exist_ok=True)
            path = VALID_CITIES_FILE
            if not os.path.exists(path):
                with open(path, "w", encoding="utf-8") as file:
                    file.write(f"{city}\n")
                city_listbox.insert(END, city)
            else:
                with open(path, "r+", encoding="utf-8") as file:
                    cities = file.read().splitlines()
                    if city not in cities:
                        file.write(f"{city}\n")
                        city_listbox.insert(END, city)
        except OSError:
            pass

    def load_valid_cities():
        for path in (VALID_CITIES_FILE, _LEGACY_CITIES):
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as file:
                    return file.read().splitlines()
        return []

    def get_weather_data():
        city = city_entry.get().strip()
        api_key = load_api_key()

        if not city:
            messagebox.showwarning("Lỗi", "Vui lòng nhập tên thành phố.")
            return

        if not api_key:
            messagebox.showwarning("Thiếu cấu hình", "Hãy thiết lập API thời tiết trong Cài đặt.")
            return

        city_norm = unidecode(city)

        ow_url = "https://api.openweathermap.org/data/2.5/weather"

        # BUG-011: gọi requests.get(...) trực tiếp trên UI thread sẽ treo
        # toàn bộ ứng dụng (chỉ có 1 Tk mainloop) khi mạng chậm/mất mạng.
        # Chạy trong thread nền và đưa kết quả về UI thread qua `after()`.
        fetch_button.config(state="disabled")
        result_label.config(text="Đang tải dữ liệu thời tiết...")
        result_queue = queue.Queue()

        def worker():
            try:
                # BUG-008: thêm timeout để tránh treo vô hạn nếu server không phản hồi.
                response = requests.get(
                    ow_url,
                    params={"appid": api_key, "q": city_norm, "units": "metric"},
                    timeout=10,
                )
                data = response.json()
                error = None
            except requests.exceptions.ConnectionError:
                data = None
                error = ("network", None)
            except (requests.exceptions.RequestException, ValueError) as e:
                # RequestException covers timeout/HTTP errors; ValueError
                # also covers json.JSONDecodeError from response.json().
                data = None
                error = ("other", e)

            result_queue.put((data, error))

        def poll_result():
            if not parent.winfo_exists():
                return
            try:
                data, error = result_queue.get_nowait()
            except queue.Empty:
                parent.after(50, poll_result)
                return

            fetch_button.config(state="normal")
            if error is not None:
                kind, exc = error
                if kind == "network":
                    messagebox.showerror(
                        "Lỗi mạng",
                        "Không thể kết nối đến dịch vụ thời tiết, kiểm tra internet.",
                    )
                else:
                    messagebox.showerror("Lỗi", f"Có lỗi xảy ra: {exc}")
                return

            if data.get("cod") == 200:
                save_valid_city(city_norm)
                weather_info = f"""
🌡️ Nhiệt độ: {data['main']['temp']}°C
🌬️ Áp suất: {data['main']['pressure']} hPa
💦 Độ ẩm: {data['main']['humidity']}%
☁️ Thời tiết: {data['weather'][0]['description'].capitalize()}
"""
                result_label.config(text=weather_info)
            else:
                result_label.config(text="Không tìm thấy địa chỉ.")
                messagebox.showerror(
                    "Lỗi", "Không tìm thấy thành phố, vui lòng kiểm tra lại."
                )

        def start_polling():
            parent.after(50, poll_result)

        threading.Thread(target=worker, daemon=True).start()
        start_polling()

    def select_city_from_list(event):
        selection = city_listbox.curselection()
        if selection:
            selected_city = city_listbox.get(selection[0])
            city_entry.delete(0, END)
            city_entry.insert(0, selected_city)

    container = Frame(parent, bg=theme.bg_main)
    container.pack(fill="both", expand=True)

    left_frame = Frame(container, bg=theme.bg_main)
    left_frame.pack(side=LEFT, padx=5, pady=5, fill="both")

    Label(left_frame, text="Danh sách tỉnh/thành phố:", font=theme.font_bold,
          bg=theme.bg_main, fg=theme.fg_text).pack()

    city_listbox = Listbox(left_frame, height=10, width=25, bg=theme.bg_input,
                           fg=theme.fg_text, selectbackground=theme.accent,
                           selectforeground=theme.fg_on_accent,
                           highlightbackground=theme.border)
    city_listbox.pack(pady=5, fill="both", expand=True)

    for city in load_valid_cities():
        city_listbox.insert(END, city)

    city_listbox.bind("<<ListboxSelect>>", select_city_from_list)

    right_frame = Frame(container, bg=theme.bg_main)
    right_frame.pack(side=RIGHT, padx=10, pady=10, fill="both", expand=True)

    Label(right_frame, text="Tên thành phố:", font=theme.font_bold,
          bg=theme.bg_main, fg=theme.fg_text).pack(pady=5)
    city_entry = Entry(right_frame, width=35, font=theme.font_main,
                       bg=theme.bg_input, fg=theme.fg_text,
                       insertbackground=theme.fg_text, relief="flat")
    city_entry.pack(pady=5)

    fetch_button = Button(
        right_frame,
        text="Xem thời tiết",
        command=get_weather_data,
        font=theme.font_bold,
        bg=theme.accent,
        fg=theme.fg_on_accent,
        activebackground=theme.accent_hover,
        activeforeground=theme.fg_on_accent,
        bd=0,
    )
    fetch_button.pack(pady=10)

    result_label = Label(
        right_frame,
        text="Thông tin thời tiết sẽ hiển thị tại đây.",
        font=theme.font_main,
        bg=theme.bg_card,
        fg=theme.fg_muted,
        wraplength=420,
    )
    result_label.pack(pady=10)