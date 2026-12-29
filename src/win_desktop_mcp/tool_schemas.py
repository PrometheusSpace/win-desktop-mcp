"""Shared Gemini Interactions API function tool schemas & dispatcher for Eco and Live modes."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Tuple

from .engine import DesktopEngine

SYSTEM_INSTRUCTION = (
    "You are a fast, token-efficient Windows desktop assistant. "
    "Always inspect the target window with inspect_ui first (uses low-token Windows UI Automation text, "
    "with automatic compressed JPEG screenshot fallback if the app is custom-drawn). "
    "Prefer clicking by element_id from inspect_ui. Focus the target window and verify it is actually "
    "in the foreground before typing. Sent does not mean verified: take a snapshot after critical edits."
)

INTERACTION_TOOLS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "name": "list_windows",
        "description": "List visible top-level Windows apps with hwnd, pid, title, and rect.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "type": "function",
        "name": "focus_window",
        "description": "Bring a window to the foreground by partial title or hwnd.",
        "parameters": {
            "type": "object",
            "properties": {
                "title_contains": {"type": "string", "description": "Substring of window title"},
                "hwnd": {"type": "integer", "description": "Window handle"},
            },
        },
    },
    {
        "type": "function",
        "name": "inspect_ui",
        "description": "Inspect a window via Windows UIA text tree (auto-falls back to JPEG if sparse).",
        "parameters": {
            "type": "object",
            "properties": {
                "title_contains": {"type": "string"},
                "hwnd": {"type": "integer"},
                "max_elements": {"type": "integer"},
            },
        },
    },
    {
        "type": "function",
        "name": "screenshot",
        "description": "Capture an on-demand compressed JPEG screenshot with Set-of-Mark numbered boxes.",
        "parameters": {
            "type": "object",
            "properties": {
                "title_contains": {"type": "string"},
                "full_screen": {"type": "boolean"},
                "annotate": {"type": "boolean"},
            },
        },
    },
    {
        "type": "function",
        "name": "act",
        "description": "Perform mouse or keyboard action: click, double_click, right_click, drag, move, scroll, type, hotkey.",
        "parameters": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["click", "double_click", "right_click", "drag", "move", "scroll", "type", "hotkey"],
                },
                "element_id": {"type": "integer"},
                "x": {"type": "integer"},
                "y": {"type": "integer"},
                "x2": {"type": "integer"},
                "y2": {"type": "integer"},
                "text": {"type": "string"},
                "keys": {"type": "array", "items": {"type": "string"}},
                "delta": {"type": "integer"},
                "button": {"type": "string"},
            },
            "required": ["action"],
        },
    },
]


def execute_tool(engine: DesktopEngine, name: str, args: Dict[str, Any]) -> Tuple[str, Optional[str]]:
    """Run a DesktopEngine tool and return (result_text, optional_jpeg_base64)."""
    args = args or {}
    if name == "list_windows":
        return json.dumps(engine.get_windows()), None

    if name == "focus_window":
        res = engine.focus(title_contains=args.get("title_contains"), hwnd=args.get("hwnd"))
        return json.dumps(res), None

    if name == "inspect_ui":
        res = engine.inspect_ui(
            title_contains=args.get("title_contains"),
            hwnd=args.get("hwnd"),
            max_elements=int(args.get("max_elements", 100)),
        )
        if not res.get("ok"):
            return json.dumps(res), None
        header = (
            f"Window: {res['window']['title']} (hwnd={res['window']['hwnd']}, "
            f"mode={res['mode']}, elements={res['element_count']}, {res['elapsed_ms']}ms)\n"
        )
        b64 = res["screenshot"]["base64"] if res.get("screenshot") else None
        return header + (res["tree_text"] or "(no UIA elements; screenshot attached)"), b64

    if name == "screenshot":
        res = engine.screenshot(
            title_contains=args.get("title_contains"),
            full_screen=bool(args.get("full_screen", False)),
            annotate=bool(args.get("annotate", True)),
        )
        shot = res["screenshot"]
        meta = {
            "window": res["window"],
            "scaled_size": shot["scaled_size"],
            "som_boxes": shot.get("som_boxes", 0),
            "bytes": shot["bytes"],
        }
        return json.dumps(meta), shot["base64"]

    if name == "act":
        res = engine.act(
            action=str(args.get("action", "")),
            element_id=args.get("element_id"),
            x=args.get("x"),
            y=args.get("y"),
            x2=args.get("x2"),
            y2=args.get("y2"),
            text=args.get("text"),
            keys=args.get("keys"),
            delta=int(args.get("delta", -3)),
            button=str(args.get("button", "left")),
        )
        return json.dumps(res), None

    return json.dumps({"ok": False, "error": f"Unknown tool: {name}"}), None
