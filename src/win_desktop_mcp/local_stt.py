"""Local Speech-to-Text (offline faster-whisper + Windows Speech fallback + optional Gemini Transcribe 1)."""

from __future__ import annotations

import io
import os
import subprocess
import tempfile
import threading
import wave
from pathlib import Path
from typing import Callable, List, Optional

import numpy as np
import sounddevice as sd

SAMPLE_RATE = 16000


def _pcm16_to_wav_bytes(pcm16: bytes, rate: int = SAMPLE_RATE) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm16)
    return buf.getvalue()


class LocalVoiceTranscriber:
    """Push-to-talk audio recorder + local Whisper / Windows SAPI / Gemini Transcribe 1 STT."""

    def __init__(
        self,
        backend: str = "auto",
        whisper_model_size: str = "base",
        on_log: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.backend = backend  # "auto" | "whisper" | "windows_sapi" | "gemini"
        self.whisper_model_size = whisper_model_size
        self.on_log = on_log or (lambda _m: None)
        self._whisper_model = None
        self._whisper_failed = False
        self._recording = False
        self._frames: List[bytes] = []
        self._stream: Optional[sd.InputStream] = None
        self._lock = threading.Lock()

    @property
    def is_recording(self) -> bool:
        return self._recording

    def start_recording(self) -> None:
        with self._lock:
            if self._recording:
                return
            self._frames = []
            self._recording = True

            def _cb(indata: np.ndarray, _frames_n: int, _time_info: object, _status: object) -> None:
                if not self._recording:
                    return
                pcm = (np.clip(indata[:, 0], -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()
                self._frames.append(pcm)

            self._stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                blocksize=1600,
                callback=_cb,
            )
            self._stream.start()
            self.on_log("[Voice] Recording mic... click Mic again to transcribe.")

    def stop_and_transcribe(self) -> str:
        with self._lock:
            if not self._recording:
                return ""
            self._recording = False
            if self._stream is not None:
                try:
                    self._stream.stop()
                    self._stream.close()
                except Exception:
                    pass
                self._stream = None
            pcm16 = b"".join(self._frames)
            self._frames = []

        if len(pcm16) < SAMPLE_RATE:  # < 0.5s of 16-bit mono
            self.on_log("[Voice] Clip too short (<0.5s).")
            return ""

        wav_bytes = _pcm16_to_wav_bytes(pcm16)
        return self.transcribe_wav_bytes(wav_bytes)

    def _load_whisper(self):
        if self._whisper_model is not None:
            return self._whisper_model
        if self._whisper_failed:
            return None
        try:
            from faster_whisper import WhisperModel

            self.on_log(f"[Voice] Loading local faster-whisper ({self.whisper_model_size}, int8 CPU)...")
            self._whisper_model = WhisperModel(self.whisper_model_size, device="cpu", compute_type="int8")
            return self._whisper_model
        except Exception as exc:
            self._whisper_failed = True
            self.on_log(f"[Voice] faster-whisper unavailable ({exc}); falling back.")
            return None

    def transcribe_wav_bytes(self, wav_bytes: bytes) -> str:
        mode = self.backend.lower()

        if mode in ("auto", "whisper"):
            model = self._load_whisper()
            if model is not None:
                try:
                    segments, _info = model.transcribe(io.BytesIO(wav_bytes), beam_size=2, vad_filter=True)
                    text = " ".join(seg.text.strip() for seg in segments).strip()
                    self.on_log(f"[Whisper local] {text}")
                    return text
                except Exception as exc:
                    self.on_log(f"[Whisper error] {exc}")
                    if mode == "whisper":
                        return ""

        if mode in ("auto", "windows_sapi"):
            txt = self._transcribe_windows_sapi(wav_bytes)
            if txt or mode == "windows_sapi":
                if txt:
                    self.on_log(f"[Windows Offline STT] {txt}")
                return txt

        if mode in ("auto", "gemini"):
            return self._transcribe_gemini(wav_bytes)

        return ""

    def _transcribe_windows_sapi(self, wav_bytes: bytes) -> str:
        """100% offline, signed built-in Windows System.Speech WAV recognizer fallback."""
        with tempfile.TemporaryDirectory() as td:
            wav_path = Path(td) / "clip.wav"
            wav_path.write_bytes(wav_bytes)
            ps_cmd = (
                "Add-Type -AssemblyName System.Speech; "
                "$r = New-Object System.Speech.Recognition.SpeechRecognitionEngine; "
                "$r.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar)); "
                f"$r.SetInputToWaveFile('{wav_path}'); "
                "$res = $r.Recognize(); "
                "if ($res) { Write-Output $res.Text }"
            )
            try:
                out = subprocess.run(
                    ["powershell.exe", "-NoProfile", "-Command", ps_cmd],
                    capture_output=True,
                    text=True,
                    timeout=12,
                )
                return (out.stdout or "").strip()
            except Exception:
                return ""

    def _transcribe_gemini(self, wav_bytes: bytes) -> str:
        """Cloud fallback using current upstream `gemini-transcribe-1` (v1beta)."""
        import base64

        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            return ""
        try:
            from google import genai

            client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
            b64 = base64.b64encode(wav_bytes).decode("ascii")
            inter = client.interactions.create(
                model="gemini-transcribe-1",
                input=[
                    {"type": "audio", "data": b64, "mime_type": "audio/wav"},
                    {"type": "text", "text": "Transcribe this speech accurately."},
                ],
                api_version="v1beta",
            )
            txt = (getattr(inter, "output_text", None) or "").strip()
            if txt:
                self.on_log(f"[Gemini Transcribe 1] {txt}")
            return txt
        except Exception as exc:
            self.on_log(f"[Gemini STT error] {exc}")
            return ""
