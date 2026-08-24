"""
Shared background asyncio loop for Tkinter apps.

UI thread submits coroutines; results come back via queue.
"""

from __future__ import annotations

import asyncio
import queue
import threading
from typing import Any

_shared_loop_holder: dict[str, Any] = {"loop": None}
_init_lock = threading.Lock()


def start_async_loop() -> asyncio.AbstractEventLoop:
    loop = asyncio.new_event_loop()

    def runner() -> None:
        asyncio.set_event_loop(loop)
        loop.run_forever()

    thread = threading.Thread(target=runner, daemon=True, name="app-async-loop")
    thread.start()
    return loop


def get_shared_async_loop() -> asyncio.AbstractEventLoop:
    # Double-checked locking (BUG-004): tránh race condition nếu hai thread
    # gọi gần như đồng thời lần đầu tiên, dẫn tới tạo 2 event loop song song.
    if _shared_loop_holder["loop"] is None:
        with _init_lock:
            if _shared_loop_holder["loop"] is None:
                _shared_loop_holder["loop"] = start_async_loop()
    return _shared_loop_holder["loop"]


def submit_coroutine(
    loop: asyncio.AbstractEventLoop,
    coro: Any,
    result_queue: queue.Queue,
    tag: str,
) -> None:
    future = asyncio.run_coroutine_threadsafe(coro, loop)

    def on_done(fut: Any) -> None:
        try:
            result_queue.put((tag, True, fut.result()))
        except Exception as exc:
            result_queue.put((tag, False, exc))

    future.add_done_callback(on_done)
