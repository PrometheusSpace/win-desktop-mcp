"""Self-learning local memory: auto-learns per-app UI/input behavior, user notes, and reusable 0-token workflows."""

from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

DEFAULT_MEMORY_DIR = Path(os.environ.get("USERPROFILE", str(Path.home()))) / ".win-desktop-mcp"
DEFAULT_MEMORY_PATH = DEFAULT_MEMORY_DIR / "learned_memory.json"


def normalize_app_key(title: str) -> str:
    """Normalize a window title into a stable app key (e.g. 'Document1 - Word' -> 'word')."""
    if not title:
        return "unknown"
    t = title.strip().lower()
    # Keep trailing app name after ' - ' or ' — ' when present
    parts = re.split(r"\s+[-—|]\s+", t)
    candidate = parts[-1] if len(parts) > 1 else parts[0]
    candidate = re.sub(r":\d+$", "", candidate).strip()
    return candidate[:64] or "unknown"


class SelfLearningMemory:
    """Thread-safe, cross-process persistent learning store for desktop agents."""

    def __init__(self, path: Path = DEFAULT_MEMORY_PATH) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()
        self._ensure_initialized()

    def _default_data(self) -> Dict[str, Any]:
        return {
            "schema_version": 1,
            "app_profiles": {},
            "app_notes": {},
            "workflows": {},
        }

    def _ensure_initialized(self) -> None:
        if not self.path.exists():
            self._save(self._default_data())

    def _load(self) -> Dict[str, Any]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for k, v in self._default_data().items():
                    raw.setdefault(k, v)
                return raw
        except Exception:
            pass
        return self._default_data()

    def _save(self, data: Dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    def record_observation(self, window_title: str, mode: str, uia_count: int, ocr_count: int) -> None:
        """Auto-learn whether an app exposes rich UIA or needs immediate local OCR / JPEG."""
        key = normalize_app_key(window_title)
        with self._lock:
            data = self._load()
            prof = data["app_profiles"].setdefault(
                key,
                {
                    "sample_title": window_title[:80],
                    "observations": 0,
                    "uia_hits": 0,
                    "ocr_hits": 0,
                    "preferred_perception": mode,
                    "route_success": {},
                    "updated_at": 0.0,
                },
            )
            prof["observations"] = int(prof.get("observations", 0)) + 1
            if uia_count >= 4:
                prof["uia_hits"] = int(prof.get("uia_hits", 0)) + 1
            if ocr_count > 0:
                prof["ocr_hits"] = int(prof.get("ocr_hits", 0)) + 1
            if prof["uia_hits"] == 0 and prof["observations"] >= 2:
                prof["preferred_perception"] = "ocr_text" if prof["ocr_hits"] > 0 else "screenshot_fallback"
            elif prof["uia_hits"] > 0:
                prof["preferred_perception"] = "uia_text"
            prof["updated_at"] = round(time.time(), 2)
            self._save(data)

    def record_route_outcome(self, window_title: str, route_used: str) -> None:
        """Auto-learn which input route ('uia', 'message', 'real') succeeds per app."""
        if not window_title or not route_used:
            return
        key = normalize_app_key(window_title)
        with self._lock:
            data = self._load()
            prof = data["app_profiles"].setdefault(
                key,
                {
                    "sample_title": window_title[:80],
                    "observations": 0,
                    "uia_hits": 0,
                    "ocr_hits": 0,
                    "preferred_perception": "uia_text",
                    "route_success": {},
                    "updated_at": 0.0,
                },
            )
            rs = prof.setdefault("route_success", {})
            rs[route_used] = int(rs.get(route_used, 0)) + 1
            prof["updated_at"] = round(time.time(), 2)
            self._save(data)

    def add_note(self, app_or_title: str, note: str) -> Dict[str, Any]:
        """Store a learned lesson or quirk for an app (or 'global')."""
        key = "global" if app_or_title.strip().lower() == "global" else normalize_app_key(app_or_title)
        clean_note = note.strip()
        if not clean_note:
            return {"ok": False, "error": "Empty note"}
        with self._lock:
            data = self._load()
            notes: List[str] = data["app_notes"].setdefault(key, [])
            if clean_note not in notes:
                notes.append(clean_note)
                if len(notes) > 25:
                    del notes[0]
            self._save(data)
        return {"ok": True, "app_key": key, "total_notes": len(notes)}

    def save_workflow(self, name: str, steps: List[Dict[str, Any]], description: str = "") -> Dict[str, Any]:
        """Save a multi-step batch sequence so it can be replayed in 0 LLM tokens."""
        wkey = name.strip().lower().replace(" ", "_")[:64]
        if not wkey or not steps:
            return {"ok": False, "error": "Workflow requires name and non-empty steps"}
        with self._lock:
            data = self._load()
            data["workflows"][wkey] = {
                "name": wkey,
                "description": description[:200],
                "steps": steps,
                "runs": data["workflows"].get(wkey, {}).get("runs", 0),
                "updated_at": round(time.time(), 2),
            }
            self._save(data)
        return {"ok": True, "workflow": wkey, "step_count": len(steps)}

    def get_workflow(self, name: str) -> Optional[Dict[str, Any]]:
        wkey = name.strip().lower().replace(" ", "_")[:64]
        data = self._load()
        wf = data["workflows"].get(wkey)
        if wf:
            with self._lock:
                d2 = self._load()
                if wkey in d2["workflows"]:
                    d2["workflows"][wkey]["runs"] = int(d2["workflows"][wkey].get("runs", 0)) + 1
                    self._save(d2)
        return wf

    def get_context_hint(self, window_title: Optional[str] = None) -> str:
        """Build a compact learned-memory hint string (<150 tokens) for LLM prompts."""
        data = self._load()
        lines: List[str] = []
        g_notes = data["app_notes"].get("global") or []
        for n in g_notes[-4:]:
            lines.append(f"- [Global] {n}")
        if window_title:
            key = normalize_app_key(window_title)
            prof = data["app_profiles"].get(key)
            if prof:
                lines.append(
                    f"- [App '{key}'] learned perception={prof.get('preferred_perception')}, "
                    f"routes={prof.get('route_success', {})}"
                )
            for n in (data["app_notes"].get(key) or [])[-5:]:
                lines.append(f"- [App '{key}' note] {n}")
        wfs = list(data["workflows"].keys())
        if wfs:
            lines.append(f"- [Saved 0-token workflows] {', '.join(wfs[:12])}")
        return "\n".join(lines)

    def dump(self, app_or_title: Optional[str] = None) -> Dict[str, Any]:
        data = self._load()
        if not app_or_title:
            return data
        key = normalize_app_key(app_or_title)
        return {
            "app_key": key,
            "profile": data["app_profiles"].get(key),
            "notes": data["app_notes"].get(key, []),
            "workflows": data["workflows"],
        }
