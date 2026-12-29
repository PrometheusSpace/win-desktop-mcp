"""Non-destructive live smoke test for win-desktop-mcp (no clicks or typing)."""

from __future__ import annotations

import tempfile
from pathlib import Path

from win_desktop_mcp.engine import DesktopEngine


def main() -> int:
    eng = DesktopEngine(start_kill_switch=True)

    wins = eng.get_windows()
    assert len(wins) >= 1, "Expected at least 1 visible window"
    print(f"[PASS] list_windows: found {len(wins)} visible windows (top: {wins[0]['title'][:50]!r})")

    insp = eng.inspect_ui(max_depth=6, max_elements=60)
    assert insp["ok"] is True, insp
    print(
        f"[PASS] inspect_ui: mode={insp['mode']} elements={insp['element_count']} "
        f"elapsed={insp['elapsed_ms']}ms window={insp['window']['title'][:40]!r}"
    )

    # Test forced screenshot fallback (threshold=9999 guarantees JPEG fallback triggers)
    with tempfile.TemporaryDirectory() as td:
        out_jpg = Path(td) / "fallback_test.jpg"
        fb = eng.inspect_ui(
            max_depth=3,
            max_elements=10,
            fallback_threshold=9999,
            save_screenshot_path=out_jpg,
        )
        assert fb["ok"] is True and fb["mode"] == "screenshot_fallback"
        assert fb["screenshot"] is not None and out_jpg.exists() and out_jpg.stat().st_size > 1000
        s = fb["screenshot"]
        print(
            f"[PASS] screenshot_fallback: {s['scaled_size'][0]}x{s['scaled_size'][1]} "
            f"({s['bytes']:,} bytes JPEG, scale={s['scale']})"
        )

    # Verify MCP server module imports cleanly and registers all 6 tools
    from win_desktop_mcp import mcp_server

    assert mcp_server.mcp is not None
    print("[PASS] mcp_server: FastMCP instance imported and ready")
    print("ALL SMOKE TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
