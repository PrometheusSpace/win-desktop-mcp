# win-desktop-mcp (v0.2.0)

Token-efficient, low-latency **hybrid Windows desktop controller** built as both a **standard MCP server** (for Gemini/Antigravity, Claude, Codex, and any MCP client) and a **1-line CLI** (for Kimi, shell scripts, and Windows Sandbox).

## Features (v0.2.0)
1. **Windows UI Automation (UIA) text tree first:** Extracts interactive controls as compact numbered lines (`[1] Button "Save" (880,720)`). Costs ~200–600 tokens per step with ~150–350 ms latency and **zero tokens while idle**.
2. **Set-of-Mark (SoM) + Automatic Compressed JPEG Fallback:** Draws crisp numbered bounding boxes (`[1]..[N]`) onto compressed JPEG screenshots (inspired by Microsoft UFO / Windows-MCP), and automatically falls back to a JPEG whenever a custom-drawn app returns `< fallback_threshold` UIA elements.
3. **Skydive-Style Live Click-Through HUD Overlay:** Transparent always-on-top Win32 overlay (`WS_EX_TRANSPARENT | WS_EX_NOACTIVATE`) that flashes a glowing target ring + bounding highlight + floating top-right status pill (`win-desktop | Action | F12 Stop`) without stealing focus. *(Disable via `WIN_DESKTOP_OVERLAY=0`.)*
4. **Pure-ctypes Win32 `SendInput` + Fast Clipboard Typing + Drag-and-Drop:** Instant mouse/keyboard control with Per-Monitor DPI Awareness V2, fast Unicode clipboard paste (`Ctrl+V`) for long strings, smooth `drag`, and a **global `F12` emergency kill switch**.

## Quick Install
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
```

## MCP Server Configuration
Add to any MCP client (`~/.gemini/config/mcp_config.json`, Claude Desktop, Cursor, Antigravity, etc.):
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

### Exposed MCP Tools
- `list_windows()` — visible top-level windows with `hwnd`, `pid`, `title`, `rect`
- `focus_window(title_contains?, hwnd?)` — restore and focus a window
- `inspect_ui(title_contains?, hwnd?, max_depth=8, max_elements=120, fallback_threshold=4)` — UIA text tree + automatic JPEG fallback
- `screenshot(title_contains?, hwnd?, full_screen=false, annotate=true, max_width=1280, quality=65)` — on-demand compressed JPEG with Set-of-Mark numbered boxes
- `act(action, element_id?, x?, y?, x2?, y2?, text?, keys?, delta?, button?, use_clipboard=true)` — `click`, `double_click`, `right_click`, `drag`, `move`, `scroll`, `type`, `hotkey`
- `reset_kill_switch()` — reset after pressing `F12`

## CLI Usage (for Kimi / Shell / Sandbox)
```powershell
# List visible windows
win-desktop list

# Inspect active window (UIA text tree, auto JPEG fallback if custom-drawn)
win-desktop inspect --save-screenshot fallback.jpg

# Capture Set-of-Mark annotated screenshot of a window
win-desktop screenshot --title "Program Manager" --annotate --out som.jpg

# Click / drag / fast type / hotkey
win-desktop act click --x 500 --y 300
win-desktop act drag --x 100 --y 100 --x2 400 --y2 300
win-desktop act type --text "Fast Unicode clipboard paste!"
win-desktop act hotkey --keys "ctrl+s"
```
