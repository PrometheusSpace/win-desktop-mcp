"""Unified v0.5.0 hybrid desktop engine: UIA -> Local WinRT OCR -> SoM JPEG, background input, gliding cursor, and self-learning memory."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .bg_router import routed_click, routed_type, window_at_point_checked
from .capture import capture_screenshot_jpeg
from .memory import SelfLearningMemory
from .ocr import extract_window_ocr
from .overlay import SkydiveOverlay
from .uia_tree import UiElement, extract_uia_tree
from .win32_input import (
    KillSwitch,
    SM_CXVIRTUALSCREEN,
    SM_CYVIRTUALSCREEN,
    WindowInfo,
    drag_mouse,
    find_window,
    focus_window,
    list_windows,
    move_mouse,
    press_hotkey,
    scroll_mouse,
    user32,
)


class DesktopEngine:
    """Shared engine used by the MCP server, CLI, Eco Agent, Live Agent, and Floating Pill."""

    def __init__(
        self,
        start_kill_switch: bool = True,
        enable_overlay: bool = False,
        tk_master: Any = None,
    ) -> None:
        self.kill_switch = KillSwitch()
        if start_kill_switch:
            self.kill_switch.start()

        # Live-mutable runtime settings (changeable anytime from Pill UI or configure() tool)
        self.input_mode: str = "auto"  # "auto" | "background" | "real"
        self.enable_ocr: bool = True
        self.enable_jpeg_fallback: bool = True
        self.restore_cursor: bool = False

        self.memory = SelfLearningMemory()
        self.overlay: Optional[SkydiveOverlay] = None
        if enable_overlay:
            ov = SkydiveOverlay()
            if ov.start(master=tk_master):
                self.overlay = ov

        self._snapshot_seq: int = 0
        self._current_snapshot_id: str = "snap_0"
        self._last_elements: Dict[int, UiElement] = {}
        self._last_window: Optional[WindowInfo] = None

    def configure(
        self,
        input_mode: Optional[str] = None,
        enable_ocr: Optional[bool] = None,
        enable_jpeg_fallback: Optional[bool] = None,
        enable_overlay: Optional[bool] = None,
        restore_cursor: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Update engine behavior live without restarting."""
        if input_mode is not None and input_mode.lower() in ("auto", "background", "real"):
            self.input_mode = input_mode.lower()
        if enable_ocr is not None:
            self.enable_ocr = bool(enable_ocr)
        if enable_jpeg_fallback is not None:
            self.enable_jpeg_fallback = bool(enable_jpeg_fallback)
        if restore_cursor is not None:
            self.restore_cursor = bool(restore_cursor)
        if enable_overlay is not None and self.overlay is not None:
            self.overlay.set_enabled(bool(enable_overlay))
        return self.get_config()

    def get_config(self) -> Dict[str, Any]:
        return {
            "input_mode": self.input_mode,
            "enable_ocr": self.enable_ocr,
            "enable_jpeg_fallback": self.enable_jpeg_fallback,
            "restore_cursor": self.restore_cursor,
            "overlay_enabled": bool(self.overlay and self.overlay.enabled),
            "overlay_capture_excluded": bool(self.overlay and self.overlay.capture_excluded),
            "snapshot_id": self._current_snapshot_id,
            "kill_switch_tripped": self.kill_switch.is_tripped(),
        }

    def _next_snapshot_id(self) -> str:
        self._snapshot_seq += 1
        self._current_snapshot_id = f"snap_{self._snapshot_seq}"
        return self._current_snapshot_id

    def _resolve_norm_coords(self, norm_x: int, norm_y: int) -> Tuple[int, int]:
        """Convert 0-1000 normalized coordinates to real screen pixels (scoped to last inspected window if valid)."""
        nx = max(0, min(1000, int(norm_x)))
        ny = max(0, min(1000, int(norm_y)))
        w = self._last_window
        if w and not w.is_minimized and w.width > 10 and w.height > 10:
            return int(w.left + (nx / 1000.0) * w.width), int(w.top + (ny / 1000.0) * w.height)
        sw = max(1, user32.GetSystemMetrics(SM_CXVIRTUALSCREEN))
        sh = max(1, user32.GetSystemMetrics(SM_CYVIRTUALSCREEN))
        return int((nx / 1000.0) * sw), int((ny / 1000.0) * sh)

    def get_windows(self) -> List[dict]:
        return [w.to_dict() for w in list_windows()]

    def focus(self, title_contains: Optional[str] = None, hwnd: Optional[int] = None) -> dict:
        self.kill_switch.assert_safe()
        win = find_window(title_contains=title_contains, hwnd=hwnd)
        if not win:
            return {"ok": False, "error": "Window not found"}
        if self.overlay:
            self.overlay.show_status(f"Focus: {win.title[:16]}")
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
        use_ocr: Optional[bool] = None,
        allow_screenshot_fallback: Optional[bool] = None,
        annotate_screenshot: bool = True,
        max_width: int = 1280,
        quality: int = 65,
        save_screenshot_path: Optional[Path] = None,
    ) -> dict:
        """3-tier perception: UIA text (0 img tokens) -> Local WinRT OCR (0 img tokens) -> SoM JPEG fallback."""
        t0 = time.perf_counter()
        win = find_window(title_contains=title_contains, hwnd=hwnd)
        if not win:
            return {"ok": False, "error": "No matching visible window found"}

        ocr_on = self.enable_ocr if use_ocr is None else bool(use_ocr)
        jpeg_on = self.enable_jpeg_fallback if allow_screenshot_fallback is None else bool(allow_screenshot_fallback)

        elements, by_id = extract_uia_tree(hwnd=win.hwnd, max_depth=max_depth, max_elements=max_elements)
        uia_count = len(elements)
        ocr_count = 0
        mode = "uia_text"

        # Tier 2: Local offline Windows.Media.Ocr when UIA is sparse/empty (e.g. TallyPrime, Electron, canvas)
        if uia_count < fallback_threshold and ocr_on and not win.is_minimized:
            ocr_els = extract_window_ocr(
                rect=(win.left, win.top, win.right, win.bottom),
                start_id=len(elements) + 1,
                max_elements=max(10, max_elements - len(elements)),
            )
            ocr_count = len(ocr_els)
            for oel in ocr_els:
                elements.append(oel)
                by_id[oel.id] = oel
            if ocr_count > 0:
                mode = "ocr_text" if uia_count == 0 else "uia_plus_ocr"

        snap_id = self._next_snapshot_id()
        self._last_elements = by_id
        self._last_window = win
        el_dicts = [el.to_dict() for el in elements]

        # Tier 3: Compressed Set-of-Mark JPEG fallback only if total text elements still < threshold
        screenshot_data = None
        if jpeg_on and len(elements) < fallback_threshold:
            mode = "screenshot_fallback"
            rect = None if win.is_minimized else (win.left, win.top, win.right, win.bottom)
            screenshot_data = capture_screenshot_jpeg(
                rect=rect,
                max_width=max_width,
                quality=quality,
                save_path=save_screenshot_path,
                som_elements=el_dicts if annotate_screenshot else None,
            )

        self.memory.record_observation(win.title, mode=mode, uia_count=uia_count, ocr_count=ocr_count)
        learned_hint = self.memory.get_context_hint(win.title)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)

        return {
            "ok": True,
            "snapshot_id": snap_id,
            "mode": mode,
            "elapsed_ms": elapsed_ms,
            "window": win.to_dict(),
            "uia_count": uia_count,
            "ocr_count": ocr_count,
            "element_count": len(elements),
            "tree_text": "\n".join(el.to_compact_line() for el in elements),
            "learned_hint": learned_hint,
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
                self._last_window = win
                if annotate:
                    elements, by_id = extract_uia_tree(hwnd=win.hwnd, max_depth=8, max_elements=120)
                    if len(elements) < 4 and self.enable_ocr:
                        ocr_els = extract_window_ocr(rect=rect, start_id=len(elements) + 1, max_elements=100)
                        for oel in ocr_els:
                            elements.append(oel)
                            by_id[oel.id] = oel
                    self._last_elements = by_id
                    som_els = [el.to_dict() for el in elements]
        snap_id = self._next_snapshot_id()
        shot = capture_screenshot_jpeg(
            rect=rect,
            max_width=max_width,
            quality=quality,
            save_path=save_path,
            som_elements=som_els,
        )
        return {"ok": True, "snapshot_id": snap_id, "window": win_dict, "screenshot": shot}

    def wait_for(
        self,
        title_contains: Optional[str] = None,
        text_contains: Optional[str] = None,
        timeout_s: float = 8.0,
        poll_s: float = 0.4,
    ) -> dict:
        """Wait locally for a window or UIA/OCR text to appear without burning LLM turns."""
        t0 = time.perf_counter()
        deadline = t0 + max(0.2, min(30.0, timeout_s))
        needle = (text_contains or "").strip().lower()
        while time.perf_counter() < deadline:
            self.kill_switch.assert_safe()
            win = find_window(title_contains=title_contains)
            if win:
                if not needle:
                    return {
                        "ok": True,
                        "matched": "window",
                        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                        "window": win.to_dict(),
                    }
                res = self.inspect_ui(hwnd=win.hwnd, allow_screenshot_fallback=False, max_elements=120)
                if res.get("ok") and needle in (res.get("tree_text") or "").lower():
                    return {
                        "ok": True,
                        "matched": "text",
                        "snapshot_id": res["snapshot_id"],
                        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                        "window": win.to_dict(),
                    }
            time.sleep(max(0.1, poll_s))
        return {"ok": False, "error": "Timed out waiting for target condition", "timeout_s": timeout_s}

    def act(
        self,
        action: str,
        element_id: Optional[int] = None,
        x: Optional[int] = None,
        y: Optional[int] = None,
        norm_x: Optional[int] = None,
        norm_y: Optional[int] = None,
        x2: Optional[int] = None,
        y2: Optional[int] = None,
        text: Optional[str] = None,
        keys: Optional[List[str]] = None,
        delta: int = -3,
        button: str = "left",
        use_clipboard: bool = True,
        input_mode: Optional[str] = None,
        snapshot_id: Optional[str] = None,
    ) -> dict:
        """Execute a mouse or keyboard action via background-first routing + gliding cursor."""
        self.kill_switch.assert_safe()
        if snapshot_id and snapshot_id != self._current_snapshot_id:
            return {
                "ok": False,
                "error": f"Stale snapshot_id={snapshot_id!r} (latest is {self._current_snapshot_id!r}). Run inspect_ui again.",
            }

        act_name = action.strip().lower()
        mode = (input_mode or self.input_mode).lower()
        el_rect = None
        target_hwnd = self._last_window.hwnd if self._last_window else None
        target_title = self._last_window.title if self._last_window else ""

        if element_id is not None:
            el = self._last_elements.get(element_id)
            if not el:
                return {"ok": False, "error": f"Unknown element_id={element_id}. Run inspect_ui first."}
            x, y = el.cx, el.cy
            el_rect = el.rect
        elif (x is None or y is None) and norm_x is not None and norm_y is not None:
            x, y = self._resolve_norm_coords(norm_x, norm_y)

        if act_name in ("click", "double_click", "right_click"):
            if x is None or y is None:
                return {"ok": False, "error": f"{act_name} requires element_id, (x, y), or (norm_x, norm_y)"}
            clicks = 2 if act_name == "double_click" else 1
            btn = "right" if act_name == "right_click" else button
            if self.overlay:
                self.overlay.show_action(f"{act_name.replace('_', ' ').title()}", x=x, y=y, rect=el_rect)
            route = routed_click(
                x, y, button=btn, clicks=clicks, input_mode=mode, restore_cursor=self.restore_cursor
            )
            self.memory.record_route_outcome(target_title, route)
            return {"ok": True, "action": act_name, "pos": [x, y], "route": route}

        if act_name == "drag":
            if x is None or y is None or x2 is None or y2 is None:
                return {"ok": False, "error": "drag requires (x, y) and (x2, y2)"}
            window_at_point_checked(x, y)
            if self.overlay:
                self.overlay.show_action("Drag", x=x2, y=y2)
            drag_mouse(x, y, x2, y2, button=button)
            return {"ok": True, "action": "drag", "from": [x, y], "to": [x2, y2], "route": "real"}

        if act_name == "move":
            if x is None or y is None:
                return {"ok": False, "error": "move requires element_id, (x, y), or (norm_x, norm_y)"}
            if self.overlay:
                self.overlay.show_action("Point", x=x, y=y)
            if mode == "real":
                move_mouse(x, y)
            return {"ok": True, "action": "move", "pos": [x, y], "route": mode}

        if act_name == "scroll":
            if self.overlay and x is not None and y is not None:
                self.overlay.show_action(f"Scroll {delta}", x=x, y=y)
            scroll_mouse(delta=delta, x=x, y=y)
            return {"ok": True, "action": "scroll", "delta": delta, "pos": [x, y]}

        if act_name == "type":
            if text is None:
                return {"ok": False, "error": "type requires text"}
            if self.overlay:
                self.overlay.show_action(f'Type "{text[:14]}"', x=x, y=y, rect=el_rect)
            method, route = routed_type(
                text=text,
                target_hwnd=target_hwnd,
                x=x,
                y=y,
                input_mode=mode,
                use_clipboard=use_clipboard,
                restore_focus=self.restore_cursor,
            )
            self.memory.record_route_outcome(target_title, route)
            return {"ok": True, "action": "type", "chars": len(text), "method": method, "route": route}

        if act_name == "hotkey":
            if not keys:
                return {"ok": False, "error": "hotkey requires keys list, e.g. ['ctrl', 's']"}
            if target_hwnd:
                focus_window(target_hwnd, timeout=0.4)
            if self.overlay:
                self.overlay.show_status("+".join(keys))
            press_hotkey(keys)
            return {"ok": True, "action": "hotkey", "keys": keys, "route": "real"}

        return {"ok": False, "error": f"Unsupported action: {action!r}"}

    def batch_act(self, steps: List[Dict[str, Any]], stop_on_error: bool = True) -> dict:
        """Execute a predictable multi-step sequence in one round-trip (or replay a 0-token learned workflow)."""
        results: List[dict] = []
        for idx, step in enumerate(steps):
            self.kill_switch.assert_safe()
            kind = str(step.get("action", "")).strip().lower()
            if kind == "focus":
                r = self.focus(title_contains=step.get("title_contains"), hwnd=step.get("hwnd"))
            elif kind == "wait_for":
                r = self.wait_for(
                    title_contains=step.get("title_contains"),
                    text_contains=step.get("text_contains"),
                    timeout_s=float(step.get("timeout_s", 5.0)),
                )
            elif kind == "sleep":
                ms = max(10, min(5000, int(step.get("ms", 200))))
                time.sleep(ms / 1000.0)
                r = {"ok": True, "action": "sleep", "ms": ms}
            else:
                r = self.act(
                    action=kind,
                    element_id=step.get("element_id"),
                    x=step.get("x"),
                    y=step.get("y"),
                    norm_x=step.get("norm_x"),
                    norm_y=step.get("norm_y"),
                    x2=step.get("x2"),
                    y2=step.get("y2"),
                    text=step.get("text"),
                    keys=step.get("keys"),
                    delta=int(step.get("delta", -3)),
                    button=str(step.get("button", "left")),
                    use_clipboard=bool(step.get("use_clipboard", True)),
                    input_mode=step.get("input_mode"),
                )
            r["step_index"] = idx
            results.append(r)
            if not r.get("ok") and stop_on_error:
                return {"ok": False, "completed_steps": idx, "results": results}
        return {"ok": True, "completed_steps": len(results), "results": results}
