"""On-demand compressed JPEG screenshot capture (fallback for custom-drawn UIs)."""

from __future__ import annotations

import base64
import io
from pathlib import Path
from typing import Optional, Tuple

import mss
from PIL import Image


def capture_screenshot_jpeg(
    rect: Optional[Tuple[int, int, int, int]] = None,
    max_width: int = 1280,
    quality: int = 65,
    save_path: Optional[Path] = None,
) -> dict:
    """Capture the primary monitor or a specific window rect as a compact JPEG."""
    with mss.mss() as sct:
        if rect is not None:
            left, top, right, bottom = rect
            w = max(1, right - left)
            h = max(1, bottom - top)
            mon = {"left": left, "top": top, "width": w, "height": h}
            origin = (left, top)
        else:
            mon = sct.monitors[1]
            origin = (mon["left"], mon["top"])

        raw = sct.grab(mon)
        img = Image.frombytes("RGB", raw.size, raw.rgb)

    orig_w, orig_h = img.size
    scale = 1.0
    if max_width > 0 and orig_w > max_width:
        scale = max_width / float(orig_w)
        new_h = max(1, int(orig_h * scale))
        img = img.resize((max_width, new_h), Image.Resampling.LANCZOS)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=True)
    jpeg_bytes = buf.getvalue()

    if save_path is not None:
        save_path.parent.mkdir(parents=True, exist_ok=True)
        save_path.write_bytes(jpeg_bytes)

    return {
        "mime_type": "image/jpeg",
        "origin": list(origin),
        "orig_size": [orig_w, orig_h],
        "scaled_size": list(img.size),
        "scale": round(scale, 4),
        "bytes": len(jpeg_bytes),
        "base64": base64.b64encode(jpeg_bytes).decode("ascii"),
        "saved_path": str(save_path) if save_path else None,
    }
