"""Comprehensive non-destructive live verification suite for win-desktop-mcp v0.5.0."""

from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path

from win_desktop_mcp.engine import DesktopEngine
from win_desktop_mcp.ocr import is_ocr_available


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        eng = DesktopEngine(start_kill_switch=True, enable_overlay=True)
        # Redirect test memory writes to a temp file so smoke tests don't pollute user memory
        eng.memory.path = Path(td) / "test_memory.json"
        eng.memory._ensure_initialized()

        assert eng.overlay is not None, "Expected gliding cursor overlay to start"
        assert eng.overlay.capture_excluded is True, "Expected WDA_EXCLUDEFROMCAPTURE=True on Windows 11"
        eng.overlay.show_action("v0.5.0 Glide", x=300, y=240)
        time.sleep(0.25)
        print(f"[PASS 1] Gliding cursor overlay: started, WDA_EXCLUDEFROMCAPTURE={eng.overlay.capture_excluded}")

        # Live runtime reconfiguration
        cfg = eng.configure(input_mode="background", enable_ocr=True, restore_cursor=True)
        assert cfg["input_mode"] == "background" and cfg["restore_cursor"] is True
        eng.configure(input_mode="auto", restore_cursor=False)
        print("[PASS 2] Live runtime configure(): switched input_mode & restore_cursor dynamically")

        # Local WinRT OCR test on foreground/Electron window (force UIA threshold high so OCR runs)
        assert is_ocr_available() is True, "Expected PyWinRT Windows.Media.Ocr to be available"
        insp = eng.inspect_ui(max_depth=1, max_elements=80, fallback_threshold=999, allow_screenshot_fallback=False)
        assert insp["ok"] is True and insp["snapshot_id"] == "snap_1"
        print(
            f"[PASS 3] 3-tier inspect_ui + Local WinRT OCR: mode={insp['mode']} "
            f"uia={insp['uia_count']} ocr={insp['ocr_count']} snap={insp['snapshot_id']} ({insp['elapsed_ms']}ms)"
        )

        # Snapshot generation guard + 0-1000 normalized coordinate math
        stale = eng.act(action="move", norm_x=500, norm_y=500, snapshot_id="snap_999")
        assert stale["ok"] is False and "Stale snapshot_id" in stale["error"]
        ok_move = eng.act(action="move", norm_x=500, norm_y=500, snapshot_id=insp["snapshot_id"])
        assert ok_move["ok"] is True
        print(f"[PASS 4] Snapshot guard + 0-1000 norm coords: resolved (500,500) -> {ok_move['pos']}")

        # wait_for local polling
        wf = eng.wait_for(title_contains="Program Manager", timeout_s=2.0)
        assert wf["ok"] is True
        print(f"[PASS 5] wait_for: matched window in {wf['elapsed_ms']}ms (0 LLM turns)")

        # Self-learning local memory + 0-token macro save & replay
        eng.memory.add_note("Kimi Code", "Chat box is bottom-left; verify foreground before typing")
        eng.memory.save_workflow("demo_point", [{"action": "move", "norm_x": 400, "norm_y": 400}], "Demo macro")
        hint = eng.memory.get_context_hint("Kimi Code")
        assert "Chat box is bottom-left" in hint and "demo_point" in hint
        macro = eng.memory.get_workflow("demo_point")
        assert macro is not None
        b_res = eng.batch_act(macro["steps"])
        assert b_res["ok"] is True and b_res["completed_steps"] == 1
        print("[PASS 6] Self-learning memory: app profile + notes + 0-token workflow replay verified")

        # Set-of-Mark JPEG
        som_jpg = Path(td) / "som.jpg"
        som = eng.screenshot(title_contains="Program Manager", annotate=True, save_path=som_jpg)
        assert som["ok"] is True and som_jpg.exists() and som["screenshot"]["som_boxes"] > 0
        print(f"[PASS 7] Set-of-Mark JPEG: {som['screenshot']['bytes']:,} bytes, boxes={som['screenshot']['som_boxes']}")

        # Verify Local Whisper + Floating Pill + Eco + Live + MCP modules
        import faster_whisper  # noqa: F401
        from win_desktop_mcp import app, eco_agent, live_agent, local_stt, mcp_server, tool_schemas

        stt = local_stt.LocalVoiceTranscriber(backend="auto")
        assert stt.backend == "auto"
        assert app.FloatingPillApp is not None and mcp_server.mcp is not None
        res_txt, _ = tool_schemas.execute_tool(eng, "list_windows", {})
        assert len(json.loads(res_txt)) >= 1
        print("[PASS 8] Modules verified: faster-whisper, LocalVoiceTranscriber, FloatingPillApp, Eco, Live, MCP")

        if eng.overlay:
            eng.overlay.stop()

    print("ALL V0.5.0 SMOKE TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
