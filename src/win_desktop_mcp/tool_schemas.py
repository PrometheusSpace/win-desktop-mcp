"""Shared Gemini Interactions API function tool schemas & dispatcher for v0.5.0 Eco and Live modes."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

from .engine import DesktopEngine

SYSTEM_INSTRUCTION = (
    "You are a fast, token-efficient, self-learning Windows desktop assistant. "
    "1. Always inspect the target window with inspect_ui first (uses 0-image-token Windows UIA text, "
    "then local offline Windows OCR text, and only falls back to a JPEG screenshot when both are empty). "
    "2. Prefer clicking by element_id (or 0-1000 norm_x/norm_y on screenshots). "
    "3. Use batch_act to combine predictable multi-step actions (focus -> click -> type) in one turn, "
    "and wait_for instead of polling screenshots. "
    "4. Sent does not mean verified: confirm critical changes. When you discover a reusable app tip or "
    "macro, save it with memory_op so you get faster and smarter over time."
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
        "description": "Bring a window to the foreground and verify Windows switched focus to it.",
        "parameters": {
            "type": "object",
            "properties": {
                "title_contains": {"type": "string"},
                "hwnd": {"type": "integer"},
            },
        },
    },
    {
        "type": "function",
        "name": "inspect_ui",
        "description": "Inspect window via UIA text -> Local Windows OCR -> JPEG fallback. Returns snapshot_id, elements, and learned_hint.",
        "parameters": {
            "type": "object",
            "properties": {
                "title_contains": {"type": "string"},
                "hwnd": {"type": "integer"},
                "max_elements": {"type": "integer"},
                "use_ocr": {"type": "boolean"},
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
        "description": "Perform mouse/keyboard action via background-first routing (uia -> message -> real). Supports element_id, 0-1000 (norm_x,norm_y), or raw (x,y).",
        "parameters": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["click", "double_click", "right_click", "drag", "move", "scroll", "type", "hotkey"],
                },
                "element_id": {"type": "integer"},
                "norm_x": {"type": "integer", "description": "0-1000 normalized X inside inspected window"},
                "norm_y": {"type": "integer", "description": "0-1000 normalized Y inside inspected window"},
                "x": {"type": "integer"},
                "y": {"type": "integer"},
                "x2": {"type": "integer"},
                "y2": {"type": "integer"},
                "text": {"type": "string"},
                "keys": {"type": "array", "items": {"type": "string"}},
                "delta": {"type": "integer"},
                "button": {"type": "string"},
                "input_mode": {"type": "string", "enum": ["auto", "background", "real"]},
                "snapshot_id": {"type": "string"},
            },
            "required": ["action"],
        },
    },
    {
        "type": "function",
        "name": "batch_act",
        "description": "Run multiple predictable actions (focus, click, type, hotkey, wait_for, sleep) in a single turn.",
        "parameters": {
            "type": "object",
            "properties": {
                "steps": {"type": "array", "items": {"type": "object"}},
            },
            "required": ["steps"],
        },
    },
    {
        "type": "function",
        "name": "wait_for",
        "description": "Wait locally for a window or UIA/OCR text to appear without burning LLM turns.",
        "parameters": {
            "type": "object",
            "properties": {
                "title_contains": {"type": "string"},
                "text_contains": {"type": "string"},
                "timeout_s": {"type": "number"},
            },
        },
    },
    {
        "type": "function",
        "name": "memory_op",
        "description": "Read or update self-learning local memory: op in ['get', 'add_note', 'save_workflow', 'replay_workflow'].",
        "parameters": {
            "type": "object",
            "properties": {
                "op": {"type": "string", "enum": ["get", "add_note", "save_workflow", "replay_workflow"]},
                "app": {"type": "string"},
                "note": {"type": "string"},
                "workflow_name": {"type": "string"},
                "description": {"type": "string"},
                "steps": {"type": "array", "items": {"type": "object"}},
            },
            "required": ["op"],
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
            max_elements=int(args.get("max_elements", 110)),
            use_ocr=args.get("use_ocr"),
        )
        if not res.get("ok"):
            return json.dumps(res), None
        header = (
            f"Window: {res['window']['title']} (hwnd={res['window']['hwnd']}, snap={res['snapshot_id']}, "
            f"mode={res['mode']}, uia={res['uia_count']}, ocr={res['ocr_count']}, {res['elapsed_ms']}ms)\n"
        )
        hint = f"[Learned memory]\n{res['learned_hint']}\n" if res.get("learned_hint") else ""
        b64 = res["screenshot"]["base64"] if res.get("screenshot") else None
        return header + hint + (res["tree_text"] or "(no UIA/OCR elements; screenshot attached)"), b64

    if name == "screenshot":
        res = engine.screenshot(
            title_contains=args.get("title_contains"),
            full_screen=bool(args.get("full_screen", False)),
            annotate=bool(args.get("annotate", True)),
        )
        shot = res["screenshot"]
        meta = {
            "snapshot_id": res["snapshot_id"],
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
            norm_x=args.get("norm_x"),
            norm_y=args.get("norm_y"),
            x=args.get("x"),
            y=args.get("y"),
            x2=args.get("x2"),
            y2=args.get("y2"),
            text=args.get("text"),
            keys=args.get("keys"),
            delta=int(args.get("delta", -3)),
            button=str(args.get("button", "left")),
            input_mode=args.get("input_mode"),
            snapshot_id=args.get("snapshot_id"),
        )
        return json.dumps(res), None

    if name == "batch_act":
        return json.dumps(engine.batch_act(args.get("steps") or [])), None

    if name == "wait_for":
        res = engine.wait_for(
            title_contains=args.get("title_contains"),
            text_contains=args.get("text_contains"),
            timeout_s=float(args.get("timeout_s", 8.0)),
        )
        return json.dumps(res), None

    if name == "memory_op":
        op = str(args.get("op", "get")).lower()
        if op == "add_note":
            return json.dumps(engine.memory.add_note(args.get("app") or "global", args.get("note") or "")), None
        if op == "save_workflow":
            return json.dumps(
                engine.memory.save_workflow(
                    args.get("workflow_name") or "",
                    args.get("steps") or [],
                    description=args.get("description") or "",
                )
            ), None
        if op == "replay_workflow":
            wf = engine.memory.get_workflow(args.get("workflow_name") or "")
            if not wf:
                return json.dumps({"ok": False, "error": "Workflow not found"}), None
            return json.dumps(engine.batch_act(wf["steps"])), None
        return json.dumps(engine.memory.dump(args.get("app"))), None

    return json.dumps({"ok": False, "error": f"Unknown tool: {name}"}), None
