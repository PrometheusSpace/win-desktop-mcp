"""Non-destructive live smoke test for win-desktop-mcp v0.2.0 (UIA, SoM JPEG, live overlay, MCP)."""

from __future__ import annotations

import tempfile
import time
from pathlib import Path

from win_desktop_mcp.engine import DesktopEngine


def main() -> int:
    eng = DesktopEngine(start_kill_switch=True, enable_overlay=True)
    assert eng.overlay is not None, "Expected tkinter click-through overlay to initialize"
    eng.overlay.show_action("v0.2.0 Smoke Test", x=200, y=200, duration_ms=700)
    time.sleep(0.35)
    print("[PASS] overlay: Skydive-style click-through HUD started and rendered")

    wins = eng.get_windows()
    assert len(wins) >= 1, "Expected at least 1 visible window"
    print(f"[PASS] list_windows: found {len(wins)} visible windows (top: {wins[0]['title'][:50]!r})")

    # Test Set-of-Mark annotated screenshot on Program Manager (which exposes desktop UIA icons)
    with tempfile.TemporaryDirectory() as td:
        som_jpg = Path(td) / "som_test.jpg"
        som = eng.screenshot(title_contains="Program Manager", annotate=True, save_path=som_jpg)
        assert som["ok"] is True and som_jpg.exists() and som_jpg.stat().st_size > 1000
        s = som["screenshot"]
        assert s["som_boxes"] > 0, f"Expected >0 Set-of-Mark boxes on Program Manager, got {s['som_boxes']}"
        print(
            f"[PASS] som_screenshot: {s['scaled_size'][0]}x{s['scaled_size'][1]} "
            f"({s['bytes']:,} bytes JPEG, som_boxes={s['som_boxes']})"
        )

        # Test forced screenshot fallback (threshold=9999 guarantees fallback)
        fb_jpg = Path(td) / "fallback_test.jpg"
        fb = eng.inspect_ui(
            max_depth=3,
            max_elements=10,
            fallback_threshold=9999,
            save_screenshot_path=fb_jpg,
        )
        assert fb["ok"] is True and fb["mode"] == "screenshot_fallback"
        assert fb["screenshot"] is not None and fb_jpg.exists()
        print(
            f"[PASS] screenshot_fallback: {fb['screenshot']['scaled_size'][0]}x{fb['screenshot']['scaled_size'][1]} "
            f"({fb['screenshot']['bytes']:,} bytes JPEG)"
        )

    from win_desktop_mcp import mcp_server

    assert mcp_server.mcp is not None
    print("[PASS] mcp_server: v0.2.0 MCPServer imported and ready")
    if eng.overlay:
        eng.overlay.stop()
    print("ALL V0.2.0 SMOKE TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
