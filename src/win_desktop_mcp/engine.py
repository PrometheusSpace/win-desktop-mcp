"""Unified hybrid desktop-control engine (UIA-first + automatic screenshot fallback)."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Dict, List, Optional

from .capture import capture_screenshot_jpeg
from .uia_tree import UiElement, extract_uia_tree
from .win32_input import (
    KillSwitch,
    WindowInfo,
    click_mouse,
    find_window,
    focus_window,
    list_windows,
    move_mouse,
    press_hotkey,
    scroll_mouse,
    type_text,
)


class DesktopEngine:
    """Shared engine used by both the MCP server and the CLI."""

    def __init__(self, start_kill_switch: bool = True) -> None:
        self.kill_switch = KillSwitch()
        if start_kill_switch:
            self.kill_switch.start()
        self._last_elements: Dict[int, UiElement] = {}
        self._last_window: Optional[WindowInfo] = None

    def get_windows(self) -> List[dict]:
        return [w.to_dict() for w in list_windows()]

    def focus(self, title_contains: Optional[str] = None, hwnd: Optional[int] = None) -> dict:
        self.kill_switch.assert_safe()
        win = find_window(title_contains=title_contains, hwnd=hwnd)
        if not win:
            return {"ok": False, "error": "Window not found"}
        ok = focus_window(win.hwnd)
        self._last_window = win
        return {"ok": ok, "window": win.to_dict()}

    def inspect_ui(
        self,
        title_contains: Optional[str] = None,
        hwnd: Optional[int] = None,
        max_depth: int = 8,
        max_elements: int = 120,
        fallback_threshold: int = 4,
        allow_screenshot_fallback: bool = True,
        max_width: int = 1280,
        quality: int = 65,
        save_screenshot_path: Optional[Path] = None,
    ) -> dict:
        """Inspect a window using UIA text first; auto-fallback to JPEG if UIA is sparse."""
        t0 = time.perf_counter()
        win = find_window(title_contains=title_contains, hwnd=hwnd)
        if not win:
            return {"ok": False, "error": "No matching visible window found"}

        elements, by_id = extract_uia_tree(
            hwnd=win.hwnd,
            max_depth=max_depth,
            max_elements=max_elements,
        )
        self._last_elements = by_id
        self._last_window = win

        used_fallback = False
        screenshot_data = None
        if allow_screenshot_fallback and len(elements) < fallback_threshold:
            used_fallback = True
            rect = None if win.is_minimized else (win.left, win.top, win.right, win.bottom)
            screenshot_data = capture_screenshot_jpeg(
                rect=rect,
                max_width=max_width,
                quality=quality,
                save_path=save_screenshot_path,
            )

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return {
            "ok": True,
            "mode": "screenshot_fallback" if used_fallback else "uia_text",
            "elapsed_ms": elapsed_ms,
            "window": win.to_dict(),
            "element_count": len(elements),
            "tree_text": "\n".join(el.to_compact_line() for el in elements),
            "elements": [el.to_dict() for el in elements],
            "screenshot": screenshot_data,
        }

    def screenshot(
        self,
        title_contains: Optional[str] = None,
        hwnd: Optional[int] = None,
        full_screen: bool = False,
        max_width: int = 1280,
        quality: int = 65,
        save_path: Optional[Path] = None,
    ) -> dict:
        rect = None
        win_dict = None
        if not full_screen:
            win = find_window(title_contains=title_contains, hwnd=hwnd)
            if win and not win.is_minimized:
                rect = (win.left, win.top, win.right, win.bottom)
                win_dict = win.to_dict()
        shot = capture_screenshot_jpeg(
            rect=rect,
            max_width=max_width,
            quality=quality,
            save_path=save_path,
        )
        return {"ok": True, "window": win_dict, "screenshot": shot}

    def act(
        self,
        action: str,
        element_id: Optional[int] = None,
        x: Optional[int] = None,
        y: Optional[int] = None,
        text: Optional[str] = None,
        keys: Optional[List[str]] = None,
        delta: int = -3,
        button: str = "left",
    ) -> dict:
        """Execute a single low-latency mouse or keyboard action."""
        self.kill_switch.assert_safe()
        act_name = action.strip().lower()

        if element_id is not None:
            el = self._last_elements.get(element_id)
            if not el:
                return {
                    "ok": False,
                    "error": f"Unknown element_id={element_id}. Run inspect_ui first.",
                }
            x, y = el.cx, el.cy

        if act_name == "click":
            if x is None or y is None:
                return {"ok": False, "error": "click requires element_id or (x, y)"}
            click_mouse(x, y, button=button, clicks=1)
            return {"ok": True, "action": "click", "pos": [x, y], "button": button}

        if act_name == "double_click":
            if x is None or y is None:
                return {"ok": False, "error": "double_click requires element_id or (x, y)"}
            click_mouse(x, y, button=button, clicks=2)
            return {"ok": True, "action": "double_click", "pos": [x, y]}

        if act_name == "right_click":
            if x is None or y is None:
                return {"ok": False, "error": "right_click requires element_id or (x, y)"}
            click_mouse(x, y, button="right", clicks=1)
            return {"ok": True, "action": "right_click", "pos": [x, y]}

        if act_name == "move":
            if x is None or y is None:
                return {"ok": False, "error": "move requires element_id or (x, y)"}
            move_mouse(x, y)
            return {"ok": True, "action": "move", "pos": [x, y]}

        if act_name == "scroll":
            scroll_mouse(delta=delta, x=x, y=y)
            return {"ok": True, "action": "scroll", "delta": delta, "pos": [x, y]}

        if act_name == "type":
            if text is None:
                return {"ok": False, "error": "type requires text"}
            if x is not None and y is not None:
                click_mouse(x, y, button="left", clicks=1)
                time.sleep(0.05)
            type_text(text)
            return {"ok": True, "action": "type", "chars": len(text)}

        if act_name == "hotkey":
            if not keys:
                return {"ok": False, "error": "hotkey requires keys list, e.g. ['ctrl', 's']"}
            press_hotkey(keys)
            return {"ok": True, "action": "hotkey", "keys": keys}

        return {"ok": False, "error": f"Unsupported action: {action!r}"}
