"""On-demand compressed JPEG screenshot capture + Set-of-Mark (SoM) bounding-box overlays."""

from __future__ import annotations

import base64
import io
from pathlib import Path
from typing import Iterable, Optional, Tuple

import mss
from PIL import Image, ImageDraw, ImageFont


def capture_screenshot_jpeg(
    rect: Optional[Tuple[int, int, int, int]] = None,
    max_width: int = 1280,
    quality: int = 65,
    save_path: Optional[Path] = None,
    som_elements: Optional[Iterable[dict]] = None,
) -> dict:
    """Capture the primary monitor or a target window rect as a compact JPEG.

    If `som_elements` (list of UiElement dicts with `id` and `rect`) is passed,
    draws Set-of-Mark numbered bounding boxes directly onto the image so vision
    models can reference elements by integer ID instead of guessing coordinates.
    """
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

    annotated_count = 0
    if som_elements:
        draw = ImageDraw.Draw(img)
        font = ImageFont.load_default()
        ox, oy = origin
        img_w, img_h = img.size
        for el in som_elements:
            r = el.get("rect")
            eid = el.get("id")
            if not r or eid is None:
                continue
            x1 = int((r[0] - ox) * scale)
            y1 = int((r[1] - oy) * scale)
            x2 = int((r[2] - ox) * scale)
            y2 = int((r[3] - oy) * scale)
            if x2 <= 0 or y2 <= 0 or x1 >= img_w or y1 >= img_h:
                continue
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(img_w - 1, x2), min(img_h - 1, y2)
            if x2 - x1 < 4 or y2 - y1 < 4:
                continue
            draw.rectangle([x1, y1, x2, y2], outline=(0, 210, 255), width=2)
            tag = str(eid)
            tw = 7 * len(tag) + 6
            th = 13
            ty1 = max(0, y1 - th)
            draw.rectangle([x1, ty1, min(img_w - 1, x1 + tw), ty1 + th], fill=(0, 140, 220))
            draw.text((x1 + 3, ty1 + 1), tag, fill=(255, 255, 255), font=font)
            annotated_count += 1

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
        "som_boxes": annotated_count,
        "base64": base64.b64encode(jpeg_bytes).decode("ascii"),
        "saved_path": str(save_path) if save_path else None,
    }
