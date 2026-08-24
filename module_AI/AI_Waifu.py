import json
import os
import queue
import random
import re
import sys
import threading
import time
import tkinter as tk
from functools import lru_cache
from pathlib import Path
from tkinter import messagebox, scrolledtext

import live2d.v2 as live2d_v2
import live2d.v3 as live2d_v3
import pygame
from pygame.locals import DOUBLEBUF, MOUSEBUTTONDOWN, MOUSEMOTION, OPENGL, QUIT

PROJECT_DIR = Path(__file__).resolve().parent.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from module_AI.Chat_bot import (
    AVAILABLE_MODELS,
    create_new_conversation_entry,
    init_bot_async,
    migrate_legacy_memory_if_needed,
    send_message_async,
    start_async_loop,
    submit_coroutine,
)

MODEL_DIR = PROJECT_DIR / "models_2d"
EMOTIONS = {
    "happy": ("vui", "hạnh phúc", "cười", "haha", "tuyệt", "happy"),
    "sad": ("buồn", "khóc", "mất", "xin lỗi", "đau", "sad"),
    "angry": ("giận", "bực", "ghét", "tức", "angry"),
    "surprised": ("ôi", "wow", "thật sao", "bất ngờ", "surprise"),
    "greeting": ("xin chào", "chào", "hello", "hi"),
    "thinking": ("suy nghĩ", "tại sao", "làm thế nào", "think"),
}


def prepare_model_json(model_path):
    model_file = Path(model_path)
    if not model_file.name.endswith(".model.json"):
        return model_file
    content = model_file.read_text(encoding="utf-8-sig")
    clean_content = re.sub(r",\s*([}\]])", r"\1", content)
    try:
        data = json.loads(clean_content)
    except json.JSONDecodeError:
        return model_file
    textures = data.get("textures")
    if isinstance(textures, dict):
        texture_lists = [value for value in textures.values() if isinstance(value, list)]
        if len(texture_lists) == 1:
            textures = texture_lists[0]
    if isinstance(textures, list):
        normalized_textures = []
        for texture in textures:
            texture_path = model_file.parent / texture
            if not texture_path.is_file() and (model_file.parent / "textures" / texture).is_file():
                texture = f"textures/{texture}"
            normalized_textures.append(texture)
        if normalized_textures != data.get("textures"):
            data["textures"] = normalized_textures
    clean_content = json.dumps(data, ensure_ascii=False, indent=2)
    if clean_content == content:
        return model_file
    if clean_content == content:
        return model_file
    cache_file = model_file.with_name(f".{model_file.stem}.runtime.json")
    cache_file.write_text(clean_content, encoding="utf-8")
    return cache_file


@lru_cache(maxsize=8192)
def is_moving_motion(motion_path):
    motion_path = Path(motion_path)
    try:
        if motion_path.suffix == ".mtn":
            values = []
            for line in motion_path.read_text(encoding="utf-8-sig").splitlines():
                if "=" not in line or line.startswith("$"):
                    continue
                for raw_value in line.split("=", 1)[1].split(","):
                    try:
                        values.append(float(raw_value.strip()))
                    except ValueError:
                        continue
            return len(values) > 1 and len(set(values)) > 1
        data = json.loads(motion_path.read_text(encoding="utf-8-sig"))
        return any(
            len(set(curve.get("Segments", [])[1::2])) > 1
            for curve in data.get("Curves", [])
        )
    except (OSError, ValueError, json.JSONDecodeError, UnicodeError):
        return False


def get_motions(model_path):
    try:
        runtime_file = prepare_model_json(model_path)
        data = json.loads(runtime_file.read_text(encoding="utf-8-sig"))
        motions = data.get("motions") or data.get("Motions")
        if motions is None:
            motions = data.get("FileReferences", {}).get("Motions", {})
        return [
            {"group": group, "index": index, "file": item.get("File", item.get("file", ""))}
            for group, items in motions.items()
            if isinstance(items, list)
            for index, item in enumerate(items)
            if isinstance(item, dict) and item.get("File", item.get("file"))
            and is_moving_motion(runtime_file.parent / item.get("File", item.get("file")))
        ]
    except (OSError, json.JSONDecodeError, UnicodeError):
        return []


def is_runnable_model(model_path):
    model_file = Path(model_path)
    try:
        runtime_file = prepare_model_json(model_file)
        data = json.loads(runtime_file.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return False
    references = []

    def collect(value, key=None):
        if isinstance(value, dict):
            for child_key, child_value in value.items():
                collect(child_value, child_key)
        elif isinstance(value, list):
            for child_value in value:
                collect(child_value, key)
        elif isinstance(value, str) and key in {
            "model", "Moc", "File", "file", "Textures", "Physics", "Pose", "Expression"
        }:
            references.append(value)

    collect(data)
    motions = data.get("motions") or data.get("Motions")
    if motions is None:
        motions = data.get("FileReferences", {}).get("Motions", {})
    motion_files = [
        item.get("File", item.get("file", ""))
        for items in motions.values()
        if isinstance(items, list)
        for item in items
        if isinstance(item, dict) and item.get("File", item.get("file"))
    ] if isinstance(motions, dict) else []
    return bool(references) and all(
        (runtime_file.parent / reference).is_file() for reference in references
    ) and any((runtime_file.parent / motion_file).is_file() for motion_file in motion_files)


def scan_models(root_dir=MODEL_DIR):
    model_root = Path(root_dir)
    if not model_root.is_absolute():
        model_root = PROJECT_DIR / model_root
    models = []
    if not model_root.is_dir():
        return models
    pending = [model_root]
    while pending:
        current = pending.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(Path(entry.path))
                    elif (
                        entry.is_file(follow_symlinks=False)
                        and not entry.name.endswith(".runtime.json")
                        and (entry.name.endswith(".model3.json") or (entry.name.endswith(".json") and "model" in entry.name))
                        and not entry.name.endswith((".physics.json", ".pose.json"))
                        and is_runnable_model(entry.path)
                    ):
                        models.append({"name": Path(entry.path).parent.name, "path": entry.path})
        except OSError:
            continue
    return models


def select_model_gui(model_list, parent=None):
    root = parent or tk.Tk()
    owns_root = parent is None
    dialog = root if owns_root else tk.Toplevel(root)
    if not model_list:
        messagebox.showerror("Không tìm thấy model", "Không có model Live2D chạy được.", parent=dialog)
        if owns_root:
            root.destroy()
        return None
    dialog.title(f"Chọn mô hình Live2D ({len(model_list)} model)")
    dialog.geometry("700x500")
    list_frame = tk.Frame(dialog)
    list_frame.pack(padx=10, pady=10, fill=tk.BOTH, expand=True)
    scrollbar = tk.Scrollbar(list_frame)
    scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
    model_listbox = tk.Listbox(list_frame, yscrollcommand=scrollbar.set)
    model_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    scrollbar.config(command=model_listbox.yview)
    for model in model_list:
        model_listbox.insert(tk.END, f"{model['name']} - {model['path']}")
    selected_path = []

    def confirm_selection(event=None):
        selected = model_listbox.curselection()
        if selected:
            selected_path.append(model_list[selected[0]]["path"])
            dialog.destroy()

    tk.Button(dialog, text="Chọn", command=confirm_selection).pack(pady=(0, 10))
    model_listbox.bind("<Double-Button-1>", confirm_selection)
    dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
    if owns_root:
        root.mainloop()
    else:
        root.wait_window(dialog)
    return selected_path[0] if selected_path else None

def classify_emotion(text):
    text = (text or "").lower()
    for emotion, words in EMOTIONS.items():
        if any(word in text for word in words):
            return emotion
    return "talking"


def motion_emotion(motion):
    text = f"{motion['file']} {motion['group']}".lower()
    for emotion, words in EMOTIONS.items():
        if any(word in text for word in words):
            return emotion
    return "idle" if any(word in text for word in ("idle", "stay", "wait")) else "talking"


def build_emotion_map(motions):
    result = {name: [] for name in (*EMOTIONS, "talking", "idle")}
    for motion in motions:
        result[motion_emotion(motion)].append(motion)
    for name in ("talking", "idle"):
        if not result[name]:
            result[name] = motions[:]
    return result


def run_live2d_window(state):
    pygame.init()
    display = (520, 620)
    pygame.display.set_mode(display, DOUBLEBUF | OPENGL)
    pygame.display.set_caption("AI Waifu - Live2D Companion")
    api = None
    model = None
    emotion_map = {}
    next_idle = 0

    def load_model(path):
        nonlocal api, model, emotion_map, next_idle
        model_file = Path(path)
        if api is not None:
            api.dispose()
        api = live2d_v3 if model_file.name.endswith(".model3.json") else live2d_v2
        api.init()
        api.glInit()
        model = api.LAppModel()
        model.LoadModelJson(str(prepare_model_json(model_file)))
        model.Resize(*display)
        emotion_map = build_emotion_map(get_motions(model_file))
        next_idle = time.monotonic() + random.uniform(5, 15)
        state["model_name"] = model_file.parent.name
        state["model_path"] = str(model_file)
        state["emotion"] = "idle"
        print(f"Đã nạp Live2D: {model_file.name}; {sum(map(len, emotion_map.values()))} motion")

    def play_emotion(emotion, priority=3):
        motions = emotion_map.get(emotion) or emotion_map.get("talking", [])
        if not motions:
            return
        motion = random.choice(motions)
        try:
            model.StartMotion(motion["group"], motion["index"], priority)
            state["emotion"] = emotion
        except Exception as error:
            print(f"[Cảnh báo] Motion {motion['file']}: {error!r}")

    try:
        load_model(state["model_path"])
    except Exception as error:
        print(f"[Lỗi] Không thể tải Live2D: {error!r}")
        state["running"] = False
        pygame.quit()
        return

    clock = pygame.time.Clock()
    while state["running"]:
        for event in pygame.event.get():
            if event.type == QUIT:
                state["running"] = False
            elif event.type == MOUSEMOTION:
                model.Drag(*event.pos)
            elif event.type == MOUSEBUTTONDOWN and event.button == 1:
                play_emotion("surprised")
                if hasattr(model, "SetRandomExpression"):
                    model.SetRandomExpression()

        requested_model = state.pop("switch_model", None)
        if requested_model:
            try:
                load_model(requested_model)
            except Exception as error:
                print(f"[Lỗi] Không thể đổi Live2D: {error!r}")

        requested_emotion = state.pop("emotion_request", None)
        if requested_emotion:
            play_emotion(requested_emotion)
        now = time.monotonic()
        if now >= next_idle:
            play_emotion("idle", 1)
            next_idle = now + random.uniform(5, 15)

        api.clearBuffer()
        model.Update()
        model.Draw()
        pygame.display.flip()
        clock.tick(60)

    if api is not None:
        api.dispose()
    pygame.quit()


def start_ui(state, parent=None):
    root = parent or tk.Tk()
    owns_root = parent is None
    if owns_root:
        root.title("AI Waifu Companion")
        root.geometry("760x720")
    root.configure(bg="#17181c")
    header = tk.Frame(root, bg="#23252b", padx=14, pady=10)
    header.pack(fill="x")
    tk.Label(header, text="AI Waifu Companion", fg="white", bg="#23252b", font=("Arial", 15, "bold")).pack(side="left")
    status = tk.Label(header, text="Đang khởi động...", fg="#aeb5c2", bg="#23252b")
    status.pack(side="right")
    body = tk.Frame(root, bg="#17181c")
    body.pack(fill="both", expand=True, padx=12, pady=12)
    panel = tk.Frame(body, bg="#23252b", width=210, padx=12, pady=12)
    panel.pack(side="right", fill="y")
    panel.pack_propagate(False)
    tk.Label(panel, text="MODEL", fg="#8f98a8", bg="#23252b", anchor="w").pack(fill="x")
    model_label = tk.Label(panel, text=state["model_name"], fg="white", bg="#23252b", wraplength=185, justify="left", anchor="w")
    model_label.pack(fill="x", pady=(4, 18))
    tk.Label(panel, text="EMOTION", fg="#8f98a8", bg="#23252b", anchor="w").pack(fill="x")
    emotion_label = tk.Label(panel, text="idle", fg="#f3c969", bg="#23252b", anchor="w")
    emotion_label.pack(fill="x", pady=(4, 18))
    output = scrolledtext.ScrolledText(body, wrap=tk.WORD, bg="#1d1f24", fg="#f3f4f6", insertbackground="white", font=("Arial", 11), state=tk.DISABLED)
    output.pack(side="left", fill="both", expand=True)

    def append(sender, text):
        output.configure(state=tk.NORMAL)
        output.insert(tk.END, f"{sender}: {text}\n\n")
        output.see(tk.END)
        output.configure(state=tk.DISABLED)

    def choose_model():
        selected = select_model_gui(state["available_models"], root)
        if selected:
            state["switch_model"] = selected
            model_label.config(text=Path(selected).parent.name)
            append("System", f"Đang đổi sang {Path(selected).parent.name}")

    tk.Button(panel, text="Đổi mô hình", command=choose_model, bg="#3b82f6", fg="white", bd=0, pady=8).pack(fill="x", pady=(20, 8))
    bottom = tk.Frame(root, bg="#23252b", padx=12, pady=12)
    bottom.pack(fill="x")
    entry = tk.Entry(bottom, bg="#30333a", fg="white", insertbackground="white", relief="flat", font=("Arial", 11))
    entry.pack(side="left", fill="x", expand=True, ipady=8, padx=(0, 8))

    def send(event=None):
        text = entry.get().strip()
        if not text or state["sending"] or "bot" not in state:
            return
        entry.delete(0, tk.END)
        append("Bạn", text)
        state["sending"] = True
        state["emotion_request"] = classify_emotion(text)
        submit_coroutine(state["loop"], send_message_async(state["bot"], text), state["results"], "message")

    tk.Button(bottom, text="Gửi", command=send, bg="#22c55e", fg="white", bd=0, padx=18, pady=8).pack(side="right")
    entry.bind("<Return>", send)

    def poll():
        try:
            while True:
                tag, ok, result = state["results"].get_nowait()
                if tag == "init":
                    if ok:
                        state["bot"] = result
                    else:
                        append("System", f"Lỗi khởi tạo AI: {result}")
                elif tag == "message":
                    state["sending"] = False
                    if ok and result.get("ok"):
                        append("Waifu", result["answer"])
                        state["emotion_request"] = classify_emotion(result["answer"])
                    else:
                        append("System", str(result))
        except queue.Empty:
            pass
        emotion_label.config(text=state.get("emotion", "idle"))
        status.config(text="Sẵn sàng" if "bot" in state and not state["sending"] else "Đang khởi động...")
        root.after(100, poll)

    def close():
        state["running"] = False
        if owns_root:
            root.destroy()

    if owns_root:
        root.protocol("WM_DELETE_WINDOW", close)
    poll()
    if owns_root:
        root.mainloop()


def build_ai_waifu_ui(parent):
    migrate_legacy_memory_if_needed()
    models = scan_models(MODEL_DIR)
    if not models:
        tk.Label(
            parent,
            text="Không tìm thấy model Live2D trong models_2d.",
            fg="white",
            bg="#17181c",
        ).pack(expand=True)
        return parent

    first_model = models[0]["path"]
    conversation = create_new_conversation_entry()
    state = {
        "running": True,
        "sending": False,
        "model_path": first_model,
        "model_name": Path(first_model).parent.name,
        "available_models": models,
        "results": queue.Queue(),
        "loop": start_async_loop(),
        "emotion": "idle",
    }
    submit_coroutine(
        state["loop"],
        init_bot_async(AVAILABLE_MODELS[0], conversation["id"]),
        state["results"],
        "init",
    )
    threading.Thread(target=run_live2d_window, args=(state,), daemon=True).start()
    start_ui(state, parent)
    return parent


def main():
    migrate_legacy_memory_if_needed()
    models = scan_models(MODEL_DIR)
    if not models:
        print(f"Không tìm thấy model chạy được trong {MODEL_DIR}")
        return
    first_model = select_model_gui(models)
    if not first_model:
        return
    conversation = create_new_conversation_entry()
    state = {
        "running": True,
        "sending": False,
        "model_path": first_model,
        "model_name": Path(first_model).parent.name,
        "available_models": models,
        "results": queue.Queue(),
        "loop": start_async_loop(),
        "emotion": "idle",
    }
    submit_coroutine(state["loop"], init_bot_async(AVAILABLE_MODELS[0], conversation["id"]), state["results"], "init")
    threading.Thread(target=run_live2d_window, args=(state,), daemon=True).start()
    start_ui(state)


if __name__ == "__main__":
    main()
