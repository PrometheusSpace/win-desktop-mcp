"""Collapsible Floating Pill UI (v0.5.0) — live runtime toggles, Local Whisper STT, Eco & Gemini Live modes, self-learning memory, and attached WDA_EXCLUDEFROMCAPTURE gliding cursor."""

from __future__ import annotations

import ctypes
import os
import threading
import tkinter as tk
from tkinter import scrolledtext
from typing import Optional

from .eco_agent import EcoDesktopAgent
from .engine import DesktopEngine
from .live_agent import LiveSkydiveSession
from .local_stt import LocalVoiceTranscriber
from .overlay import WDA_EXCLUDEFROMCAPTURE

PILL_W, PILL_H = 356, 44
EXP_W, EXP_H = 660, 310


class FloatingPillApp:
    """Compact draggable floating pill (`356x44`) that expands on demand with live runtime switches."""

    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.title("win-desktop-mcp Pill")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.configure(bg="#0B132B")

        sw = self.root.winfo_screenwidth()
        self._x = max(20, sw - PILL_W - 28)
        self._y = 18
        self._expanded = False
        self.root.geometry(f"{PILL_W}x{PILL_H}+{self._x}+{self._y}")

        # Attach WDA_EXCLUDEFROMCAPTURE both to the Pill itself AND to the gliding Toplevel cursor!
        self.root.update_idletasks()
        try:
            pill_hwnd = int(self.root.wm_frame(), 16) or self.root.winfo_id()
            ctypes.windll.user32.SetWindowDisplayAffinity(pill_hwnd, WDA_EXCLUDEFROMCAPTURE)
        except Exception:
            pass

        self.engine = DesktopEngine(start_kill_switch=True, enable_overlay=True, tk_master=self.root)
        self.eco = EcoDesktopAgent(self.engine, on_log=self._log_threadsafe)
        self.live: Optional[LiveSkydiveSession] = None
        self.stt = LocalVoiceTranscriber(backend="auto", whisper_model_size="base", on_log=self._log_threadsafe)

        self._drag_ox = 0
        self._drag_oy = 0
        self._build_ui()

    def _build_ui(self) -> None:
        # Outer 1px cyan border frame
        self.border = tk.Frame(self.root, bg="#00B4D8", padx=1, pady=1)
        self.border.pack(fill="both", expand=True)
        self.inner = tk.Frame(self.border, bg="#0B132B")
        self.inner.pack(fill="both", expand=True)

        # ---- Top Pill Bar (always visible, 42px tall, draggable) ----
        self.pill_bar = tk.Frame(self.inner, bg="#0B132B", height=42)
        self.pill_bar.pack(fill="x", padx=6, pady=4)

        self.dot = tk.Label(self.pill_bar, text="●", fg="#00F5D4", bg="#0B132B", font=("Segoe UI", 11, "bold"))
        self.dot.pack(side="left", padx=(2, 4))

        self.status_lbl = tk.Label(
            self.pill_bar, text="Eco · Auto", fg="#E0FBFC", bg="#0B132B", font=("Segoe UI", 9, "bold"), cursor="fleur"
        )
        self.status_lbl.pack(side="left", padx=(0, 6))
        for w in (self.pill_bar, self.status_lbl, self.dot):
            w.bind("<ButtonPress-1>", self._start_drag)
            w.bind("<B1-Motion>", self._on_drag)

        self.close_btn = tk.Button(
            self.pill_bar, text="✕", bg="#1C2541", fg="#ADB5BD", font=("Segoe UI", 8, "bold"),
            relief="flat", width=2, command=self._on_close,
        )
        self.close_btn.pack(side="right", padx=2)

        self.expand_btn = tk.Button(
            self.pill_bar, text="▾", bg="#1C2541", fg="#00F5D4", font=("Segoe UI", 9, "bold"),
            relief="flat", width=2, command=self._toggle_expand,
        )
        self.expand_btn.pack(side="right", padx=2)

        self.stop_btn = tk.Button(
            self.pill_bar, text="STOP", bg="#D90429", fg="#FFFFFF", font=("Segoe UI", 8, "bold"),
            relief="flat", padx=6, command=self._trip_stop,
        )
        self.stop_btn.pack(side="right", padx=3)

        self.mic_btn = tk.Button(
            self.pill_bar, text="🎤 Talk", bg="#0077B6", fg="#FFFFFF", font=("Segoe UI", 8, "bold"),
            relief="flat", padx=7, command=self._toggle_mic,
        )
        self.mic_btn.pack(side="right", padx=3)

        self.mode_btn = tk.Button(
            self.pill_bar, text="Live: OFF", bg="#1C2541", fg="#90E0EF", font=("Segoe UI", 8, "bold"),
            relief="flat", padx=6, command=self._quick_toggle_live,
        )
        self.mode_btn.pack(side="right", padx=2)

        # ---- Expanded Drawer (hidden while collapsed) ----
        self.drawer = tk.Frame(self.inner, bg="#0B132B")

        # Row 1: Live Runtime Switches (changeable mid-run!)
        ctrl_row = tk.Frame(self.drawer, bg="#111D3A", pady=4, padx=6)
        ctrl_row.pack(fill="x", padx=6, pady=(2, 4))

        tk.Label(ctrl_row, text="Route:", bg="#111D3A", fg="#90E0EF", font=("Segoe UI", 8, "bold")).pack(side="left")
        self.route_var = tk.StringVar(value="auto")
        route_menu = tk.OptionMenu(ctrl_row, self.route_var, "auto", "background", "real", command=self._apply_live_settings)
        route_menu.config(bg="#1C2541", fg="#FFFFFF", highlightthickness=0, relief="flat", font=("Segoe UI", 8))
        route_menu.pack(side="left", padx=(2, 8))

        tk.Label(ctrl_row, text="STT:", bg="#111D3A", fg="#90E0EF", font=("Segoe UI", 8, "bold")).pack(side="left")
        self.stt_var = tk.StringVar(value="auto")
        stt_menu = tk.OptionMenu(ctrl_row, self.stt_var, "auto", "whisper", "windows_sapi", "gemini", command=self._apply_live_settings)
        stt_menu.config(bg="#1C2541", fg="#FFFFFF", highlightthickness=0, relief="flat", font=("Segoe UI", 8))
        stt_menu.pack(side="left", padx=(2, 8))

        self.ocr_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            ctrl_row, text="OCR", variable=self.ocr_var, bg="#111D3A", fg="#E0FBFC",
            selectcolor="#1C2541", activebackground="#111D3A", font=("Segoe UI", 8),
            command=self._apply_live_settings,
        ).pack(side="left", padx=3)

        self.cursor_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            ctrl_row, text="Cursor", variable=self.cursor_var, bg="#111D3A", fg="#E0FBFC",
            selectcolor="#1C2541", activebackground="#111D3A", font=("Segoe UI", 8),
            command=self._apply_live_settings,
        ).pack(side="left", padx=3)

        self.restore_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            ctrl_row, text="Keep Mouse", variable=self.restore_var, bg="#111D3A", fg="#E0FBFC",
            selectcolor="#1C2541", activebackground="#111D3A", font=("Segoe UI", 8),
            command=self._apply_live_settings,
        ).pack(side="left", padx=3)

        self.screen_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            ctrl_row, text="1FPS Live", variable=self.screen_var, bg="#111D3A", fg="#00F5D4",
            selectcolor="#1C2541", activebackground="#111D3A", font=("Segoe UI", 8),
            command=self._apply_live_settings,
        ).pack(side="left", padx=3)

        # Row 2: Command / Barge-in / Learn Note bar
        cmd_row = tk.Frame(self.drawer, bg="#0B132B")
        cmd_row.pack(fill="x", padx=6, pady=3)

        self.entry = tk.Entry(cmd_row, bg="#1C2541", fg="#FFFFFF", insertbackground="#00F5D4", font=("Segoe UI", 9))
        self.entry.pack(side="left", fill="x", expand=True, padx=(0, 6), ipady=4)
        self.entry.bind("<Return>", lambda _e: self._on_send())

        tk.Button(
            cmd_row, text="🧠 Learn", bg="#3A506B", fg="#FFFFFF", font=("Segoe UI", 8, "bold"),
            relief="flat", padx=8, pady=3, command=self._on_learn_note,
        ).pack(side="right", padx=(4, 0))

        tk.Button(
            cmd_row, text="Send", bg="#00B4D8", fg="#0B132B", font=("Segoe UI", 8, "bold"),
            relief="flat", padx=10, pady=3, command=self._on_send,
        ).pack(side="right")

        # Row 3: Live Console Log
        self.log_box = scrolledtext.ScrolledText(
            self.drawer, height=9, bg="#070D1F", fg="#CAF0F8", font=("Consolas", 8), wrap="word"
        )
        self.log_box.pack(fill="both", expand=True, padx=6, pady=(3, 6))

        key_ok = "SET" if os.environ.get("GEMINI_API_KEY") else "MISSING"
        self._log(
            f"v0.5.0 Ready | GEMINI_API_KEY={key_ok} | Local WinRT OCR + faster-whisper + Self-Learning Memory active.\n"
            "Tip: Change Route/STT/OCR/Cursor live anytime. Click '🎤 Talk' for local Whisper push-to-talk!"
        )

    def _start_drag(self, event: tk.Event) -> None:
        self._drag_ox = event.x_root - self.root.winfo_x()
        self._drag_oy = event.y_root - self.root.winfo_y()

    def _on_drag(self, event: tk.Event) -> None:
        self._x = event.x_root - self._drag_ox
        self._y = event.y_root - self._drag_oy
        self.root.geometry(f"+{self._x}+{self._y}")

    def _toggle_expand(self, force: Optional[bool] = None) -> None:
        self._expanded = (not self._expanded) if force is None else bool(force)
        sw = self.root.winfo_screenwidth()
        if self._expanded:
            self.drawer.pack(fill="both", expand=True)
            self.expand_btn.config(text="▴")
            nx = min(self._x, max(10, sw - EXP_W - 16))
            self.root.geometry(f"{EXP_W}x{EXP_H}+{nx}+{self._y}")
        else:
            self.drawer.pack_forget()
            self.expand_btn.config(text="▾")
            self.root.geometry(f"{PILL_W}x{PILL_H}+{self._x}+{self._y}")

    def _apply_live_settings(self, *_args: object) -> None:
        self.engine.configure(
            input_mode=self.route_var.get(),
            enable_ocr=self.ocr_var.get(),
            enable_overlay=self.cursor_var.get(),
            restore_cursor=self.restore_var.get(),
        )
        self.stt.backend = self.stt_var.get()
        if self.live:
            self.live.set_screen_share(self.screen_var.get())
        mode_tag = "Live" if self.live else "Eco"
        self.status_lbl.config(text=f"{mode_tag} · {self.engine.input_mode.title()}")

    def _quick_toggle_live(self) -> None:
        if self.live is None:
            try:
                self.engine.kill_switch.reset()
                self.live = LiveSkydiveSession(
                    self.engine, share_screen=self.screen_var.get(), on_log=self._log_threadsafe
                )
                self.live.start()
                self.mode_btn.config(text="Live: ON", bg="#06D6A0", fg="#0B132B")
                self.dot.config(fg="#06D6A0")
                self.status_lbl.config(text=f"Live · {self.engine.input_mode.title()}")
            except Exception as exc:
                self._toggle_expand(True)
                self._log(f"[Live error] {exc}")
        else:
            self.live.stop()
            self.live = None
            self.mode_btn.config(text="Live: OFF", bg="#1C2541", fg="#90E0EF")
            self.dot.config(fg="#00F5D4")
            self.status_lbl.config(text=f"Eco · {self.engine.input_mode.title()}")

    def _toggle_mic(self) -> None:
        if not self.stt.is_recording:
            try:
                self.stt.backend = self.stt_var.get()
                self.stt.start_recording()
                self.mic_btn.config(text="⏹ Send", bg="#EF476F")
                self.dot.config(fg="#EF476F")
            except Exception as exc:
                self._toggle_expand(True)
                self._log(f"[Mic error] {exc}")
        else:
            self.mic_btn.config(text="⏳ STT", bg="#FFB703")
            threading.Thread(target=self._finish_stt_bg, daemon=True).start()

    def _finish_stt_bg(self) -> None:
        text = self.stt.stop_and_transcribe()
        self.root.after(0, lambda: self._on_stt_done(text))

    def _on_stt_done(self, text: str) -> None:
        self.mic_btn.config(text="🎤 Talk", bg="#0077B6")
        self.dot.config(fg="#06D6A0" if self.live else "#00F5D4")
        if not text:
            return
        self._toggle_expand(True)
        self.entry.delete(0, "end")
        self.entry.insert(0, text)
        if os.environ.get("GEMINI_API_KEY"):
            self._on_send()

    def _on_learn_note(self) -> None:
        note = self.entry.get().strip()
        if not note:
            self._log("[Memory] Type a note in the box first (optionally 'AppName: note'), then click Learn.")
            return
        self.entry.delete(0, "end")
        if ":" in note:
            app_part, body = note.split(":", 1)
            res = self.engine.memory.add_note(app_part, body)
        else:
            res = self.engine.memory.add_note("global", note)
        self._log(f"[Memory learned] {res}")

    def _trip_stop(self) -> None:
        self.engine.kill_switch._tripped.set()
        if self.engine.overlay:
            self.engine.overlay.set_paused(True)
        if self.live:
            self.live.stop()
            self.live = None
            self.mode_btn.config(text="Live: OFF", bg="#1C2541", fg="#90E0EF")
        self.dot.config(fg="#D90429")
        self.status_lbl.config(text="PAUSED (F12)")
        self._log("[STOP] Kill switch tripped! Actions halted.")

    def _on_send(self) -> None:
        prompt = self.entry.get().strip()
        if not prompt:
            return
        self.entry.delete(0, "end")
        self.engine.kill_switch.reset()
        if self.engine.overlay:
            self.engine.overlay.set_paused(False)
        self.dot.config(fg="#06D6A0" if self.live else "#00F5D4")

        if self.live:
            self.live.send_text_barge_in(prompt)
            return

        self._log(f"[You] {prompt}")
        threading.Thread(target=self._run_eco_bg, args=(prompt,), daemon=True).start()

    def _run_eco_bg(self, prompt: str) -> None:
        try:
            self.eco.run_task(prompt)
        except Exception as exc:
            self._log_threadsafe(f"[Eco error] {exc}")

    def _log(self, msg: str) -> None:
        self.log_box.insert("end", msg + "\n")
        self.log_box.see("end")

    def _log_threadsafe(self, msg: str) -> None:
        self.root.after(0, self._log, msg)

    def _on_close(self) -> None:
        if self.live:
            self.live.stop()
        if self.engine.overlay:
            self.engine.overlay.stop()
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


# Keep backward-compatible alias
FloatingSkydiveApp = FloatingPillApp


def main() -> None:
    FloatingPillApp().run()


if __name__ == "__main__":
    main()
