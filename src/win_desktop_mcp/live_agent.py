"""Live Skydive Mode: Real-time bidirectional voice + 1 FPS screen via Gemini Live 1 (v1beta)."""

from __future__ import annotations

import asyncio
import base64
import os
import queue
import threading
from typing import Any, Callable, Optional

import hashlib
import numpy as np
import sounddevice as sd
from google import genai

from .capture import capture_screenshot_jpeg
from .engine import DesktopEngine
from .tool_schemas import INTERACTION_TOOLS, SYSTEM_INSTRUCTION, execute_tool

LIVE_MODEL = "gemini-live-1"
MIC_RATE = 16000
SPK_RATE = 24000
MIC_CHUNK = 1600  # 100 ms of 16 kHz mono PCM16


class LiveSkydiveSession:
    """Real-time voice + optional 1 FPS screen desktop agent over Live Interactions WebSocket."""

    def __init__(
        self,
        engine: DesktopEngine,
        api_key: Optional[str] = None,
        voice: str = "Fola",
        share_screen: bool = True,
        on_log: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.engine = engine
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY")
        self.voice = voice
        self.share_screen = share_screen
        self.on_log = on_log or (lambda _msg: None)
        self._stop_event = threading.Event()
        self._mic_muted = False
        self._thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._text_queue: "queue.Queue[str]" = queue.Queue()
        self._spk_queue: "queue.Queue[bytes]" = queue.Queue(maxsize=64)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY is not set.")
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_thread, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def set_screen_share(self, enabled: bool) -> None:
        self.share_screen = enabled
        self.on_log(f"[Live] Screen stream {'ON (1 FPS)' if enabled else 'OFF'}")

    def set_muted(self, muted: bool) -> None:
        self._mic_muted = muted
        self.on_log(f"[Live] Mic {'MUTED' if muted else 'LIVE'}")

    def send_text_barge_in(self, text: str) -> None:
        if text.strip():
            self._text_queue.put(text.strip())

    def _flush_speaker(self) -> None:
        while not self._spk_queue.empty():
            try:
                self._spk_queue.get_nowait()
            except queue.Empty:
                break

    def _run_thread(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._session_main())
        except Exception as exc:
            self.on_log(f"[Live error] {exc}")
        finally:
            self._loop.close()
            self.on_log("[Live] Session stopped.")

    async def _session_main(self) -> None:
        client = genai.Client(api_key=self.api_key, http_options={"api_version": "v1beta"})
        self.on_log(f"[Live] Connecting to {LIVE_MODEL} (voice={self.voice})...")

        interaction = client.interactions.create(
            model=LIVE_MODEL,
            store=False,
            system_instruction=SYSTEM_INSTRUCTION,
            tools=INTERACTION_TOOLS,
            generation_config={
                "thinking_level": "low",
                "speech_config": [{"voice": self.voice, "language": "en-US"}],
            },
            api_version="v1beta",
        )

        mic_q: asyncio.Queue[bytes] = asyncio.Queue(maxsize=32)
        loop = asyncio.get_running_loop()

        def _mic_cb(indata: np.ndarray, _frames: int, _time: Any, _status: Any) -> None:
            if self._mic_muted or self._stop_event.is_set():
                return
            pcm = (np.clip(indata[:, 0], -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()
            try:
                loop.call_soon_threadsafe(mic_q.put_nowait, pcm)
            except Exception:
                pass

        def _spk_cb(outdata: np.ndarray, frames: int, _time: Any, _status: Any) -> None:
            need = frames * 2
            buf = bytearray()
            while len(buf) < need:
                try:
                    chunk = self._spk_queue.get_nowait()
                    buf.extend(chunk)
                except queue.Empty:
                    break
            if len(buf) < need:
                buf.extend(b"\x00" * (need - len(buf)))
            elif len(buf) > need:
                leftover = bytes(buf[need:])
                buf = buf[:need]
                try:
                    self._spk_queue.put_nowait(leftover)
                except queue.Full:
                    pass
            arr = np.frombuffer(buf, dtype=np.int16).astype(np.float32) / 32768.0
            outdata[:, 0] = arr

        async with client.aio.interactions.connect(interaction.id, api_version="v1beta") as session:
            self.on_log("[Live] Connected! Speak anytime or type to barge in. Press F12 to halt actions.")

            async def _send_audio() -> None:
                while not self._stop_event.is_set():
                    try:
                        pcm = await asyncio.wait_for(mic_q.get(), timeout=0.2)
                        await session.send(
                            {
                                "event_type": "input.audio.append",
                                "data": base64.b64encode(pcm).decode("ascii"),
                            }
                        )
                    except asyncio.TimeoutError:
                        continue

            async def _send_screen_and_text() -> None:
                while not self._stop_event.is_set():
                    # Flush immediate text barge-in messages first
                    while not self._text_queue.empty():
                        txt = self._text_queue.get_nowait()
                        self.on_log(f"[You -> Live] {txt}")
                        await session.send(
                            {
                                "event_type": "input",
                                "content": [{"type": "text", "text": txt}],
                                "mode": "immediate",
                            }
                        )
                    # Stream 1 FPS low-size JPEG (<48 KiB) ONLY when screen changed (OpenSky ScreenStream pattern)
                    if self.share_screen:
                        shot = capture_screenshot_jpeg(max_width=960, quality=50)
                        digest = hashlib.blake2b(shot["base64"].encode("ascii"), digest_size=12).hexdigest()
                        if digest != getattr(self, "_last_frame_digest", None):
                            self._last_frame_digest = digest
                            await session.send(
                                {
                                    "event_type": "input.video.append",
                                    "data": shot["base64"],
                                    "mime_type": "image/jpeg",
                                }
                            )
                    await asyncio.sleep(1.0)

            async def _recv_events() -> None:
                async for event in session.receive():
                    if self._stop_event.is_set():
                        break
                    et = getattr(event, "event_type", None) or (event.get("event_type") if isinstance(event, dict) else "")
                    if et == "output.audio.append":
                        data = getattr(event, "data", None) or (event.get("data") if isinstance(event, dict) else None)
                        if data:
                            try:
                                self._spk_queue.put_nowait(base64.b64decode(data))
                            except queue.Full:
                                pass
                    elif et == "output.interrupted":
                        self._flush_speaker()
                    elif et == "output.transcript.delta":
                        txt = getattr(event, "text", None) or (event.get("text") if isinstance(event, dict) else "")
                        src = getattr(event, "source", None) or (event.get("source") if isinstance(event, dict) else "")
                        if txt:
                            self.on_log(f"[{src}] {txt}")
                    elif et == "function_call":
                        call_id = getattr(event, "call_id", None) or (event.get("call_id") if isinstance(event, dict) else "")
                        name = getattr(event, "name", None) or (event.get("name") if isinstance(event, dict) else "")
                        args = getattr(event, "arguments", None) or (event.get("arguments") if isinstance(event, dict) else {})
                        self.on_log(f"[Live tool] {name}({args})")
                        is_err = False
                        try:
                            self.engine.kill_switch.assert_safe()
                            res_text, _ = execute_tool(self.engine, name, args)
                        except Exception as exc:
                            is_err = True
                            res_text = str(exc)
                        await session.send(
                            {
                                "event_type": "function_result",
                                "call_id": call_id,
                                "name": name,
                                "is_error": is_err,
                                "result": res_text,
                            }
                        )

            with (
                sd.InputStream(samplerate=MIC_RATE, channels=1, dtype="float32", blocksize=MIC_CHUNK, callback=_mic_cb),
                sd.OutputStream(samplerate=SPK_RATE, channels=1, dtype="float32", blocksize=1200, callback=_spk_cb),
            ):
                tasks = [
                    asyncio.create_task(_send_audio()),
                    asyncio.create_task(_send_screen_and_text()),
                    asyncio.create_task(_recv_events()),
                ]
                while not self._stop_event.is_set() and not any(t.done() for t in tasks):
                    await asyncio.sleep(0.1)
                for t in tasks:
                    t.cancel()
            try:
                await session.complete()
            except Exception:
                pass
