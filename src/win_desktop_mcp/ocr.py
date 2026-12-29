"""Local offline Windows OCR (Windows.Media.Ocr via PyWinRT) — 0 image tokens for custom-drawn apps."""

from __future__ import annotations

import asyncio
import io
from typing import List, Optional, Tuple

import mss
from PIL import Image

from .uia_tree import UiElement

OCR_TIMEOUT_S = 8.0


def is_ocr_available() -> bool:
    try:
        from winrt.windows.media.ocr import OcrEngine  # noqa: F401

        return True
    except Exception:
        return False


async def _recognize_pil_async(img: Image.Image, language_tag: Optional[str] = None) -> list:
    from winrt.windows.globalization import Language
    from winrt.windows.graphics.imaging import BitmapDecoder
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream

    if language_tag:
        lang = Language(language_tag)
        if not OcrEngine.is_language_supported(lang):
            return []
        engine = OcrEngine.try_create_from_language(lang)
    else:
        engine = OcrEngine.try_create_from_user_profile_languages()
        if engine is None:
            langs = list(OcrEngine.available_recognizer_languages)
            if not langs:
                return []
            engine = OcrEngine.try_create_from_language(langs[0])

    if engine is None:
        return []

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    png_bytes = buf.getvalue()

    stream = InMemoryRandomAccessStream()
    writer = DataWriter(stream)
    writer.write_bytes(png_bytes)
    await writer.store_async()
    await writer.flush_async()
    writer.detach_stream()
    stream.seek(0)

    decoder = await BitmapDecoder.create_async(stream)
    bitmap = await decoder.get_software_bitmap_async()
    result = await asyncio.wait_for(engine.recognize_async(bitmap), timeout=OCR_TIMEOUT_S)

    lines_out = []
    for line in result.lines:
        txt = (line.text or "").strip()
        if not txt:
            continue
        words = list(line.words)
        if not words:
            continue
        x1 = min(int(w.bounding_rect.x) for w in words)
        y1 = min(int(w.bounding_rect.y) for w in words)
        x2 = max(int(w.bounding_rect.x + w.bounding_rect.width) for w in words)
        y2 = max(int(w.bounding_rect.y + w.bounding_rect.height) for w in words)
        lines_out.append((txt, x1, y1, x2, y2))
    return lines_out


def extract_window_ocr(
    rect: Tuple[int, int, int, int],
    start_id: int = 1,
    max_elements: int = 120,
    language_tag: Optional[str] = None,
) -> List[UiElement]:
    """Capture a window rectangle and run local Windows.Media.Ocr, returning clickable UiElements."""
    if not is_ocr_available():
        return []
    left, top, right, bottom = rect
    w = max(1, right - left)
    h = max(1, bottom - top)
    if w < 16 or h < 16:
        return []

    try:
        with mss.mss() as sct:
            raw = sct.grab({"left": left, "top": top, "width": w, "height": h})
            img = Image.frombytes("RGB", raw.size, raw.rgb)

        loop = asyncio.new_event_loop()
        try:
            lines = loop.run_until_complete(_recognize_pil_async(img, language_tag=language_tag))
        finally:
            loop.close()
    except Exception:
        return []

    elements: List[UiElement] = []
    eid = start_id
    for txt, x1, y1, x2, y2 in lines[:max_elements]:
        sx1, sy1 = left + x1, top + y1
        sx2, sy2 = left + x2, top + y2
        cx = int((sx1 + sx2) / 2)
        cy = int((sy1 + sy2) / 2)
        elements.append(
            UiElement(
                id=eid,
                control_type="OCRControl",
                name=txt,
                cx=cx,
                cy=cy,
                rect=(sx1, sy1, sx2, sy2),
                value="",
                enabled=True,
            )
        )
        eid += 1
    return elements
