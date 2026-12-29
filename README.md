# win-desktop-mcp (v0.3.0)

Token-efficient, low-latency **hybrid Windows desktop controller** built as:
1. **Standard MCP Server (`win-desktop-mcp`)** — plug into Antigravity/Gemini, Claude, Codex, Cursor, or any MCP client.
2. **1-Line CLI (`win-desktop`)** — for Kimi, shell scripts, and Windows Sandbox.
3. **Floating Gemini Skydive App (`win-desktop-app`)** — standalone always-on-top bar with **Eco Mode (`gemini-helium`, lowest tokens)** and **Live Skydive Mode (`gemini-live-1`, real-time voice + 1 FPS screen + text barge-in)**.

## Core Highlights
- **Windows UI Automation (UIA) text tree first:** Compact numbered elements (`[1] Button "Save" (880,720)`), ~150–350 ms latency, **zero tokens while idle**.
- **Set-of-Mark (SoM) + Automatic Compressed JPEG Fallback:** Draws numbered boxes `[1]..[N]` on screenshots and auto-falls back to JPEG whenever an app is custom-drawn.
- **Skydive-Style Live Click-Through HUD Overlay:** Transparent always-on-top Win32 overlay (`WS_EX_TRANSPARENT | WS_EX_NOACTIVATE`) showing a glowing cyan target ring + bounding highlight + floating top-right status pill (`F12 Stop`) without stealing focus.
- **Pure-ctypes Win32 `SendInput` + Fast Clipboard Typing + Drag-and-Drop + Global `F12` Kill Switch.**

## Quick Install
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[live]"
```

## Run the Floating Gemini Skydive Bar (`v0.3.0`)
```powershell
$env:GEMINI_API_KEY = "your-api-key"
.\.venv\Scripts\win-desktop-app.exe
```
- **Eco Mode (default):** Uses `gemini-helium` + UIA text-first (10×–50× lower token cost).
- **Live Skydive Mode:** Uses `gemini-live-1` (`v1beta` Live Interactions WebSocket) for real-time 16 kHz mic / 24 kHz voice + optional 1 FPS screen streaming + instant text barge-in.

## MCP Server Configuration
Add to `~/.gemini/config/mcp_config.json` (Antigravity) or any MCP client:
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
