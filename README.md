# win-desktop-mcp

Token-efficient, low-latency **hybrid Windows desktop controller** built as both a **standard MCP server** (for Gemini/Antigravity, Claude, Codex, and any MCP client) and a **1-line CLI** (for Kimi, shell scripts, and Windows Sandbox).

## Why Hybrid (UIA-First + Screenshot Fallback)?
1. **Windows UI Automation (UIA) text tree first:** Extracts interactive controls as compact numbered lines (`[1] Button "Save" (880,720)`). Costs ~200–600 tokens per step with ~150 ms latency and **zero tokens while idle**.
2. **Automatic compressed JPEG fallback:** If an app is custom-drawn (e.g. canvas, games, legacy Win32/OpenGL, or a VM window) and returns fewer than `fallback_threshold` UIA elements, it automatically captures a resized, compressed JPEG screenshot.
3. **Pure-ctypes Win32 `SendInput`:** Instant mouse/keyboard control with Per-Monitor DPI Awareness V2 and a **global `F12` emergency kill switch**.

## Quick Install
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
```

## MCP Server Configuration
Add to any MCP client (`mcp_config.json`, Claude Desktop, Cursor, Antigravity, etc.):
```json
{
  "mcpServers": {
    "win-desktop": {
      "command": "C:\\Users\\admin\\.gemini\\antigravity\\scratch\\win-desktop-mcp\\.venv\\Scripts\\win-desktop-mcp.exe"
    }
  }
}
```

### Exposed MCP Tools
- `list_windows()` — visible top-level windows with `hwnd`, `pid`, `title`, `rect`
- `focus_window(title_contains?, hwnd?)` — restore and focus a window
- `inspect_ui(title_contains?, hwnd?, max_depth=8, max_elements=120, fallback_threshold=4)` — UIA text tree + automatic JPEG fallback
- `screenshot(title_contains?, hwnd?, full_screen=false, max_width=1280, quality=65)` — on-demand compressed JPEG
- `act(action, element_id?, x?, y?, text?, keys?, delta?, button?)` — `click`, `double_click`, `right_click`, `move`, `scroll`, `type`, `hotkey`
- `reset_kill_switch()` — reset after pressing `F12`

## CLI Usage (for Kimi / Shell / Sandbox)
```powershell
# List visible windows
win-desktop list

# Inspect active window (UIA text tree, auto JPEG fallback if custom-drawn)
win-desktop inspect --save-screenshot fallback.jpg

# Inspect a specific window by title
win-desktop inspect --title "Notepad"

# On-demand compressed screenshot
win-desktop screenshot --full-screen --out screen.jpg

# Click / type / hotkey
win-desktop act click --x 500 --y 300
win-desktop act type --text "Hello world"
win-desktop act hotkey --keys "ctrl+s"
```
