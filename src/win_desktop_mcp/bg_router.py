"""Background-first input router (`auto` / `background` / `real`) + self-overlay PID guard."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import time
from typing import Optional, Tuple

import uiautomation as auto

from .win32_input import (
    click_mouse,
    focus_window,
    get_cursor_pos,
    get_foreground_hwnd,
    move_mouse,
    paste_text,
    type_text,
    user32,
)

WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_RBUTTONDOWN = 0x0204
WM_RBUTTONUP = 0x0205
WM_LBUTTONDBLCLK = 0x0203
WM_CHAR = 0x0102
MK_LBUTTON = 0x0001
MK_RBUTTON = 0x0002

MESSAGE_DEAF_CLASSES = frozenset(
    {
        "Windows.UI.Core.CoreWindow",
        "ApplicationFrameInputSinkWindow",
        "ApplicationFrameWindow",
        "Windows.UI.Input.InputSite.WindowClass",
    }
)

_OWN_PID = os.getpid()


def _get_class_name(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value or ""


def _is_chromium(hwnd: int) -> bool:
    return _get_class_name(hwnd).startswith(("Chrome_WidgetWin_", "Chrome_RenderWidgetHost"))


def _make_lparam(cx: int, cy: int) -> int:
    return ((cy & 0xFFFF) << 16) | (cx & 0xFFFF)


def window_at_point_checked(x: int, y: int) -> int:
    """Return child HWND at (x, y) while refusing to click our own pill/dialog PID."""
    pt = wt.POINT(int(x), int(y))
    hwnd = int(user32.WindowFromPoint(pt))
    if not hwnd:
        return 0
    pid = wt.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if int(pid.value) == _OWN_PID:
        raise RuntimeError(
            f"Self-click guard: point ({x},{y}) is covered by win-desktop-mcp's own window."
        )
    return hwnd


def _try_uia_click(x: int, y: int) -> bool:
    """Try invoking UIA Invoke/Toggle/SelectionItem directly without moving the user's cursor."""
    try:
        with auto.UIAutomationInitializerInThread(debug=False):
            ctrl = auto.ControlFromPoint(x, y)
            node = ctrl
            for _ in range(3):
                if node is None:
                    break
                ctype = node.ControlTypeName or ""
                if ctype in ("EditControl", "DocumentControl"):
                    return False
                if not (node.Name or "").strip() and (node.FrameworkId or "") in ("Win32", ""):
                    node = node.GetParentControl()
                    continue
                for getter, caller in (
                    ("GetInvokePattern", lambda p: p.Invoke()),
                    ("GetTogglePattern", lambda p: p.Toggle()),
                    ("GetSelectionItemPattern", lambda p: p.Select()),
                ):
                    fn = getattr(node, getter, None)
                    if fn:
                        try:
                            pat = fn()
                            if pat:
                                caller(pat)
                                return True
                        except Exception:
                            pass
                node = node.GetParentControl()
    except Exception:
        pass
    return False


def _try_post_click(x: int, y: int, button: str = "left", clicks: int = 1) -> bool:
    hwnd = window_at_point_checked(x, y)
    if not hwnd:
        return False
    cls = _get_class_name(hwnd)
    if cls in MESSAGE_DEAF_CLASSES:
        return False
    pt = wt.POINT(int(x), int(y))
    if not user32.ScreenToClient(hwnd, ctypes.byref(pt)):
        return False
    lp = _make_lparam(pt.x, pt.y)
    b = button.lower()
    if b == "right":
        ok1 = bool(user32.PostMessageW(hwnd, WM_RBUTTONDOWN, MK_RBUTTON, lp))
        ok2 = bool(user32.PostMessageW(hwnd, WM_RBUTTONUP, 0, lp))
        return ok1 and ok2
    ok = bool(user32.PostMessageW(hwnd, WM_LBUTTONDOWN, MK_LBUTTON, lp))
    ok = ok and bool(user32.PostMessageW(hwnd, WM_LBUTTONUP, 0, lp))
    if clicks >= 2:
        ok = ok and bool(user32.PostMessageW(hwnd, WM_LBUTTONDBLCLK, MK_LBUTTON, lp))
        ok = ok and bool(user32.PostMessageW(hwnd, WM_LBUTTONUP, 0, lp))
    return ok


def routed_click(
    x: int,
    y: int,
    button: str = "left",
    clicks: int = 1,
    input_mode: str = "auto",
    restore_cursor: bool = False,
) -> str:
    """Click via `auto` (uia -> message -> real), `background` (no mouse move), or `real`."""
    window_at_point_checked(x, y)
    mode = input_mode.lower()
    if mode not in ("auto", "background", "real"):
        mode = "auto"

    if mode in ("auto", "background"):
        if button.lower() == "left" and clicks == 1 and _try_uia_click(x, y):
            return "uia"
        if _try_post_click(x, y, button=button, clicks=clicks):
            return "message"
        if mode == "background":
            raise RuntimeError("Background click routes (UIA & PostMessage) unsupported on target control.")

    prev_pos: Optional[Tuple[int, int]] = get_cursor_pos() if restore_cursor else None
    click_mouse(x, y, button=button, clicks=clicks)
    if prev_pos is not None:
        time.sleep(0.03)
        move_mouse(prev_pos[0], prev_pos[1])
    return "real"


def routed_type(
    text: str,
    target_hwnd: Optional[int] = None,
    x: Optional[int] = None,
    y: Optional[int] = None,
    input_mode: str = "auto",
    use_clipboard: bool = True,
    restore_focus: bool = False,
) -> Tuple[str, str]:
    """Type via background UIA ValuePattern / WM_CHAR or verified foreground real input."""
    mode = input_mode.lower()
    if x is not None and y is not None:
        window_at_point_checked(x, y)

    if mode in ("auto", "background"):
        # 1. Try UIA ValuePattern at (x, y) if given
        if x is not None and y is not None and "\n" not in text:
            try:
                with auto.UIAutomationInitializerInThread(debug=False):
                    ctrl = auto.ControlFromPoint(x, y)
                    if ctrl and (ctrl.ControlTypeName or "") in ("EditControl", "ComboBoxControl"):
                        vp = ctrl.GetValuePattern()
                        if vp:
                            vp.SetValue(text)
                            return "uia_value", "uia"
            except Exception:
                pass
        # 2. Try WM_CHAR PostMessage on non-Chromium windows
        hwnd_msg = window_at_point_checked(x, y) if (x is not None and y is not None) else (target_hwnd or 0)
        if hwnd_msg and not _is_chromium(hwnd_msg) and _get_class_name(hwnd_msg) not in MESSAGE_DEAF_CLASSES:
            ok_all = True
            for ch in text:
                wch = 0x0D if ch == "\n" else ord(ch)
                if not user32.PostMessageW(hwnd_msg, WM_CHAR, wch, 1):
                    ok_all = False
                    break
            if ok_all:
                return "wm_char", "message"
        if mode == "background":
            raise RuntimeError("Background typing unsupported on target window (likely Chromium/Electron); use auto or real.")

    prev_fg = get_foreground_hwnd() if restore_focus else None
    prev_pos = get_cursor_pos() if restore_focus else None

    if target_hwnd:
        focus_window(target_hwnd)
    if x is not None and y is not None:
        click_mouse(x, y, button="left", clicks=1)
        time.sleep(0.05)

    used_clip = False
    if use_clipboard and len(text) > 12 and "\n" not in text:
        used_clip = paste_text(text)
    if not used_clip:
        type_text(text)

    if restore_focus and prev_fg and prev_fg != target_hwnd:
        time.sleep(0.04)
        focus_window(prev_fg, timeout=0.3)
    if restore_focus and prev_pos:
        move_mouse(prev_pos[0], prev_pos[1])

    return ("clipboard" if used_clip else "sendinput"), "real"
