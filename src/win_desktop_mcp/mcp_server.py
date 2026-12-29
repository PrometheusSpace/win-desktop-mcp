"""Official stdio MCP server v0.5.0 exposing hybrid UIA + Local OCR + SoM JPEG + background routing + self-learning memory."""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

try:
    from mcp.server.mcpserver import MCPServer as _MCPServer
except ImportError:
    from mcp.server.fastmcp import FastMCP as _MCPServer  # type: ignore

from mcp.types import ImageContent, TextContent

from .engine import DesktopEngine

mcp = _MCPServer("win-desktop-mcp")
_ENABLE_OVERLAY = os.environ.get("WIN_DESKTOP_OVERLAY", "1") != "0"
_engine = DesktopEngine(start_kill_switch=True, enable_overlay=_ENABLE_OVERLAY)


@mcp.tool()
def list_windows() -> str:
    """List visible top-level Windows apps with hwnd, pid, title, and bounding rect."""
    return json.dumps(_engine.get_windows(), indent=2)


@mcp.tool()
def focus_window(title_contains: Optional[str] = None, hwnd: Optional[int] = None) -> str:
    """Bring a window to the foreground and verify Windows actually switched focus to it."""
    return json.dumps(_engine.focus(title_contains=title_contains, hwnd=hwnd))


@mcp.tool()
def inspect_ui(
    title_contains: Optional[str] = None,
    hwnd: Optional[int] = None,
    max_depth: int = 8,
    max_elements: int = 120,
    fallback_threshold: int = 4,
    use_ocr: Optional[bool] = None,
    allow_screenshot_fallback: Optional[bool] = None,
) -> List[Any]:
    """3-tier window inspection: UIA text (0 image tokens) -> Local WinRT OCR (0 image tokens) -> SoM JPEG fallback."""
    res = _engine.inspect_ui(
        title_contains=title_contains,
        hwnd=hwnd,
        max_depth=max_depth,
        max_elements=max_elements,
        fallback_threshold=fallback_threshold,
        use_ocr=use_ocr,
        allow_screenshot_fallback=allow_screenshot_fallback,
    )
    if not res.get("ok"):
        return [TextContent(type="text", text=json.dumps(res))]

    header = (
        f"Window: {res['window']['title']} (hwnd={res['window']['hwnd']}, snap={res['snapshot_id']}, "
        f"mode={res['mode']}, uia={res['uia_count']}, ocr={res['ocr_count']}, {res['elapsed_ms']}ms)\n"
    )
    hint = f"[Learned memory]\n{res['learned_hint']}\n" if res.get("learned_hint") else ""
    body = res["tree_text"] or "(no UIA/OCR elements found; see attached screenshot)"
    out: List[Any] = [TextContent(type="text", text=header + hint + body)]
    shot = res.get("screenshot")
    if shot and shot.get("base64"):
        out.append(ImageContent(type="image", data=shot["base64"], mimeType=shot["mime_type"]))
    return out


@mcp.tool()
def screenshot(
    title_contains: Optional[str] = None,
    hwnd: Optional[int] = None,
    full_screen: bool = False,
    annotate: bool = True,
    max_width: int = 1280,
    quality: int = 65,
) -> List[Any]:
    """Capture an on-demand compressed JPEG screenshot (with optional Set-of-Mark numbered boxes)."""
    res = _engine.screenshot(
        title_contains=title_contains,
        hwnd=hwnd,
        full_screen=full_screen,
        annotate=annotate,
        max_width=max_width,
        quality=quality,
    )
    shot = res["screenshot"]
    meta = {
        "snapshot_id": res["snapshot_id"],
        "window": res["window"],
        "origin": shot["origin"],
        "orig_size": shot["orig_size"],
        "scaled_size": shot["scaled_size"],
        "scale": shot["scale"],
        "bytes": shot["bytes"],
        "som_boxes": shot.get("som_boxes", 0),
    }
    return [
        TextContent(type="text", text=json.dumps(meta)),
        ImageContent(type="image", data=shot["base64"], mimeType=shot["mime_type"]),
    ]


@mcp.tool()
def act(
    action: str,
    element_id: Optional[int] = None,
    norm_x: Optional[int] = None,
    norm_y: Optional[int] = None,
    x: Optional[int] = None,
    y: Optional[int] = None,
    x2: Optional[int] = None,
    y2: Optional[int] = None,
    text: Optional[str] = None,
    keys: Optional[List[str]] = None,
    delta: int = -3,
    button: str = "left",
    use_clipboard: bool = True,
    input_mode: Optional[str] = None,
    snapshot_id: Optional[str] = None,
) -> str:
    """Execute a mouse/keyboard action via background-first routing (`auto`/`background`/`real`) + gliding cursor.

    Supports `element_id`, 0-1000 normalized `(norm_x, norm_y)`, or raw screen `(x, y)`.
    """
    return json.dumps(
        _engine.act(
            action=action,
            element_id=element_id,
            norm_x=norm_x,
            norm_y=norm_y,
            x=x,
            y=y,
            x2=x2,
            y2=y2,
            text=text,
            keys=keys,
            delta=delta,
            button=button,
            use_clipboard=use_clipboard,
            input_mode=input_mode,
            snapshot_id=snapshot_id,
        )
    )


@mcp.tool()
def batch_act(steps: List[Dict[str, Any]], stop_on_error: bool = True) -> str:
    """Execute multiple predictable steps (focus, click, type, hotkey, wait_for, sleep) in one MCP round-trip."""
    return json.dumps(_engine.batch_act(steps=steps, stop_on_error=stop_on_error))


@mcp.tool()
def wait_for(
    title_contains: Optional[str] = None,
    text_contains: Optional[str] = None,
    timeout_s: float = 8.0,
) -> str:
    """Wait locally for a window or UIA/OCR text to appear without burning LLM turns."""
    return json.dumps(_engine.wait_for(title_contains=title_contains, text_contains=text_contains, timeout_s=timeout_s))


@mcp.tool()
def configure_desktop(
    input_mode: Optional[str] = None,
    enable_ocr: Optional[bool] = None,
    enable_jpeg_fallback: Optional[bool] = None,
    enable_overlay: Optional[bool] = None,
    restore_cursor: Optional[bool] = None,
) -> str:
    """Live-change desktop controller settings (`input_mode`: auto/background/real, `enable_ocr`, `enable_overlay`, `restore_cursor`)."""
    return json.dumps(
        _engine.configure(
            input_mode=input_mode,
            enable_ocr=enable_ocr,
            enable_jpeg_fallback=enable_jpeg_fallback,
            enable_overlay=enable_overlay,
            restore_cursor=restore_cursor,
        )
    )


@mcp.tool()
def memory_op(
    op: str = "get",
    app: Optional[str] = None,
    note: Optional[str] = None,
    workflow_name: Optional[str] = None,
    description: str = "",
    steps: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Read or update self-learning local memory (`get`, `add_note`, `save_workflow`, `replay_workflow`)."""
    op_l = op.strip().lower()
    if op_l == "add_note":
        return json.dumps(_engine.memory.add_note(app or "global", note or ""))
    if op_l == "save_workflow":
        return json.dumps(_engine.memory.save_workflow(workflow_name or "", steps or [], description=description))
    if op_l == "replay_workflow":
        wf = _engine.memory.get_workflow(workflow_name or "")
        if not wf:
            return json.dumps({"ok": False, "error": "Workflow not found"})
        return json.dumps(_engine.batch_act(wf["steps"]))
    return json.dumps(_engine.memory.dump(app), indent=2)


@mcp.tool()
def reset_kill_switch() -> str:
    """Clear the global F12 kill switch after the user has reviewed the state."""
    _engine.kill_switch.reset()
    if _engine.overlay:
        _engine.overlay.set_paused(False)
    return json.dumps({"ok": True, "kill_switch_tripped": False})


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
