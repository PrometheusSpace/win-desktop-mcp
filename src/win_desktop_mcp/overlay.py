"""Skydive-style click-through transparent visual HUD overlay (built-in tkinter + Win32)."""

from __future__ import annotations

import ctypes
import queue
import threading
import time
from typing import Optional, Tuple

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000

TRANSPARENT_KEY = "#010101"


class SkydiveOverlay:
    """Non-blocking, click-through transparent overlay showing live AI actions."""

    def __init__(self) -> None:
        self._q: "queue.Queue[tuple]" = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self._started = threading.Event()
        self._available = False

    def start(self) -> bool:
        if self._thread and self._thread.is_alive():
            return self._available
        self._thread = threading.Thread(target=self._run_tk, daemon=True)
        self._thread.start()
        self._started.wait(timeout=2.0)
        return self._available

    def show_action(
        self,
        label: str,
        x: Optional[int] = None,
        y: Optional[int] = None,
        rect: Optional[Tuple[int, int, int, int]] = None,
        duration_ms: int = 900,
    ) -> None:
        if not self._available:
            return
        self._q.put(("action", label, x, y, rect, duration_ms))

    def show_status(self, text: str, duration_ms: int = 2000) -> None:
        if not self._available:
            return
        self._q.put(("status", text, duration_ms))

    def stop(self) -> None:
        if self._available:
            self._q.put(("quit",))

    def _run_tk(self) -> None:
        try:
            import tkinter as tk
        except Exception:
            self._available = False
            self._started.set()
            return

        try:
            root = tk.Tk()
            root.overrideredirect(True)
            root.attributes("-topmost", True)
            root.attributes("-transparentcolor", TRANSPARENT_KEY)
            root.configure(bg=TRANSPARENT_KEY)

            sw = root.winfo_screenwidth()
            sh = root.winfo_screenheight()
            root.geometry(f"{sw}x{sh}+0+0")

            canvas = tk.Canvas(
                root,
                width=sw,
                height=sh,
                bg=TRANSPARENT_KEY,
                highlightthickness=0,
            )
            canvas.pack(fill="both", expand=True)
            root.update_idletasks()

            # Make the overlay 100% click-through & non-focus-stealing via Win32 extended styles
            hwnd = ctypes.windll.user32.GetParent(root.winfo_id()) or root.winfo_id()
            ex = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            ctypes.windll.user32.SetWindowLongW(
                hwnd,
                GWL_EXSTYLE,
                ex | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
            )

            clear_after_id = [None]
            self._available = True
            self._started.set()

            def _clear() -> None:
                canvas.delete("all")
                clear_after_id[0] = None

            def _schedule_clear(ms: int) -> None:
                if clear_after_id[0] is not None:
                    try:
                        root.after_cancel(clear_after_id[0])
                    except Exception:
                        pass
                clear_after_id[0] = root.after(max(150, ms), _clear)

            def _draw_pill(text: str) -> None:
                pill_text = f"  win-desktop  |  {text[:46]}  |  F12 Stop  "
                pw = max(240, len(pill_text) * 7 + 20)
                x2 = sw - 18
                x1 = max(18, x2 - pw)
                y1, y2 = 16, 46
                canvas.create_rectangle(x1, y1, x2, y2, fill="#0D1B2A", outline="#00D4FF", width=2)
                canvas.create_text((x1 + x2) // 2, (y1 + y2) // 2, text=pill_text, fill="#E0F7FF", font=("Segoe UI", 9, "bold"))

            def _poll() -> None:
                try:
                    while True:
                        item = self._q.get_nowait()
                        kind = item[0]
                        if kind == "quit":
                            root.destroy()
                            return
                        if kind == "status":
                            _, text, dur = item
                            canvas.delete("all")
                            _draw_pill(text)
                            _schedule_clear(dur)
                        elif kind == "action":
                            _, label, x, y, rect, dur = item
                            canvas.delete("all")
                            _draw_pill(label)
                            if rect is not None:
                                rx1, ry1, rx2, ry2 = rect
                                canvas.create_rectangle(rx1, ry1, rx2, ry2, outline="#00FFAA", width=3)
                            if x is not None and y is not None:
                                r1, r2 = 18, 8
                                canvas.create_oval(x - r1, y - r1, x + r1, y + r1, outline="#00D4FF", width=3)
                                canvas.create_oval(x - r2, y - r2, x + r2, y + r2, outline="#00FFAA", width=2)
                                tx = min(sw - 180, max(12, x + 24))
                                ty = max(56, y - 14)
                                canvas.create_rectangle(tx - 4, ty - 10, tx + len(label) * 7 + 12, ty + 10, fill="#0D1B2A", outline="#00FFAA", width=1)
                                canvas.create_text(tx + 4, ty, text=label, anchor="w", fill="#FFFFFF", font=("Segoe UI", 9, "bold"))
                            _schedule_clear(dur)
                except queue.Empty:
                    pass
                root.after(30, _poll)

            root.after(30, _poll)
            root.mainloop()
        except Exception:
            self._available = False
            self._started.set()
