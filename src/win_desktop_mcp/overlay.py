"""Gliding `WDA_EXCLUDEFROMCAPTURE` labeled AI arrow cursor with fading trail — visible to user, invisible to AI screenshots."""

from __future__ import annotations

import ctypes
import queue
import threading
import time
from typing import Any, List, Optional, Tuple

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WDA_EXCLUDEFROMCAPTURE = 0x11

TRANSPARENT_KEY = "#FF00FE"
ACTIVE_COLOR = "#00D4FF"
TRAIL_COLORS = ("#0077B6", "#0096C7", "#00B4D8", "#48CAE4", "#90E0EF")
PAUSED_COLOR = "#6C757D"
CURSOR_W = 148
CURSOR_H = 38
GLIDE_STEPS = 14
GLIDE_MS = 18
IDLE_HIDE_S = 10.0

user32 = ctypes.windll.user32


def apply_clickthrough_and_exclude_capture(win: Any) -> Tuple[int, bool]:
    """Apply click-through, no-activate, topmost, and WDA_EXCLUDEFROMCAPTURE styles to a Tk/Toplevel window."""
    win.update_idletasks()
    try:
        hwnd = int(win.wm_frame(), 16)
    except Exception:
        hwnd = 0
    if not hwnd:
        hwnd = user32.GetParent(win.winfo_id()) or win.winfo_id()
    ex = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    user32.SetWindowLongW(
        hwnd,
        GWL_EXSTYLE,
        ex | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
    )
    excluded = bool(user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE))
    return int(hwnd), excluded


class SkydiveOverlay:
    """Smoothly gliding labeled AI arrow cursor with fading trail dots, excluded from screen capture."""

    def __init__(self) -> None:
        self._q: "queue.Queue[tuple]" = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self._started = threading.Event()
        self._available = False
        self.enabled = True
        self.capture_excluded = False
        self.hwnd = 0

    def start(self, master: Any = None) -> bool:
        if master is not None:
            return self._attach_toplevel(master)
        if self._thread and self._thread.is_alive():
            return self._available
        self._thread = threading.Thread(target=self._run_standalone_tk, daemon=True)
        self._thread.start()
        self._started.wait(timeout=2.0)
        return self._available

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = bool(enabled)
        if not self.enabled and self._available:
            self._q.put(("hide",))

    def set_paused(self, paused: bool) -> None:
        if self._available:
            self._q.put(("paused", bool(paused)))

    def show_action(
        self,
        label: str,
        x: Optional[int] = None,
        y: Optional[int] = None,
        rect: Optional[Tuple[int, int, int, int]] = None,
        duration_ms: int = 1200,
    ) -> None:
        if not self._available or not self.enabled:
            return
        if x is None and rect is not None:
            x = (rect[0] + rect[2]) // 2
            y = (rect[1] + rect[3]) // 2
        self._q.put(("action", label[:22], x, y, duration_ms))

    def show_status(self, text: str, duration_ms: int = 1500) -> None:
        if not self._available or not self.enabled:
            return
        self._q.put(("status", text[:22], duration_ms))

    def stop(self) -> None:
        if self._available:
            self._q.put(("quit",))

    def _build_cursor_ui(self, win: Any, tk_mod: Any) -> None:
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.attributes("-transparentcolor", TRANSPARENT_KEY)
        win.attributes("-alpha", 0.0)
        win.configure(bg=TRANSPARENT_KEY)
        win.geometry(f"{CURSOR_W}x{CURSOR_H}+200+200")

        canvas = tk_mod.Canvas(win, width=CURSOR_W, height=CURSOR_H, bg=TRANSPARENT_KEY, highlightthickness=0)
        canvas.pack()
        # Arrow tip at (1, 1) points directly at the target pixel
        arrow = canvas.create_polygon(
            1, 1, 1, 22, 6, 17, 10, 26, 14, 24, 10, 15, 17, 15,
            fill=ACTIVE_COLOR, outline="#FFFFFF", width=1.5,
        )
        pill = canvas.create_rectangle(19, 16, 145, 35, fill=ACTIVE_COLOR, outline="#FFFFFF", width=1)
        tag = canvas.create_text(82, 25, text="Gemini", fill="#0B132B", font=("Segoe UI", 8, "bold"))

        self.hwnd, self.capture_excluded = apply_clickthrough_and_exclude_capture(win)

        # Lightweight fading trail dot windows (also click-through & excluded from capture)
        trail_wins: List[Any] = []
        for idx, col in enumerate(TRAIL_COLORS):
            sz = 6 + idx * 2
            tw = tk_mod.Toplevel(win)
            tw.overrideredirect(True)
            tw.attributes("-topmost", True)
            tw.attributes("-transparentcolor", TRANSPARENT_KEY)
            tw.attributes("-alpha", 0.0)
            tw.configure(bg=TRANSPARENT_KEY)
            tw.geometry(f"{sz}x{sz}+0+0")
            tc = tk_mod.Canvas(tw, width=sz, height=sz, bg=TRANSPARENT_KEY, highlightthickness=0)
            tc.pack()
            tc.create_oval(1, 1, sz - 1, sz - 1, fill=col, outline="")
            apply_clickthrough_and_exclude_capture(tw)
            trail_wins.append((tw, sz))

        state = {"x": 200, "y": 200, "shown": False, "last": 0.0, "history": []}

        def _hide_trail() -> None:
            for tw, _ in trail_wins:
                tw.attributes("-alpha", 0.0)

        def _update_trail(px: int, py: int) -> None:
            hist = state["history"]
            hist.append((px, py))
            if len(hist) > len(trail_wins) + 1:
                del hist[0]
            # Draw oldest dots dimmer/smaller behind the arrow tip
            pts = hist[:-1]
            offset = len(trail_wins) - len(pts)
            for i, (tw, sz) in enumerate(trail_wins):
                pi = i - offset
                if pi >= 0:
                    tx, ty = pts[pi]
                    tw.geometry(f"+{tx - sz // 2}+{ty - sz // 2}")
                    tw.attributes("-alpha", round(0.18 + 0.14 * i, 2))
                    tw.lift()
                else:
                    tw.attributes("-alpha", 0.0)

        def _set_visible(vis: bool) -> None:
            if vis != state["shown"]:
                win.attributes("-alpha", 0.96 if vis else 0.0)
                state["shown"] = vis
                if not vis:
                    _hide_trail()
                    state["history"].clear()

        def _place(px: int, py: int) -> None:
            win.geometry(f"+{px}+{py}")
            state["x"], state["y"] = px, py
            _update_trail(px, py)

        def _glide(tx: int, ty: int, step: int = 1) -> None:
            sx, sy = state["x"], state["y"]
            if not state["shown"] or step >= GLIDE_STEPS:
                _place(tx, ty)
                if step >= GLIDE_STEPS:
                    win.after(220, _hide_trail)
                return
            t = step / float(GLIDE_STEPS)
            # Smooth cubic ease-out so the glide feels natural like a human hand
            eased = 1.0 - (1.0 - t) ** 3
            _place(round(sx + (tx - sx) * eased), round(sy + (ty - sy) * eased))
            win.after(GLIDE_MS, _glide, tx, ty, step + 1)

        def _tick() -> None:
            try:
                while True:
                    item = self._q.get_nowait()
                    kind = item[0]
                    if kind == "quit":
                        _hide_trail()
                        win.destroy()
                        return
                    if kind == "hide":
                        _set_visible(False)
                    elif kind == "paused":
                        col = PAUSED_COLOR if item[1] else ACTIVE_COLOR
                        canvas.itemconfigure(arrow, fill=col)
                        canvas.itemconfigure(pill, fill=col)
                    elif kind == "status":
                        _, txt, _dur = item
                        canvas.itemconfigure(tag, text=txt or "Gemini")
                        state["last"] = time.time()
                        _set_visible(True)
                    elif kind == "action":
                        _, txt, tx, ty, _dur = item
                        canvas.itemconfigure(tag, text=txt or "Gemini")
                        if tx is not None and ty is not None:
                            _glide(int(tx), int(ty))
                        state["last"] = time.time()
                        _set_visible(True)
                        win.lift()
            except queue.Empty:
                pass
            if state["shown"] and (time.time() - state["last"] > IDLE_HIDE_S):
                _set_visible(False)
            win.after(35, _tick)

        win.after(35, _tick)

    def _attach_toplevel(self, master: Any) -> bool:
        try:
            import tkinter as tk

            top = tk.Toplevel(master)
            self._build_cursor_ui(top, tk)
            self._available = True
            return True
        except Exception:
            self._available = False
            return False

    def _run_standalone_tk(self) -> None:
        try:
            import tkinter as tk

            root = tk.Tk()
            self._build_cursor_ui(root, tk)
            self._available = True
            self._started.set()
            root.mainloop()
        except Exception:
            self._available = False
            self._started.set()
