"""Official stdio MCP server exposing hybrid Windows desktop control to any AI client."""

from __future__ import annotations

import json
from typing import Any, List, Optional

try:
    from mcp.server.mcpserver import MCPServer as _MCPServer
except ImportError:
    from mcp.server.fastmcp import FastMCP as _MCPServer  # type: ignore

from mcp.types import ImageContent, TextContent

from .engine import DesktopEngine

mcp = _MCPServer("win-desktop-mcp")
_engine = DesktopEngine(start_kill_switch=True)


@mcp.tool()
def list_windows() -> str:
    """List visible top-level Windows apps with hwnd, pid, title, and bounding rect."""
    return json.dumps(_engine.get_windows(), indent=2)


@mcp.tool()
def focus_window(title_contains: Optional[str] = None, hwnd: Optional[int] = None) -> str:
    """Bring a window to the foreground by partial title or HWND."""
    return json.dumps(_engine.focus(title_contains=title_contains, hwnd=hwnd))


@mcp.tool()
def inspect_ui(
    title_contains: Optional[str] = None,
    hwnd: Optional[int] = None,
    max_depth: int = 8,
    max_elements: int = 120,
    fallback_threshold: int = 4,
    allow_screenshot_fallback: bool = True,
) -> List[Any]:
    """Inspect a window using token-efficient Windows UI Automation text first.

    Automatically falls back to a compressed JPEG screenshot if fewer than
    `fallback_threshold` UIA elements are found (e.g. custom-drawn apps or VMs).
    """
    res = _engine.inspect_ui(
        title_contains=title_contains,
        hwnd=hwnd,
        max_depth=max_depth,
        max_elements=max_elements,
        fallback_threshold=fallback_threshold,
        allow_screenshot_fallback=allow_screenshot_fallback,
    )
    if not res.get("ok"):
        return [TextContent(type="text", text=json.dumps(res))]

    header = (
        f"Window: {res['window']['title']} (hwnd={res['window']['hwnd']}, "
        f"mode={res['mode']}, elements={res['element_count']}, {res['elapsed_ms']}ms)\n"
    )
    body = res["tree_text"] or "(no UIA elements found; see attached screenshot)"
    out: List[Any] = [TextContent(type="text", text=header + body)]
    shot = res.get("screenshot")
    if shot and shot.get("base64"):
        out.append(
            ImageContent(
                type="image",
                data=shot["base64"],
                mimeType=shot["mime_type"],
            )
        )
    return out


@mcp.tool()
def screenshot(
    title_contains: Optional[str] = None,
    hwnd: Optional[int] = None,
    full_screen: bool = False,
    max_width: int = 1280,
    quality: int = 65,
) -> List[Any]:
    """Capture an on-demand compressed JPEG screenshot of a window or the full screen."""
    res = _engine.screenshot(
        title_contains=title_contains,
        hwnd=hwnd,
        full_screen=full_screen,
        max_width=max_width,
        quality=quality,
    )
    shot = res["screenshot"]
    meta = {
        "window": res["window"],
        "origin": shot["origin"],
        "orig_size": shot["orig_size"],
        "scaled_size": shot["scaled_size"],
        "scale": shot["scale"],
        "bytes": shot["bytes"],
    }
    return [
        TextContent(type="text", text=json.dumps(meta)),
        ImageContent(type="image", data=shot["base64"], mimeType=shot["mime_type"]),
    ]


@mcp.tool()
def act(
    action: str,
    element_id: Optional[int] = None,
    x: Optional[int] = None,
    y: Optional[int] = None,
    text: Optional[str] = None,
    keys: Optional[List[str]] = None,
    delta: int = -3,
    button: str = "left",
) -> str:
    """Perform a low-latency mouse or keyboard action.

    Supported actions: click, double_click, right_click, move, scroll, type, hotkey.
    Pass `element_id` (from inspect_ui) or raw screen coordinates `(x, y)`.
    Press F12 anytime to trigger the global kill switch.
    """
    res = _engine.act(
        action=action,
        element_id=element_id,
        x=x,
        y=y,
        text=text,
        keys=keys,
        delta=delta,
        button=button,
    )
    return json.dumps(res)


@mcp.tool()
def reset_kill_switch() -> str:
    """Clear the global F12 kill switch after the user has reviewed the state."""
    _engine.kill_switch.reset()
    return json.dumps({"ok": True, "kill_switch_tripped": False})


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
