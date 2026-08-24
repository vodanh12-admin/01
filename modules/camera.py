import os
import tkinter as tk
from datetime import datetime
from tkinter import ttk

import cv2
from PIL import Image, ImageTk


def show_ui(parent):
    recording = False
    video_writer = None
    destroyed = False
    after_id = None
    tinh_nang_2 = ttk.Frame(parent, padding=20)
    tinh_nang_2.pack(fill="both", expand=True)

    cap = cv2.VideoCapture(0)

    label = tk.Label(tinh_nang_2)
    label.grid(column=0, row=0, columnspan=2, sticky="ew")

    def update_frame():
        nonlocal recording, video_writer, after_id
        if destroyed or not parent.winfo_exists():
            return
        try:
            ret, frame = cap.read()
        except cv2.error:
            return
        if ret:
            frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            img = Image.fromarray(frame_rgb)
            img_tk = ImageTk.PhotoImage(image=img)
            label.img_tk = img_tk
            label.config(image=img_tk)
            if recording and video_writer is not None:
                video_writer.write(frame)
        if not destroyed and parent.winfo_exists():
            after_id = parent.after(10, update_frame)

    def cleanup(event=None):
        nonlocal recording, video_writer, destroyed, after_id
        if destroyed:
            return
        destroyed = True
        if after_id is not None:
            try:
                parent.after_cancel(after_id)
            except tk.TclError:
                pass
            after_id = None
        recording = False
        if cap.isOpened():
            cap.release()
        if video_writer is not None:
            video_writer.release()
            video_writer = None

    def chup_anh():
        ret, frame = cap.read()
        if ret:
            filename = datetime.now().strftime("%Y%m%d_%H%M%S") + ".jpg"
            cv2.imwrite(filename, frame)
            print(f"Ảnh đã được lưu: {filename}")

    def quay_video():
        nonlocal recording, video_writer
        if not recording:
            recording = True
            filename = datetime.now().strftime("%Y%m%d_%H%M%S") + ".avi"
            fourcc = cv2.VideoWriter_fourcc(*"XVID")
            video_writer = cv2.VideoWriter(filename, fourcc, 20.0, (640, 480))
            print(f"Bắt đầu quay video: {filename}")
        else:
            recording = False
            if video_writer is not None:
                video_writer.release()
                print("Dừng quay video")
            video_writer = None

    def mo_kho_luu_tru():
        os.startfile(os.getcwd())

    ttk.Button(tinh_nang_2, text="Chụp ảnh", command=chup_anh).grid(
        column=0, row=1, columnspan=2, sticky="ew", pady=2
    )
    ttk.Button(tinh_nang_2, text="Quay video", command=quay_video).grid(
        column=0, row=2, columnspan=2, sticky="ew", pady=2
    )
    ttk.Button(tinh_nang_2, text="Kho lưu trữ", command=mo_kho_luu_tru).grid(
        column=0, row=3, columnspan=2, sticky="ew", pady=2
    )

    # TabManager invokes this before destroying the tab; Destroy bindings are
    # retained as a fallback for callers that destroy the frame directly.
    parent._tab_cleanup = cleanup
    tinh_nang_2.bind("<Destroy>", cleanup, add="+")
    parent.bind("<Destroy>", cleanup, add="+")
    update_frame()