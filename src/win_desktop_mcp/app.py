"""Floating Skydive-style Windows desktop bar with Eco Mode (gemini-helium) + Live Mode (gemini-live-1)."""

from __future__ import annotations

import os
import threading
import tkinter as tk
from tkinter import scrolledtext
from typing import Optional

from .eco_agent import EcoDesktopAgent
from .engine import DesktopEngine
from .live_agent import LiveSkydiveSession


class FloatingSkydiveApp:
    def __init__(self) -> None:
        # Note: tkinter only allows one Tk() root per process; disable separate Tk overlay thread here.
        self.engine = DesktopEngine(start_kill_switch=True, enable_overlay=False)
        self.eco = EcoDesktopAgent(self.engine, on_log=self._log_threadsafe)
        self.live: Optional[LiveSkydiveSession] = None

        self.root = tk.Tk()
        self.root.title("win-desktop-mcp | Gemini Skydive Bar")
        self.root.attributes("-topmost", True)
        self.root.configure(bg="#0D1B2A")
        self.root.geometry("680x260+40+40")

        top = tk.Frame(self.root, bg="#0D1B2A")
        top.pack(fill="x", padx=10, pady=8)

        self.mode_var = tk.StringVar(value="eco")
        tk.Radiobutton(
            top, text="Eco Mode (gemini-helium)", variable=self.mode_var, value="eco",
            bg="#0D1B2A", fg="#E0F7FF", selectcolor="#1B263B", activebackground="#0D1B2A",
            command=self._on_mode_change,
        ).pack(side="left", padx=4)
        tk.Radiobutton(
            top, text="Live Skydive (gemini-live-1)", variable=self.mode_var, value="live",
            bg="#0D1B2A", fg="#00FFAA", selectcolor="#1B263B", activebackground="#0D1B2A",
            command=self._on_mode_change,
        ).pack(side="left", padx=8)

        self.screen_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            top, text="1 FPS Screen", variable=self.screen_var,
            bg="#0D1B2A", fg="#E0F7FF", selectcolor="#1B263B", activebackground="#0D1B2A",
            command=self._on_screen_toggle,
        ).pack(side="left", padx=6)

        tk.Button(
            top, text="F12 STOP", bg="#C1121F", fg="#FFFFFF", font=("Segoe UI", 9, "bold"),
            command=self._trip_stop, relief="flat", padx=10,
        ).pack(side="right")

        mid = tk.Frame(self.root, bg="#0D1B2A")
        mid.pack(fill="x", padx=10, pady=4)

        self.entry = tk.Entry(mid, bg="#1B263B", fg="#FFFFFF", insertbackground="#00D4FF", font=("Segoe UI", 10))
        self.entry.pack(side="left", fill="x", expand=True, padx=(0, 8), ipady=4)
        self.entry.bind("<Return>", lambda _e: self._on_send())

        tk.Button(
            mid, text="Run / Send", bg="#0096C7", fg="#FFFFFF", font=("Segoe UI", 9, "bold"),
            command=self._on_send, relief="flat", padx=12, pady=4,
        ).pack(side="right")

        self.log_box = scrolledtext.ScrolledText(
            self.root, height=9, bg="#09131F", fg="#D8F3DC", font=("Consolas", 9), wrap="word"
        )
        self.log_box.pack(fill="both", expand=True, padx=10, pady=(4, 10))

        key_status = "SET" if os.environ.get("GEMINI_API_KEY") else "MISSING (set GEMINI_API_KEY)"
        self._log(f"Ready! GEMINI_API_KEY: {key_status}. Eco Mode uses UIA text-first (lowest tokens).")
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _log(self, msg: str) -> None:
        self.log_box.insert("end", msg + "\n")
        self.log_box.see("end")

    def _log_threadsafe(self, msg: str) -> None:
        self.root.after(0, self._log, msg)

    def _on_screen_toggle(self) -> None:
        if self.live:
            self.live.set_screen_share(self.screen_var.get())

    def _on_mode_change(self) -> None:
        if self.mode_var.get() == "live":
            try:
                self.engine.kill_switch.reset()
                self.live = LiveSkydiveSession(
                    self.engine, share_screen=self.screen_var.get(), on_log=self._log_threadsafe
                )
                self.live.start()
            except Exception as exc:
                self._log(f"[Error] {exc}")
                self.mode_var.set("eco")
        else:
            if self.live:
                self.live.stop()
                self.live = None

    def _trip_stop(self) -> None:
        self.engine.kill_switch._tripped.set()
        if self.live:
            self.live.stop()
            self.live = None
            self.mode_var.set("eco")
        self._log("[STOP] Kill switch tripped! Actions halted.")

    def _on_send(self) -> None:
        prompt = self.entry.get().strip()
        if not prompt:
            return
        self.entry.delete(0, "end")
        self.engine.kill_switch.reset()

        if self.mode_var.get() == "live" and self.live:
            self.live.send_text_barge_in(prompt)
            return

        self._log(f"[You] {prompt}")
        threading.Thread(target=self._run_eco_bg, args=(prompt,), daemon=True).start()

    def _run_eco_bg(self, prompt: str) -> None:
        try:
            self.eco.run_task(prompt)
        except Exception as exc:
            self._log_threadsafe(f"[Eco error] {exc}")

    def _on_close(self) -> None:
        if self.live:
            self.live.stop()
        if self.engine.overlay:
            self.engine.overlay.stop()
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def main() -> None:
    FloatingSkydiveApp().run()


if __name__ == "__main__":
    main()
