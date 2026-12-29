"""Pure-ctypes Win32 window management, SendInput control, and global F12 kill switch."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import threading
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
shcore = getattr(ctypes.windll, "shcore", None)

# Ensure per-monitor DPI awareness so coordinates match UIA & mss 1:1
try:
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2
except Exception:
    try:
        if shcore is not None:
            shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass

SW_RESTORE = 9
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_VIRTUALDESK = 0x4000

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

VK_F12 = 0x7B

VK_MAP: Dict[str, int] = {
    "enter": 0x0D, "return": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B,
    "space": 0x20, "backspace": 0x08, "bs": 0x08, "delete": 0x2E, "del": 0x2E,
    "insert": 0x2D, "home": 0x24, "end": 0x23, "pageup": 0x21, "pgup": 0x21,
    "pagedown": 0x22, "pgdn": 0x22, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "ctrl": 0x11, "control": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B, "lwin": 0x5B,
    "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73, "f5": 0x74, "f6": 0x75,
    "f7": 0x76, "f8": 0x77, "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B,
}


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wt.LONG),
        ("dy", wt.LONG),
        ("mouseData", wt.DWORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wt.WORD),
        ("wScan", wt.WORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wt.DWORD),
        ("wParamL", wt.WORD),
        ("wParamH", wt.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _INPUT_UNION)]


@dataclass
class WindowInfo:
    hwnd: int
    pid: int
    title: str
    left: int
    top: int
    right: int
    bottom: int
    is_minimized: bool
    is_foreground: bool

    @property
    def width(self) -> int:
        return max(0, self.right - self.left)

    @property
    def height(self) -> int:
        return max(0, self.bottom - self.top)

    def to_dict(self) -> dict:
        return {
            "hwnd": self.hwnd,
            "pid": self.pid,
            "title": self.title,
            "rect": [self.left, self.top, self.right, self.bottom],
            "minimized": self.is_minimized,
            "foreground": self.is_foreground,
        }


class KillSwitch:
    """Monitors global F12 key state so the user can halt automation instantly."""

    def __init__(self, vk: int = VK_F12) -> None:
        self.vk = vk
        self._tripped = threading.Event()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._watch, daemon=True)
        self._thread.start()

    def _watch(self) -> None:
        while not self._stop.is_set():
            if user32.GetAsyncKeyState(self.vk) & 0x8000:
                self._tripped.set()
            time.sleep(0.05)

    def is_tripped(self) -> bool:
        if user32.GetAsyncKeyState(self.vk) & 0x8000:
            self._tripped.set()
        return self._tripped.is_set()

    def reset(self) -> None:
        self._tripped.clear()

    def assert_safe(self) -> None:
        if self.is_tripped():
            raise RuntimeError(
                "Kill switch (F12) was pressed! Call reset_kill_switch before resuming."
            )


def list_windows(include_empty: bool = False) -> List[WindowInfo]:
    """Return visible top-level app windows (excluding tool/overlay windows and our own cursor)."""
    fg = user32.GetForegroundWindow()
    own_pid = os.getpid()
    GWL_EXSTYLE = -20
    WS_EX_TOOLWINDOW = 0x00000080
    results: List[WindowInfo] = []

    EnumWindowsProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def _cb(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        pid = wt.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if int(pid.value) == own_pid:
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length == 0 and not include_empty:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if not title and not include_empty:
            return True
        ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if (ex_style & WS_EX_TOOLWINDOW) and title != "Program Manager":
            return True
        rect = wt.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        if rect.right - rect.left <= 0 or rect.bottom - rect.top <= 0:
            if not user32.IsIconic(hwnd):
                return True
        results.append(
            WindowInfo(
                hwnd=int(hwnd),
                pid=int(pid.value),
                title=title,
                left=rect.left,
                top=rect.top,
                right=rect.right,
                bottom=rect.bottom,
                is_minimized=bool(user32.IsIconic(hwnd)),
                is_foreground=(int(hwnd) == int(fg)),
            )
        )
        return True

    user32.EnumWindows(EnumWindowsProc(_cb), 0)
    results.sort(key=lambda w: (not w.is_foreground, w.is_minimized, w.title.lower()))
    return results


def find_window(title_contains: Optional[str] = None, hwnd: Optional[int] = None) -> Optional[WindowInfo]:
    windows = list_windows()
    if hwnd is not None:
        for w in windows:
            if w.hwnd == hwnd:
                return w
        return None
    if title_contains:
        needle = title_contains.lower()
        for w in windows:
            if needle in w.title.lower():
                return w
        return None
    for w in windows:
        if w.is_foreground:
            return w
    return windows[0] if windows else None


def focus_window(hwnd: int, timeout: float = 0.6) -> bool:
    """Restore/focus a window and verify Windows actually switched foreground to it."""
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    user32.SetForegroundWindow(hwnd)
    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        if int(user32.GetForegroundWindow()) == int(hwnd):
            time.sleep(0.05)
            return True
        time.sleep(0.03)
    return int(user32.GetForegroundWindow()) == int(hwnd)


def get_cursor_pos() -> Tuple[int, int]:
    pt = wt.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return int(pt.x), int(pt.y)


def get_foreground_hwnd() -> int:
    return int(user32.GetForegroundWindow())


def align_pointer(x: int, y: int, tolerance: int = 10) -> None:
    """Move cursor to (x, y) and verify it landed (pattern adapted from OpenSky input-guard.js)."""
    move_mouse(x, y)
    time.sleep(0.015)
    cx, cy = get_cursor_pos()
    if abs(cx - x) <= tolerance and abs(cy - y) <= tolerance:
        return
    # One retry before failing cleanly so we never click off-target
    move_mouse(x, y)
    time.sleep(0.015)
    cx, cy = get_cursor_pos()
    if abs(cx - x) > tolerance or abs(cy - y) > tolerance:
        raise RuntimeError(f"Pointer guard: expected ({x},{y}) but cursor is at ({cx},{cy})")


def _screen_to_abs(x: int, y: int) -> Tuple[int, int]:
    vx = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
    vy = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
    vw = max(1, user32.GetSystemMetrics(SM_CXVIRTUALSCREEN) - 1)
    vh = max(1, user32.GetSystemMetrics(SM_CYVIRTUALSCREEN) - 1)
    ax = int(((x - vx) * 65535) / vw)
    ay = int(((y - vy) * 65535) / vh)
    return ax, ay


def _send_inputs(items: List[INPUT]) -> None:
    arr = (INPUT * len(items))(*items)
    user32.SendInput(len(items), arr, ctypes.sizeof(INPUT))


def move_mouse(x: int, y: int) -> None:
    ax, ay = _screen_to_abs(x, y)
    inp = INPUT(
        type=INPUT_MOUSE,
        u=_INPUT_UNION(
            mi=MOUSEINPUT(
                dx=ax,
                dy=ay,
                mouseData=0,
                dwFlags=MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK,
                time=0,
                dwExtraInfo=0,
            )
        ),
    )
    _send_inputs([inp])


def click_mouse(x: int, y: int, button: str = "left", clicks: int = 1) -> None:
    align_pointer(x, y)
    time.sleep(0.02)
    b = button.lower()
    if b == "right":
        down, up = MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP
    elif b == "middle":
        down, up = MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP
    else:
        down, up = MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP
    for _ in range(max(1, clicks)):
        _send_inputs([
            INPUT(type=INPUT_MOUSE, u=_INPUT_UNION(mi=MOUSEINPUT(0, 0, 0, down, 0, 0))),
            INPUT(type=INPUT_MOUSE, u=_INPUT_UNION(mi=MOUSEINPUT(0, 0, 0, up, 0, 0))),
        ])
        time.sleep(0.03)


def scroll_mouse(delta: int, x: Optional[int] = None, y: Optional[int] = None) -> None:
    if x is not None and y is not None:
        move_mouse(x, y)
        time.sleep(0.02)
    wheel = ctypes.c_uint32(delta * 120).value
    _send_inputs([
        INPUT(type=INPUT_MOUSE, u=_INPUT_UNION(mi=MOUSEINPUT(0, 0, wheel, MOUSEEVENTF_WHEEL, 0, 0)))
    ])


def drag_mouse(x1: int, y1: int, x2: int, y2: int, button: str = "left", steps: int = 12, duration: float = 0.18) -> None:
    """Smoothly drag from (x1, y1) to (x2, y2) using native SendInput."""
    b = button.lower()
    down, up = (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP) if b == "right" else (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP)
    move_mouse(x1, y1)
    time.sleep(0.03)
    _send_inputs([INPUT(type=INPUT_MOUSE, u=_INPUT_UNION(mi=MOUSEINPUT(0, 0, 0, down, 0, 0)))])
    steps = max(2, steps)
    step_delay = max(0.005, duration / steps)
    for i in range(1, steps + 1):
        nx = int(x1 + (x2 - x1) * (i / steps))
        ny = int(y1 + (y2 - y1) * (i / steps))
        move_mouse(nx, ny)
        time.sleep(step_delay)
    _send_inputs([INPUT(type=INPUT_MOUSE, u=_INPUT_UNION(mi=MOUSEINPUT(0, 0, 0, up, 0, 0)))])
    time.sleep(0.03)


CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002


def _set_clipboard_unicode(text: str) -> bool:
    if not user32.OpenClipboard(None):
        return False
    try:
        user32.EmptyClipboard()
        data = (text + "\0").encode("utf-16-le")
        kernel32.GlobalAlloc.restype = wt.HGLOBAL
        kernel32.GlobalLock.argtypes = [wt.HGLOBAL]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [wt.HGLOBAL]
        user32.SetClipboardData.argtypes = [wt.UINT, wt.HANDLE]
        hmem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        if not hmem:
            return False
        ptr = kernel32.GlobalLock(hmem)
        if not ptr:
            return False
        ctypes.memmove(ptr, data, len(data))
        kernel32.GlobalUnlock(hmem)
        user32.SetClipboardData(CF_UNICODETEXT, hmem)
        return True
    finally:
        user32.CloseClipboard()


def paste_text(text: str) -> bool:
    """Fast Unicode text entry via Windows clipboard + Ctrl+V (borrowed from Windows-MCP)."""
    if not _set_clipboard_unicode(text):
        return False
    time.sleep(0.02)
    press_hotkey(["ctrl", "v"])
    time.sleep(0.03)
    return True


def type_text(text: str, interval: float = 0.005) -> None:
    for ch in text:
        if ch == "\n":
            press_hotkey(["enter"])
            continue
        code = ord(ch)
        _send_inputs([
            INPUT(type=INPUT_KEYBOARD, u=_INPUT_UNION(ki=KEYBDINPUT(0, code, KEYEVENTF_UNICODE, 0, 0))),
            INPUT(type=INPUT_KEYBOARD, u=_INPUT_UNION(ki=KEYBDINPUT(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, 0))),
        ])
        if interval > 0:
            time.sleep(interval)


def _key_to_vk(key: str) -> int:
    k = key.strip().lower()
    if k in VK_MAP:
        return VK_MAP[k]
    if len(k) == 1:
        vk = user32.VkKeyScanW(ord(k)) & 0xFF
        if vk != 0xFF:
            return vk
    raise ValueError(f"Unknown key name: {key!r}")


def press_hotkey(keys: List[str]) -> None:
    vks = [_key_to_vk(k) for k in keys]
    downs = [INPUT(type=INPUT_KEYBOARD, u=_INPUT_UNION(ki=KEYBDINPUT(vk, 0, 0, 0, 0))) for vk in vks]
    ups = [INPUT(type=INPUT_KEYBOARD, u=_INPUT_UNION(ki=KEYBDINPUT(vk, 0, KEYEVENTF_KEYUP, 0, 0))) for vk in reversed(vks)]
    _send_inputs(downs + ups)
