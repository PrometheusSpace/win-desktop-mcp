"""Non-destructive live smoke test for win-desktop-mcp v0.3.0 (UIA, SoM JPEG, HUD overlay, MCP, Eco & Live modules)."""

from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path

from win_desktop_mcp.engine import DesktopEngine


def main() -> int:
    eng = DesktopEngine(start_kill_switch=True, enable_overlay=True)
    assert eng.overlay is not None, "Expected tkinter click-through overlay to initialize"
    eng.overlay.show_action("v0.3.0 Smoke Test", x=220, y=220, duration_ms=600)
    time.sleep(0.3)
    print("[PASS] overlay: Skydive-style click-through HUD started and rendered")

    wins = eng.get_windows()
    assert len(wins) >= 1
    print(f"[PASS] list_windows: found {len(wins)} visible windows")

    with tempfile.TemporaryDirectory() as td:
        som_jpg = Path(td) / "som_test.jpg"
        som = eng.screenshot(title_contains="Program Manager", annotate=True, save_path=som_jpg)
        assert som["ok"] is True and som_jpg.exists() and som["screenshot"]["som_boxes"] > 0
        print(f"[PASS] som_screenshot: {som['screenshot']['bytes']:,} bytes JPEG, som_boxes={som['screenshot']['som_boxes']}")

        fb_jpg = Path(td) / "fallback_test.jpg"
        fb = eng.inspect_ui(max_depth=3, max_elements=10, fallback_threshold=9999, save_screenshot_path=fb_jpg)
        assert fb["ok"] is True and fb["mode"] == "screenshot_fallback" and fb_jpg.exists()
        print(f"[PASS] screenshot_fallback: {fb['screenshot']['bytes']:,} bytes JPEG")

    # Verify v0.3.0 Eco + Live + Floating App + Tool Schema modules
    from win_desktop_mcp import app, eco_agent, live_agent, mcp_server, tool_schemas

    res_json, img = tool_schemas.execute_tool(eng, "list_windows", {})
    assert len(json.loads(res_json)) >= 1 and img is None
    assert eco_agent.DEFAULT_ECO_MODEL == "gemini-helium"
    assert live_agent.LIVE_MODEL == "gemini-live-1"
    assert mcp_server.mcp is not None and app.FloatingSkydiveApp is not None
    print("[PASS] v0.3.0 modules: eco_agent (gemini-helium), live_agent (gemini-live-1), app, mcp_server all ready")

    if eng.overlay:
        eng.overlay.stop()
    print("ALL V0.3.0 SMOKE TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
