import os
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from ui.theme import get_theme

try:
    import yt_dlp
except ImportError:
    yt_dlp = None

class VideoMusicDownloaderApp:
    def __init__(self, parent):
        self.parent = parent
        self.setup_ui()
        
    def setup_ui(self):
        theme = get_theme()
        main_frame = tk.Frame(self.parent, bg=theme.bg_main)
        main_frame.pack(fill="both", expand=True, padx=20, pady=20)
        
        title_label = tk.Label(main_frame, text="Trình tải xuống Video & Âm thanh", fg=theme.accent, bg=theme.bg_main, font=theme.font_title)
        title_label.pack(anchor="w", pady=(0, 15))
        
        if not yt_dlp:
            err_lbl = tk.Label(main_frame, text="Cảnh báo: Thư viện 'yt-dlp' chưa được cài đặt. Hãy chạy lệnh: pip install yt-dlp", fg=theme.danger, bg=theme.bg_main, font=theme.font_main)
            err_lbl.pack(anchor="w", pady=5)
            
        url_frame = tk.LabelFrame(main_frame, text=" Liên kết Video / Từ khóa ", fg=theme.fg_muted, bg=theme.bg_card, font=theme.font_main)
        url_frame.pack(fill="x", pady=5, ipadx=10, ipady=10)
        
        self.url_entry = tk.Entry(url_frame, font=theme.font_main, bg=theme.bg_input, fg=theme.fg_text, insertbackground=theme.fg_text, relief="flat")
        self.url_entry.pack(side="left", fill="x", expand=True, padx=(5, 10), ipady=4)
        
        search_btn = tk.Button(url_frame, text="Dán Link", command=self.paste_url, bg=theme.bg_hover, fg=theme.fg_text, font=theme.font_main, relief="flat", padx=10)
        search_btn.pack(side="right", padx=5)
        
        options_frame = tk.Frame(main_frame, bg=theme.bg_main)
        options_frame.pack(fill="x", pady=15)
        
        format_frame = tk.LabelFrame(options_frame, text=" Tùy chọn tải ", fg=theme.fg_muted, bg=theme.bg_card, font=theme.font_main)
        format_frame.pack(side="left", fill="both", expand=True, padx=(0, 10), ipadx=10, ipady=10)
        
        tk.Label(format_frame, text="Chế độ:", fg=theme.fg_text, bg=theme.bg_card, font=theme.font_main).grid(row=0, column=0, sticky="w", padx=5, pady=5)
        self.mode_var = tk.StringVar(value="video")
        mode_combo = ttk.Combobox(format_frame, textvariable=self.mode_var, values=["Video (MP4)", "Audio (MP3)"], state="readonly", width=15)
        mode_combo.grid(row=0, column=1, sticky="w", padx=5, pady=5)
        mode_combo.bind("<<ComboboxChanged>>", self.on_mode_change)
        
        tk.Label(format_frame, text="Độ phân giải:", fg=theme.fg_text, bg=theme.bg_card, font=theme.font_main).grid(row=1, column=0, sticky="w", padx=5, pady=5)
        self.resolution_var = tk.StringVar(value="Tốt nhất (Best)")
        self.res_combo = ttk.Combobox(format_frame, textvariable=self.resolution_var, values=["Tốt nhất (Best)", "1080p", "720p", "480p"], state="readonly", width=15)
        self.res_combo.grid(row=1, column=1, sticky="w", padx=5, pady=5)
        
        path_frame = tk.LabelFrame(options_frame, text=" Thư mục lưu ", fg=theme.fg_muted, bg=theme.bg_card, font=theme.font_main)
        path_frame.pack(side="right", fill="both", expand=True, padx=(10, 0), ipadx=10, ipady=10)
        
        self.path_var = tk.StringVar(value=str(Path.home() / "Downloads"))
        path_entry = tk.Entry(path_frame, textvariable=self.path_var, font=theme.font_main, bg=theme.bg_input, fg=theme.fg_text, state="readonly", relief="flat")
        path_entry.pack(side="left", fill="x", expand=True, padx=5, pady=10, ipady=3)
        
        browse_btn = tk.Button(path_frame, text="Chọn...", command=self.browse_directory, bg=theme.bg_hover, fg=theme.fg_text, font=theme.font_main, relief="flat", padx=10)
        browse_btn.pack(side="right", padx=5, pady=10)
        
        progress_frame = tk.Frame(main_frame, bg=theme.bg_main)
        progress_frame.pack(fill="x", pady=10)
        
        self.status_label = tk.Label(progress_frame, text="Sẵn sàng tải xuống...", fg=theme.fg_muted, bg=theme.bg_main, font=theme.font_main)
        self.status_label.pack(anchor="w", pady=(0, 5))
        
        self.progress_bar = ttk.Progressbar(progress_frame, orient="horizontal", mode="determinate", length=100)
        self.progress_bar.pack(fill="x", ipady=2)
        
        action_frame = tk.Frame(main_frame, bg=theme.bg_main)
        action_frame.pack(fill="x", pady=20)
        
        self.download_btn = tk.Button(action_frame, text="Bắt đầu Tải", command=self.start_download_thread, bg=theme.accent, fg=theme.fg_on_accent, font=theme.font_bold, relief="flat", padx=20, pady=8)
        self.download_btn.pack(side="left")
        
        self.open_file_btn = tk.Button(action_frame, text="Mở Thư mục Lưu", command=self.open_output_folder, bg=theme.bg_hover, fg=theme.fg_text, font=theme.font_main, relief="flat", padx=15, pady=8, state="disabled")
        self.open_file_btn.pack(side="left", padx=10)
        
        self.last_downloaded_file = None

    def paste_url(self):
        try:
            clipboard_text = self.parent.clipboard_get()
            self.url_entry.delete(0, tk.END)
            self.url_entry.insert(0, clipboard_text)
        except tk.TclError:
            pass

    def on_mode_change(self, event):
        if "Audio" in self.mode_var.get():
            self.res_combo.config(state="disabled")
        else:
            self.res_combo.config(state="readonly")

    def browse_directory(self):
        dir_selected = filedialog.askdirectory(initialdir=self.path_var.get())
        if dir_selected:
            self.path_var.set(dir_selected)

    def start_download_thread(self):
        url = self.url_entry.get().strip()
        if not url:
            messagebox.showerror("Lỗi", "Vui lòng nhập hoặc dán URL của video/nhạc!")
            return
        
        if not yt_dlp:
            messagebox.showerror("Lỗi", "Thư viện yt-dlp chưa được cài đặt!")
            return

        self.download_btn.config(state="disabled")
        self.progress_bar['value'] = 0
        self.status_label.config(text="Đang kết nối và tải xuống...")
        
        threading.Thread(target=self.run_download, args=(url,), daemon=True).start()

    def run_download(self, url):
        output_dir = self.path_var.get()
        mode = self.mode_var.get()
        outtmpl = os.path.join(output_dir, '%(title)s.%(ext)s')
        
        def progress_hook(d):
            if d['status'] == 'downloading':
                total = d.get('total_bytes') or d.get('total_bytes_estimate') or 0
                downloaded = d.get('downloaded_bytes', 0)
                if total > 0:
                    percent = downloaded / total * 100
                    self.parent.after(0, lambda p=percent, text=f"Đang tải: {d.get('_percent_str', '0%')} - ETA: {d.get('_eta_str', 'unknown')}": self.update_progress(p, text))
            elif d['status'] == 'finished':
                self.parent.after(0, lambda: self.status_label.config(text="Đang xử lý/đóng gói tệp..."))
                self.last_downloaded_file = d.get('filename')

        try:
            if "Audio" in mode:
                ydl_opts = {
                    'outtmpl': outtmpl,
                    'format': 'bestaudio',
                    'postprocessors': [{
                        'key': 'FFmpegExtractAudio',
                        'preferredcodec': 'mp3',
                        'preferredquality': '192',
                    }],
                    'progress_hooks': [progress_hook],
                    'noplaylist': True,
                }
            else:
                resolution_choice = self.resolution_var.get()
                if "1080p" in resolution_choice:
                    format_str = 'bestvideo[height<=1080]+bestaudio/best'
                elif "720p" in resolution_choice:
                    format_str = 'bestvideo[height<=720]+bestaudio/best'
                elif "480p" in resolution_choice:
                    format_str = 'bestvideo[height<=480]+bestaudio/best'
                else:
                    format_str = 'bestvideo+bestaudio/best'

                ydl_opts = {
                    'outtmpl': outtmpl,
                    'format': format_str,
                    'merge_output_format': 'mp4',
                    'progress_hooks': [progress_hook],
                    'noplaylist': True,
                }

            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([url])
                
            self.parent.after(0, self.download_success)
        except Exception as e:
            # yt_dlp raises DownloadError / ExtractorError (và subclass nội bộ).
            # FFmpeg postprocessor có thể raise OSError / RuntimeError.
            # Đây là boundary thread → log full traceback, marshal message về UI
            # (đúng pattern Error UX Phase 17). Không re-raise để tránh crash daemon.
            import logging
            logging.getLogger(__name__).warning(
                "yt-dlp download failed: %s", e, exc_info=True
            )
            err_str = str(e)
            self.parent.after(0, lambda err=err_str: self.download_error(err))

    def update_progress(self, value, text):
        self.progress_bar['value'] = value
        self.status_label.config(text=text)

    def download_success(self):
        self.progress_bar['value'] = 100
        self.status_label.config(text="Tải xuống thành công!")
        self.download_btn.config(state="normal")
        self.open_file_btn.config(state="normal")
        messagebox.showinfo("Thành công", "Tải xuống hoàn tất!")

    def download_error(self, error):
        self.status_label.config(text="Tải xuống thất bại!")
        self.download_btn.config(state="normal")
        messagebox.showerror("Lỗi Tải xuống", f"Không thể tải xuống:\n{error}")

    def open_output_folder(self):
        folder_path = self.path_var.get()
        if os.path.exists(folder_path):
            os.startfile(folder_path)
