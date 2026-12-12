"""Tiny tween engine for tkinter — one after() loop per animation key."""

from __future__ import annotations

import time
import tkinter as tk
from typing import Callable


def ease_out_cubic(t: float) -> float:
    return 1.0 - (1.0 - t) ** 3


def ease_in_out(t: float) -> float:
    return 3 * t * t - 2 * t * t * t


def ease_out_back(t: float, overshoot: float = 1.7) -> float:
    c = overshoot + 1.0
    return 1.0 + c * (t - 1.0) ** 3 + overshoot * (t - 1.0) ** 2


def ease_out_quad(t: float) -> float:
    return 1.0 - (1.0 - t) * (1.0 - t)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _hex_to_rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def rgb_to_hex(r: float, g: float, b: float) -> str:
    return f"#{int(max(0, min(255, r))):02x}{int(max(0, min(255, g))):02x}{int(max(0, min(255, b))):02x}"


def lerp_color(c1: str, c2: str, t: float) -> str:
    t = max(0.0, min(1.0, t))
    r1, g1, b1 = _hex_to_rgb(c1)
    r2, g2, b2 = _hex_to_rgb(c2)
    return rgb_to_hex(lerp(r1, r2, t), lerp(g1, g2, t), lerp(b1, b2, t))


def lighten(color: str, amount: float) -> str:
    return lerp_color(color, "#ffffff", amount)


def darken(color: str, amount: float) -> str:
    return lerp_color(color, "#000000", amount)


class Animator:
    """Drives short UI animations on the tk event loop.

    Each call to tween() owns a key; starting a new tween on the same key
    cancels the old one, so hover spam can't stack jobs. loop() runs an
    endless animation until its callback returns False.
    """

    FRAME_MS = 16

    def __init__(self, root: tk.Misc):
        self._root = root
        self._jobs: dict[str, dict] = {}
        self._loops: dict[str, dict] = {}

    # -- public ------------------------------------------------------------
    def tween(
        self,
        key: str,
        duration_ms: int,
        on_frame: Callable[[float], None],
        on_done: Callable[[], None] | None = None,
        ease: Callable[[float], float] = ease_out_cubic,
    ) -> None:
        self.cancel(key)
        self._jobs[key] = {
            "start": time.perf_counter(),
            "duration": max(1, duration_ms) / 1000.0,
            "ease": ease,
            "frame": on_frame,
            "done": on_done,
        }
        self._rearm(self.FRAME_MS, lambda: self._tick(key))

    def tween_color(
        self,
        key: str,
        c1: str,
        c2: str,
        duration_ms: int,
        setter: Callable[[str], None],
        on_done: Callable[[], None] | None = None,
        ease: Callable[[float], float] = ease_out_cubic,
    ) -> None:
        self.tween(key, duration_ms, lambda t: setter(lerp_color(c1, c2, t)), on_done, ease)

    def loop(self, key: str, on_frame: Callable[[float], bool | None], interval_ms: int = 16) -> None:
        """Run on_frame(elapsed_seconds) forever; return False to stop."""
        self._loops[key] = {
            "start": time.perf_counter(),
            "frame": on_frame,
            "interval": max(8, interval_ms),
        }
        self._rearm(interval_ms, lambda: self._loop_tick(key))

    def stop_loop(self, key: str) -> None:
        self._loops.pop(key, None)

    def cancel(self, key: str) -> None:
        self._jobs.pop(key, None)

    def stop_all(self) -> None:
        self._jobs.clear()
        self._loops.clear()

    # -- internals ---------------------------------------------------------
    def _tick(self, key: str) -> None:
        job = self._jobs.get(key)
        if job is None:
            return
        elapsed = time.perf_counter() - job["start"]
        t = min(1.0, elapsed / job["duration"])
        try:
            job["frame"](job["ease"](t))
        except tk.TclError:
            self._jobs.pop(key, None)
            return
        if t >= 1.0:
            self._jobs.pop(key, None)
            if job["done"]:
                try:
                    job["done"]()
                except tk.TclError:
                    pass
            return
        self._rearm(self.FRAME_MS, lambda: self._tick(key))

    def _loop_tick(self, key: str) -> None:
        job = self._loops.get(key)
        if job is None:
            return
        elapsed = time.perf_counter() - job["start"]
        try:
            keep = job["frame"](elapsed)
        except tk.TclError:
            self._loops.pop(key, None)
            return
        if keep is False:
            self._loops.pop(key, None)
            return
        self._rearm(job["interval"], lambda: self._loop_tick(key))

    def _rearm(self, interval_ms: int, fn: Callable[[], None]) -> None:
        """Schedule the next frame; if the root is gone, drop every job quietly."""
        try:
            self._root.after(interval_ms, fn)
        except (tk.TclError, RuntimeError):
            self._jobs.clear()
            self._loops.clear()
