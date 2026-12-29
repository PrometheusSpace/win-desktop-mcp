"""Unified hybrid desktop-control engine (UIA-first + SoM JPEG fallback + live overlay)."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Dict, List, Optional

from .capture import capture_screenshot_jpeg
from .overlay import SkydiveOverlay
from .uia_tree import UiElement, extract_uia_tree
from .win32_input import (
    KillSwitch,
    WindowInfo,
    click_mouse,
    drag_mouse,
    find_window,
    focus_window,
    list_windows,
    move_mouse,
    paste_text,
    press_hotkey,
    scroll_mouse,
    type_text,
)


class DesktopEngine:
    """Shared engine used by both the MCP server and the CLI."""

    def __init__(self, start_kill_switch: bool = True, enable_overlay: bool = False) -> None:
        self.kill_switch = KillSwitch()
        if start_kill_switch:
            self.kill_switch.start()
        self.overlay: Optional[SkydiveOverlay] = None
        if enable_overlay:
            ov = SkydiveOverlay()
            if ov.start():
                self.overlay = ov
        self._last_elements: Dict[int, UiElement] = {}
        self._last_window: Optional[WindowInfo] = None

    def get_windows(self) -> List[dict]:
        return [w.to_dict() for w in list_windows()]

    def focus(self, title_contains: Optional[str] = None, hwnd: Optional[int] = None) -> dict:
        self.kill_switch.assert_safe()
        win = find_window(title_contains=title_contains, hwnd=hwnd)
        if not win:
            return {"ok": False, "error": "Window not found"}
        if self.overlay:
            self.overlay.show_status(f"Focus: {win.title[:32]}", duration_ms=1000)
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
        annotate_screenshot: bool = True,
        max_width: int = 1280,
        quality: int = 65,
        save_screenshot_path: Optional[Path] = None,
    ) -> dict:
        """Inspect a window using UIA text first; auto-fallback to compressed JPEG if UIA is sparse."""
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

        el_dicts = [el.to_dict() for el in elements]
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
                som_elements=el_dicts if annotate_screenshot else None,
            )

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return {
            "ok": True,
            "mode": "screenshot_fallback" if used_fallback else "uia_text",
            "elapsed_ms": elapsed_ms,
            "window": win.to_dict(),
            "element_count": len(elements),
            "tree_text": "\n".join(el.to_compact_line() for el in elements),
            "elements": el_dicts,
            "screenshot": screenshot_data,
        }

    def screenshot(
        self,
        title_contains: Optional[str] = None,
        hwnd: Optional[int] = None,
        full_screen: bool = False,
        annotate: bool = False,
        max_width: int = 1280,
        quality: int = 65,
        save_path: Optional[Path] = None,
    ) -> dict:
        rect = None
        win_dict = None
        som_els = None
        if not full_screen:
            win = find_window(title_contains=title_contains, hwnd=hwnd)
            if win and not win.is_minimized:
                rect = (win.left, win.top, win.right, win.bottom)
                win_dict = win.to_dict()
                if annotate:
                    elements, by_id = extract_uia_tree(hwnd=win.hwnd, max_depth=8, max_elements=120)
                    self._last_elements = by_id
                    self._last_window = win
                    som_els = [el.to_dict() for el in elements]
        shot = capture_screenshot_jpeg(
            rect=rect,
            max_width=max_width,
            quality=quality,
            save_path=save_path,
            som_elements=som_els,
        )
        return {"ok": True, "window": win_dict, "screenshot": shot}

    def act(
        self,
        action: str,
        element_id: Optional[int] = None,
        x: Optional[int] = None,
        y: Optional[int] = None,
        x2: Optional[int] = None,
        y2: Optional[int] = None,
        text: Optional[str] = None,
        keys: Optional[List[str]] = None,
        delta: int = -3,
        button: str = "left",
        use_clipboard: bool = True,
    ) -> dict:
        """Execute a single low-latency mouse or keyboard action with optional Skydive overlay."""
        self.kill_switch.assert_safe()
        act_name = action.strip().lower()
        el_rect = None

        if element_id is not None:
            el = self._last_elements.get(element_id)
            if not el:
                return {
                    "ok": False,
                    "error": f"Unknown element_id={element_id}. Run inspect_ui first.",
                }
            x, y = el.cx, el.cy
            el_rect = el.rect

        if act_name == "click":
            if x is None or y is None:
                return {"ok": False, "error": "click requires element_id or (x, y)"}
            if self.overlay:
                self.overlay.show_action(f"Click ({x},{y})", x=x, y=y, rect=el_rect)
            click_mouse(x, y, button=button, clicks=1)
            return {"ok": True, "action": "click", "pos": [x, y], "button": button}

        if act_name == "double_click":
            if x is None or y is None:
                return {"ok": False, "error": "double_click requires element_id or (x, y)"}
            if self.overlay:
                self.overlay.show_action(f"Double-Click ({x},{y})", x=x, y=y, rect=el_rect)
            click_mouse(x, y, button=button, clicks=2)
            return {"ok": True, "action": "double_click", "pos": [x, y]}

        if act_name == "right_click":
            if x is None or y is None:
                return {"ok": False, "error": "right_click requires element_id or (x, y)"}
            if self.overlay:
                self.overlay.show_action(f"Right-Click ({x},{y})", x=x, y=y, rect=el_rect)
            click_mouse(x, y, button="right", clicks=1)
            return {"ok": True, "action": "right_click", "pos": [x, y]}

        if act_name == "drag":
            if x is None or y is None or x2 is None or y2 is None:
                return {"ok": False, "error": "drag requires (x, y) and (x2, y2)"}
            if self.overlay:
                self.overlay.show_action(f"Drag ({x},{y})->({x2},{y2})", x=x2, y=y2, rect=(min(x, x2), min(y, y2), max(x, x2), max(y, y2)))
            drag_mouse(x, y, x2, y2, button=button)
            return {"ok": True, "action": "drag", "from": [x, y], "to": [x2, y2]}

        if act_name == "move":
            if x is None or y is None:
                return {"ok": False, "error": "move requires element_id or (x, y)"}
            if self.overlay:
                self.overlay.show_action(f"Move ({x},{y})", x=x, y=y, duration_ms=500)
            move_mouse(x, y)
            return {"ok": True, "action": "move", "pos": [x, y]}

        if act_name == "scroll":
            if self.overlay:
                self.overlay.show_action(f"Scroll ({delta})", x=x, y=y, duration_ms=600)
            scroll_mouse(delta=delta, x=x, y=y)
            return {"ok": True, "action": "scroll", "delta": delta, "pos": [x, y]}

        if act_name == "type":
            if text is None:
                return {"ok": False, "error": "type requires text"}
            if x is not None and y is not None:
                if self.overlay:
                    self.overlay.show_action(f'Type "{text[:20]}"', x=x, y=y, rect=el_rect)
                click_mouse(x, y, button="left", clicks=1)
                time.sleep(0.05)
            elif self.overlay:
                self.overlay.show_status(f'Type "{text[:24]}"', duration_ms=900)
            # Fast clipboard paste for multi-char strings without newlines; fallback to SendInput Unicode
            used_clip = False
            if use_clipboard and len(text) > 12 and "\n" not in text:
                used_clip = paste_text(text)
            if not used_clip:
                type_text(text)
            return {"ok": True, "action": "type", "chars": len(text), "method": "clipboard" if used_clip else "sendinput"}

        if act_name == "hotkey":
            if not keys:
                return {"ok": False, "error": "hotkey requires keys list, e.g. ['ctrl', 's']"}
            if self.overlay:
                self.overlay.show_status(f"Hotkey: {'+'.join(keys)}", duration_ms=900)
            press_hotkey(keys)
            return {"ok": True, "action": "hotkey", "keys": keys}

        return {"ok": False, "error": f"Unsupported action: {action!r}"}
