"""1-line CLI for non-MCP agents (Kimi, shell scripts, Windows Sandbox) and human testing."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .engine import DesktopEngine

sys.stdout.reconfigure(encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="win-desktop",
        description="Token-efficient hybrid Windows UIA + Set-of-Mark JPEG desktop controller",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="List visible top-level windows")

    p_focus = sub.add_parser("focus", help="Focus a window by title or HWND")
    p_focus.add_argument("--title", default=None)
    p_focus.add_argument("--hwnd", type=int, default=None)

    p_insp = sub.add_parser("inspect", help="Inspect UIA text tree (auto-fallback to JPEG)")
    p_insp.add_argument("--title", default=None)
    p_insp.add_argument("--hwnd", type=int, default=None)
    p_insp.add_argument("--max-depth", type=int, default=8)
    p_insp.add_argument("--max-elements", type=int, default=120)
    p_insp.add_argument("--fallback-threshold", type=int, default=4)
    p_insp.add_argument("--no-fallback", action="store_true")
    p_insp.add_argument("--save-screenshot", default=None)
    p_insp.add_argument("--json", action="store_true", dest="as_json")

    p_shot = sub.add_parser("screenshot", help="Capture compressed JPEG screenshot (with optional Set-of-Mark boxes)")
    p_shot.add_argument("--title", default=None)
    p_shot.add_argument("--hwnd", type=int, default=None)
    p_shot.add_argument("--full-screen", action="store_true")
    p_shot.add_argument("--annotate", action="store_true", help="Draw Set-of-Mark numbered boxes on UIA elements")
    p_shot.add_argument("--max-width", type=int, default=1280)
    p_shot.add_argument("--quality", type=int, default=65)
    p_shot.add_argument("--out", required=True, help="Output JPEG path")

    p_act = sub.add_parser("act", help="Execute a mouse or keyboard action")
    p_act.add_argument("action", choices=["click", "double_click", "right_click", "drag", "move", "scroll", "type", "hotkey"])
    p_act.add_argument("--x", type=int, default=None)
    p_act.add_argument("--y", type=int, default=None)
    p_act.add_argument("--x2", type=int, default=None)
    p_act.add_argument("--y2", type=int, default=None)
    p_act.add_argument("--text", default=None)
    p_act.add_argument("--keys", default=None, help="Plus-separated keys, e.g. ctrl+s")
    p_act.add_argument("--delta", type=int, default=-3)
    p_act.add_argument("--button", default="left")
    p_act.add_argument("--no-clipboard", action="store_true")

    args = parser.parse_args()
    eng = DesktopEngine(start_kill_switch=False, enable_overlay=False)

    if args.cmd == "list":
        print(json.dumps(eng.get_windows(), indent=2))
        return 0

    if args.cmd == "focus":
        print(json.dumps(eng.focus(title_contains=args.title, hwnd=args.hwnd), indent=2))
        return 0

    if args.cmd == "inspect":
        save_p = Path(args.save_screenshot) if args.save_screenshot else None
        res = eng.inspect_ui(
            title_contains=args.title,
            hwnd=args.hwnd,
            max_depth=args.max_depth,
            max_elements=args.max_elements,
            fallback_threshold=args.fallback_threshold,
            allow_screenshot_fallback=not args.no_fallback,
            save_screenshot_path=save_p,
        )
        if args.as_json:
            if res.get("screenshot"):
                res["screenshot"] = {k: v for k, v in res["screenshot"].items() if k != "base64"}
            print(json.dumps(res, indent=2))
        else:
            if not res.get("ok"):
                print(res.get("error", "Unknown error"))
                return 1
            w = res["window"]
            print(f"# {w['title']} | hwnd={w['hwnd']} | mode={res['mode']} | elements={res['element_count']} | {res['elapsed_ms']}ms")
            if res["tree_text"]:
                print(res["tree_text"])
            if res.get("screenshot"):
                s = res["screenshot"]
                print(f"[screenshot_fallback] {s['scaled_size'][0]}x{s['scaled_size'][1]} ({s['bytes']} bytes, som_boxes={s.get('som_boxes', 0)}) saved={s['saved_path']}")
        return 0

    if args.cmd == "screenshot":
        res = eng.screenshot(
            title_contains=args.title,
            hwnd=args.hwnd,
            full_screen=args.full_screen,
            annotate=args.annotate,
            max_width=args.max_width,
            quality=args.quality,
            save_path=Path(args.out),
        )
        s = res["screenshot"]
        s.pop("base64", None)
        print(json.dumps(res, indent=2))
        return 0

    if args.cmd == "act":
        keys = [k.strip() for k in args.keys.split("+") if k.strip()] if args.keys else None
        res = eng.act(
            action=args.action,
            x=args.x,
            y=args.y,
            x2=args.x2,
            y2=args.y2,
            text=args.text,
            keys=keys,
            delta=args.delta,
            button=args.button,
            use_clipboard=not args.no_clipboard,
        )
        print(json.dumps(res, indent=2))
        return 0 if res.get("ok") else 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
