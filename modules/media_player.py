import json
import logging
import os
import shutil
import subprocess
import tkinter as tk
from tkinter import END, Listbox, Scrollbar, filedialog, messagebox, ttk

import pygame
from app.core.constants import MUSIC_LIST_FILE

logger = logging.getLogger(__name__)

try:
    pygame.mixer.init()
except pygame.error as exc:
    logger.warning("pygame.mixer.init() failed — playback sẽ không hoạt động: %s", exc)

def show_ui(parent):
    music_list = []
    playing_index = -1
    paused = False
    current_file = None
    volume_level = tk.DoubleVar(value=0.8)
    destroyed = False
    end_check_id = None
    shuffle_mode = tk.BooleanVar(value=False)
    auto_play = tk.BooleanVar(value=True)
    seek_seconds = tk.DoubleVar(value=0)
    duration_seconds = 0.0
    speed_value = tk.StringVar(value="1.0x")

    def format_time(seconds):
        seconds = max(0, int(seconds))
        return f"{seconds // 60}:{seconds % 60:02d}"

    def load_music_list():
        nonlocal music_list
        if MUSIC_LIST_FILE.exists():
            with MUSIC_LIST_FILE.open("r", encoding="utf-8") as f:
                try:
                    music_list = json.load(f)
                except json.JSONDecodeError:
                    music_list = []
            music_list = [path for path in music_list if os.path.exists(path)]

    def save_music_list():
        nonlocal music_list
        MUSIC_LIST_FILE.parent.mkdir(parents=True, exist_ok=True)
        with MUSIC_LIST_FILE.open("w", encoding="utf-8") as f:
            json.dump(music_list, f, indent=4)

    def update_listbox():
        listbox.delete(0, END)
        for i, path in enumerate(music_list):
            listbox.insert(END, f"{i+1}. {os.path.basename(path)}")
        highlight_playing_song()

    def highlight_playing_song():
        listbox.selection_clear(0, END)
        if 0 <= playing_index < len(music_list):
            listbox.selection_set(playing_index)
            listbox.see(playing_index)

    def add_to_music_list():
        nonlocal music_list
        files_selected = filedialog.askopenfilenames(
            title="Chọn File Nhạc",
            filetypes=[
                ("File nhạc (MP3, WAV)", "*.mp3;*.wav"),
                ("Tất cả", "*.*"),
            ],
        )
        if files_selected:
            for file_path in files_selected:
                if file_path not in music_list:
                    music_list.append(file_path)
            update_listbox()
            save_music_list()

    def remove_selected_from_list(event=None):
        nonlocal music_list, playing_index, current_file
        selected_indices = listbox.curselection()
        if not selected_indices:
            messagebox.showinfo("Thông báo", "Vui lòng chọn bài hát để xóa.")
            return

        indices_to_remove = sorted(selected_indices, reverse=True)
        removed_before_playing_count = 0
        original_playing_index = playing_index

        for idx in indices_to_remove:
            if idx == original_playing_index:
                pygame.mixer.music.stop()
                current_file = None
                playing_index = -1
                file_label.config(text="Chưa có file nào được chọn")
                break
            if idx < original_playing_index:
                removed_before_playing_count += 1

        for index in indices_to_remove:
            del music_list[index]

        if playing_index != -1:
            playing_index -= removed_before_playing_count
            if playing_index >= len(music_list):
                playing_index = (
                    len(music_list) - 1 if len(music_list) > 0 else -1
                )
            elif playing_index < 0 and len(music_list) > 0:
                playing_index = 0
            elif len(music_list) == 0:
                playing_index = -1

        update_listbox()
        save_music_list()
        highlight_playing_song()

    def play_selected_from_list(event=None):
        nonlocal playing_index
        selected_indices = listbox.curselection()
        if not selected_indices:
            return
        index = selected_indices[0]
        if 0 <= index < len(music_list):
            playing_index = index
            open_file(music_list[index])
            highlight_playing_song()

    def play_next():
        nonlocal playing_index
        if not music_list:
            messagebox.showinfo("Thông báo", "Danh sách phát trống.")
            return
        if shuffle_mode.get():
            import random
            playing_index = random.randrange(len(music_list))
        else:
            playing_index = (playing_index + 1) % len(music_list)
        open_file(music_list[playing_index])
        highlight_playing_song()

    def play_previous():
        nonlocal playing_index
        if not music_list:
            messagebox.showinfo("Thông báo", "Danh sách phát trống.")
            return
        playing_index = (playing_index - 1 + len(music_list)) % len(music_list)
        open_file(music_list[playing_index])
        highlight_playing_song()

    def select_and_open_file():
        nonlocal playing_index
        file_selected = filedialog.askopenfilenames(
            title="Chọn file",
            filetypes=[
                ("Tất cả file media", "*.mp3;*.wav;*.mp4;*.avi;*.mkv"),
                ("File nhạc (MP3, WAV)", "*.mp3;*.wav"),
                ("File video (MP4, AVI, MKV)", "*.mp4;*.avi;*.mkv"),
                ("Tất cả", "*.*"),
            ],
        )
        if file_selected:
            playing_index = -1
            open_file(file_selected[0])
            highlight_playing_song()

    def open_file(file_path):
        nonlocal current_file, playing_index, duration_seconds
        if not os.path.exists(file_path):
            messagebox.showerror("Lỗi", f"File không tồn tại: {file_path}")
            if file_path in music_list:
                music_list.remove(file_path)
                update_listbox()
                save_music_list()
            current_file = None
            file_label.config(text="Chưa có file nào được chọn")
            return

        current_file = file_path
        file_name = os.path.basename(file_path)
        file_label.config(text=f"Đang phát: {file_name}")

        try:
            if file_path.lower().endswith((".mp3", ".wav")):
                play_music(file_path)
            else:
                duration_seconds = 0.0
                seek_scale.configure(to=0)
                seek_seconds.set(0)
                duration_label.config(text="0:00 / 0:00")
                pygame.mixer.music.stop()
                if os.name == "nt":
                    os.startfile(file_path)
                elif hasattr(os, "uname") and os.uname().sysname == "Darwin":
                    _open_bin = shutil.which("open") or "open"
                    subprocess.Popen([_open_bin, file_path])
                else:
                    _open_bin = shutil.which("xdg-open") or "xdg-open"
                    subprocess.Popen([_open_bin, file_path])
        except (OSError, subprocess.SubprocessError, pygame.error) as e:
            messagebox.showerror("Lỗi mở file", f"Lỗi: {e}")
            current_file = None
            file_label.config(text="Chưa có file nào được chọn")

    def play_music(music_path):
        nonlocal paused, current_file, playing_index, duration_seconds
        try:
            duration_seconds = pygame.mixer.Sound(music_path).get_length()
            pygame.mixer.music.load(music_path)
            pygame.mixer.music.play()
            seek_scale.configure(to=max(duration_seconds, 0.1))
            seek_seconds.set(0)
            duration_label.config(text=f"0:00 / {format_time(duration_seconds)}")
            paused = False
            play_pause_button.config(text="Tạm Dừng")
            pygame.mixer.music.set_endevent(pygame.USEREVENT)
            parent.after(100, check_music_end)
        except pygame.error as e:
            messagebox.showerror("Lỗi phát nhạc", f"Không thể phát nhạc: {e}")
            current_file = None
            file_label.config(text="Chưa có file nào được chọn")
            if playing_index != -1 and music_list[playing_index] == music_path:
                del music_list[playing_index]
                update_listbox()
                save_music_list()
                playing_index = -1

    def check_music_end():
        nonlocal playing_index, current_file, end_check_id
        if destroyed or not parent.winfo_exists():
            return
        try:
            events = pygame.event.get()
        except pygame.error:
            return
        for event in events:
            if event.type == pygame.USEREVENT:
                if auto_play.get() and playing_index != -1 and (
                    shuffle_mode.get() or playing_index < len(music_list) - 1
                ):
                    play_next()
                else:
                    pygame.mixer.music.stop()
                    current_file = None
                    file_label.config(text="Đã phát hết danh sách")
                    playing_index = -1
                    highlight_playing_song()
                return

        if pygame.mixer.music.get_busy() or pygame.mixer.music.get_paused():
            position = max(0, pygame.mixer.music.get_pos() / 1000)
            seek_seconds.set(min(position, duration_seconds))
            duration_label.config(
                text=f"{format_time(position)} / {format_time(duration_seconds)}"
            )
            end_check_id = parent.after(100, check_music_end)

    def seek(value):
        if current_file and pygame.mixer.music.get_busy():
            try:
                pygame.mixer.music.set_pos(float(value))
                duration_label.config(
                    text=f"{format_time(float(value))} / {format_time(duration_seconds)}"
                )
            except pygame.error:
                pass

    def set_speed(value):
        # pygame cannot change mixer speed in-place; replaying from the selected
        # position through ffplay preserves the control for formats it supports.
        if not current_file or not shutil.which("ffplay"):
            return
        try:
            speed = float(value.rstrip("x"))
            pygame.mixer.music.stop()
            subprocess.Popen(["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet",
                              "-af", f"atempo={speed}", current_file])
        except (OSError, ValueError):
            pass

    def toggle_play_pause():
        nonlocal current_file, playing_index, paused
        if not current_file:
            if music_list:
                playing_index = 0
                open_file(music_list[playing_index])
                highlight_playing_song()
            else:
                messagebox.showinfo(
                    "Thông báo", "Vui lòng chọn một file nhạc trước."
                )
            return
        if paused:
            pygame.mixer.music.unpause()
            play_pause_button.config(text="Tạm Dừng")
            paused = False
        else:
            pygame.mixer.music.pause()
            play_pause_button.config(text="Tiếp Tục")
            paused = True

    def stop_playback():
        nonlocal current_file, paused, playing_index
        pygame.mixer.music.stop()
        current_file = None
        paused = False
        playing_index = -1
        file_label.config(text="Đã dừng phát")
        highlight_playing_song()

    def set_volume(value):
        try:
            pygame.mixer.music.set_volume(float(value))
        except pygame.error:
            pass

    def cleanup(event=None):
        nonlocal destroyed, end_check_id
        destroyed = True
        if end_check_id is not None:
            try:
                parent.after_cancel(end_check_id)
            except tk.TclError:
                pass
            end_check_id = None
        save_music_list()
        try:
            pygame.mixer.music.stop()
        except pygame.error:
            pass

    tinh_nang_8 = ttk.Frame(parent, padding=10)
    tinh_nang_8.pack(fill="both", expand=True)

    load_music_list()
    try:
        pygame.mixer.music.set_volume(volume_level.get())
    except pygame.error:
        logger.debug("Không thể đặt âm lượng khi pygame mixer chưa sẵn sàng")

    file_label = tk.Label(
        tinh_nang_8, text="Chưa có file nào được chọn", anchor="w"
    )
    file_label.grid(row=0, column=0, columnspan=4, sticky="ew", pady=(0, 10))

    button_frame = ttk.Frame(tinh_nang_8)
    button_frame.grid(row=1, column=0, columnspan=4, pady=(0, 10))
    for col in range(4):
        button_frame.grid_columnconfigure(col, weight=1)

    play_pause_button = ttk.Button(
        button_frame, text="Phát", command=toggle_play_pause
    )
    play_pause_button.grid(row=0, column=0, padx=5, sticky="ew")

    prev_button = ttk.Button(
        button_frame, text="Bài Trước", command=play_previous
    )
    prev_button.grid(row=0, column=1, padx=5, sticky="ew")

    next_button = ttk.Button(button_frame, text="Bài Kế", command=play_next)
    next_button.grid(row=0, column=2, padx=5, sticky="ew")

    open_file_button = ttk.Button(
        button_frame, text="Mở File", command=select_and_open_file
    )
    open_file_button.grid(row=0, column=3, padx=5, sticky="ew")

    stop_button = ttk.Button(button_frame, text="Dừng", command=stop_playback)
    stop_button.grid(row=1, column=0, padx=5, pady=(8, 0), sticky="ew")
    ttk.Label(button_frame, text="Âm lượng", anchor="e").grid(
        row=1, column=1, padx=(5, 0), pady=(8, 0), sticky="e"
    )
    volume_scale = ttk.Scale(button_frame, from_=0, to=1, variable=volume_level,
                             command=set_volume)
    volume_scale.grid(row=1, column=2, columnspan=2, padx=5, pady=(8, 0), sticky="ew")

    ttk.Label(button_frame, text="Tua", anchor="e").grid(row=2, column=0, padx=5, pady=(8, 0), sticky="e")
    seek_scale = ttk.Scale(button_frame, from_=0, to=0, variable=seek_seconds,
                           command=seek)
    seek_scale.grid(row=2, column=1, columnspan=2, padx=5, pady=(8, 0), sticky="ew")
    duration_label = ttk.Label(button_frame, text="0:00 / 0:00", width=11, anchor="e")
    duration_label.grid(row=2, column=3, padx=5, pady=(8, 0), sticky="e")
    ttk.Label(button_frame, text="Tốc độ", anchor="e").grid(row=3, column=0, padx=5, pady=(8, 0), sticky="e")
    speed_box = ttk.Combobox(button_frame, textvariable=speed_value,
                             values=("0.5x", "0.75x", "1.0x", "1.25x", "1.5x", "2.0x"),
                             state="readonly", width=8)
    speed_box.grid(row=3, column=1, padx=5, pady=(8, 0), sticky="w")
    speed_box.bind("<<ComboboxSelected>>", lambda _event: set_speed(speed_value.get()))
    ttk.Checkbutton(button_frame, text="Phát ngẫu nhiên", variable=shuffle_mode).grid(
        row=3, column=2, columnspan=2, padx=5, pady=(8, 0), sticky="e"
    )
    ttk.Checkbutton(button_frame, text="Tự động phát", variable=auto_play).grid(
        row=4, column=2, columnspan=2, padx=5, pady=(8, 0), sticky="e"
    )

    playlist_label = ttk.Label(tinh_nang_8, text="Danh sách phát:", anchor="w")
    playlist_label.grid(row=3, column=0, columnspan=4, sticky="ew", pady=(14, 5))

    listbox_frame = ttk.Frame(tinh_nang_8)
    listbox_frame.grid(row=4, column=0, columnspan=4, sticky="nsew")
    tinh_nang_8.grid_rowconfigure(4, weight=1)
    tinh_nang_8.grid_columnconfigure(0, weight=1)

    listbox = Listbox(listbox_frame, selectmode="extended")
    listbox.pack(side="left", fill="both", expand=True)

    scrollbar = Scrollbar(
        listbox_frame, orient="vertical", command=listbox.yview
    )
    scrollbar.pack(side="right", fill="y")
    listbox.config(yscrollcommand=scrollbar.set)

    listbox.bind("<Double-Button-1>", play_selected_from_list)

    def move_selected(delta):
        selected = listbox.curselection()
        if not selected:
            return
        index = selected[0]
        new_index = max(0, min(len(music_list) - 1, index + delta))
        if new_index == index:
            return
        music_list[index], music_list[new_index] = music_list[new_index], music_list[index]
        update_listbox()
        listbox.selection_set(new_index)
        save_music_list()

    playlist_button_frame = ttk.Frame(tinh_nang_8)
    playlist_button_frame.grid(row=5, column=0, columnspan=4, pady=(10, 0))
    playlist_button_frame.grid_columnconfigure(0, weight=1)
    playlist_button_frame.grid_columnconfigure(1, weight=1)

    add_to_list_button = ttk.Button(
        playlist_button_frame, text="Thêm vào DS", command=add_to_music_list
    )
    add_to_list_button.grid(row=0, column=0, padx=5, sticky="ew")

    remove_from_list_button = ttk.Button(
        playlist_button_frame,
        text="Xóa khỏi DS",
        command=remove_selected_from_list,
    )
    remove_from_list_button.grid(row=0, column=1, padx=5, sticky="ew")
    ttk.Button(playlist_button_frame, text="Lên", command=lambda: move_selected(-1)).grid(
        row=1, column=0, padx=5, pady=(6, 0), sticky="ew"
    )
    ttk.Button(playlist_button_frame, text="Xuống", command=lambda: move_selected(1)).grid(
        row=1, column=1, padx=5, pady=(6, 0), sticky="ew"
    )

    update_listbox()
    parent.bind("<Destroy>", cleanup)