# win-desktop-mcp (v0.5.0)

Self-learning, ultra-low-token **hybrid Windows 11 desktop controller** combining the best engineering patterns from `windows-control-mcp`, `Windows-MCP`, `opensky`, and `opendive` — exposed simultaneously as:
1. **Standard MCP Server (`win-desktop-mcp`)** — 10 focused tools for Antigravity/Gemini, Claude, Codex, Cursor, or any MCP client.
2. **1-Line CLI (`win-desktop`)** — for Kimi, shell scripts, and Windows Sandbox.
3. **Collapsible Floating Pill (`START_skydive_bar.cmd` / `win-desktop-app`)** — sleek `356×44` draggable pill that expands on demand with **live runtime toggles**, **offline `faster-whisper` push-to-talk**, **Eco Mode (`gemini-helium`)**, and **Live Mode (`gemini-live-1`)**.

---

## What's New in v0.5.0
1. **3-Tier 0-Image-Token Perception Ladder (`inspect_ui`):**
   - **Tier 1:** Windows UI Automation (UIA) text tree (`0` image tokens).
   - **Tier 2:** **Built-in Local Windows OCR (`Windows.Media.Ocr`)** — extracts clickable `[id] OCR "Balance Sheet" (x,y)` lines offline in ~80–200 ms for custom-drawn apps (TallyPrime, Electron, canvases) with **`0` image tokens**!
   - **Tier 3:** Compressed Set-of-Mark (SoM) JPEG fallback only when both UIA and OCR return `< fallback_threshold` items.
2. **Background-First Input Router (`auto` / `background` / `real`) + Self-Click Guard:**
   - Tries silent UIA `Invoke`/`Toggle`/`Select`/`ValuePattern` → Win32 `PostMessage` (`WM_LBUTTONDOWN` / `WM_CHAR`) before touching your real cursor, with optional **Keep Mouse (`restore_cursor`)** and PID-checked self-click protection.
3. **`WDA_EXCLUDEFROMCAPTURE` Gliding `"Gemini"` Arrow Cursor (`148×38`):**
   - Smooth 8-step `112 ms` glide pointing directly at `(x, y)` — visible to **you**, **100% invisible to AI screenshots & OCR** (`SetWindowDisplayAffinity(0x11)`), auto-hides when idle, turns grey on `F12` pause.
4. **Self-Learning Local Memory (`~/.win-desktop-mcp/learned_memory.json`):**
   - Automatically learns each app's best perception tier & input route, stores per-app quirks/notes (`🧠 Learn`), and saves reusable **0-token macros** (`!workflow_name` or `memory_op(op="replay_workflow")`).
5. **Offline Local Whisper Push-to-Talk (`faster-whisper` int8 CPU + Windows SAPI + `gemini-transcribe-1`):**
   - Speak commands into Eco Mode with **0 streaming audio tokens** via `🎤 Talk`, or switch STT/Input/OCR/Cursor settings **live mid-session** right inside the floating pill.
6. **Snapshot Generation IDs + `0–1000` Normalized Coordinates + `batch_act` + `wait_for`.**

---

## Quick Start
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[ocr,voice,live]"

# Launch the Floating Pill
.\START_skydive_bar.cmd
```

## MCP Configuration (`~/.gemini/config/mcp_config.json`)
```json
{
  "mcpServers": {
    "win-desktop": {
      "command": "C:\\Users\\admin\\Documents\\win-desktop-mcp\\.venv\\Scripts\\win-desktop-mcp.exe",
      "args": []
    }
  }
}
```
