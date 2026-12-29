"""1-line CLI v0.5.0 for non-MCP agents (Kimi, shell scripts, Windows Sandbox) and human testing."""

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
        description="Token-efficient hybrid Windows UIA + Local WinRT OCR + SoM JPEG desktop controller",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="List visible top-level windows")

    p_focus = sub.add_parser("focus", help="Focus a window by title or HWND")
    p_focus.add_argument("--title", default=None)
    p_focus.add_argument("--hwnd", type=int, default=None)

    p_insp = sub.add_parser("inspect", help="Inspect window (UIA -> Local OCR -> JPEG fallback)")
    p_insp.add_argument("--title", default=None)
    p_insp.add_argument("--hwnd", type=int, default=None)
    p_insp.add_argument("--max-depth", type=int, default=8)
    p_insp.add_argument("--max-elements", type=int, default=120)
    p_insp.add_argument("--fallback-threshold", type=int, default=4)
    p_insp.add_argument("--no-ocr", action="store_true")
    p_insp.add_argument("--no-fallback", action="store_true")
    p_insp.add_argument("--save-screenshot", default=None)
    p_insp.add_argument("--json", action="store_true", dest="as_json")

    p_shot = sub.add_parser("screenshot", help="Capture compressed JPEG screenshot")
    p_shot.add_argument("--title", default=None)
    p_shot.add_argument("--hwnd", type=int, default=None)
    p_shot.add_argument("--full-screen", action="store_true")
    p_shot.add_argument("--annotate", action="store_true")
    p_shot.add_argument("--max-width", type=int, default=1280)
    p_shot.add_argument("--quality", type=int, default=65)
    p_shot.add_argument("--out", required=True)

    p_wait = sub.add_parser("wait", help="Wait locally for window or UIA/OCR text")
    p_wait.add_argument("--title", default=None)
    p_wait.add_argument("--text", default=None)
    p_wait.add_argument("--timeout", type=float, default=8.0)

    p_act = sub.add_parser("act", help="Execute a mouse or keyboard action")
    p_act.add_argument("action", choices=["click", "double_click", "right_click", "drag", "move", "scroll", "type", "hotkey"])
    p_act.add_argument("--x", type=int, default=None)
    p_act.add_argument("--y", type=int, default=None)
    p_act.add_argument("--norm-x", type=int, default=None)
    p_act.add_argument("--norm-y", type=int, default=None)
    p_act.add_argument("--x2", type=int, default=None)
    p_act.add_argument("--y2", type=int, default=None)
    p_act.add_argument("--text", default=None)
    p_act.add_argument("--keys", default=None)
    p_act.add_argument("--delta", type=int, default=-3)
    p_act.add_argument("--button", default="left")
    p_act.add_argument("--mode", choices=["auto", "background", "real"], default="auto")
    p_act.add_argument("--no-clipboard", action="store_true")

    p_mem = sub.add_parser("memory", help="Inspect or add self-learning local memory notes")
    p_mem.add_argument("--app", default=None)
    p_mem.add_argument("--add-note", default=None)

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
            use_ocr=not args.no_ocr,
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
            print(
                f"# {w['title']} | hwnd={w['hwnd']} | snap={res['snapshot_id']} | mode={res['mode']} "
                f"| uia={res['uia_count']} ocr={res['ocr_count']} | {res['elapsed_ms']}ms"
            )
            if res.get("learned_hint"):
                print(res["learned_hint"])
            if res["tree_text"]:
                print(res["tree_text"])
            if res.get("screenshot"):
                s = res["screenshot"]
                print(f"[screenshot_fallback] {s['scaled_size'][0]}x{s['scaled_size'][1]} ({s['bytes']} bytes) saved={s['saved_path']}")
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
        res["screenshot"].pop("base64", None)
        print(json.dumps(res, indent=2))
        return 0

    if args.cmd == "wait":
        print(json.dumps(eng.wait_for(title_contains=args.title, text_contains=args.text, timeout_s=args.timeout), indent=2))
        return 0

    if args.cmd == "act":
        keys = [k.strip() for k in args.keys.split("+") if k.strip()] if args.keys else None
        res = eng.act(
            action=args.action,
            x=args.x,
            y=args.y,
            norm_x=args.norm_x,
            norm_y=args.norm_y,
            x2=args.x2,
            y2=args.y2,
            text=args.text,
            keys=keys,
            delta=args.delta,
            button=args.button,
            use_clipboard=not args.no_clipboard,
            input_mode=args.mode,
        )
        print(json.dumps(res, indent=2))
        return 0 if res.get("ok") else 1

    if args.cmd == "memory":
        if args.add_note:
            print(json.dumps(eng.memory.add_note(args.app or "global", args.add_note), indent=2))
        else:
            print(json.dumps(eng.memory.dump(args.app), indent=2))
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
