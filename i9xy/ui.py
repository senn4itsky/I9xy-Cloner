"""I9xy Cloner — tkinter interface.

Layout: header hero -> token / server list / ids / clone bar -> activity log ->
status bar. Every colour comes from i9xy.theme, so reskinning never touches
this file's logic.
"""

from __future__ import annotations

import ctypes
import math
import os
import queue
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont

from . import theme as T
from .anim import (Animator, darken, ease_out_back, ease_out_cubic, ease_out_quad,
                   lerp_color, lighten)
from .api import DiscordAPI, DiscordError
from .cloner import CloneEngine, Stopped

APP_NAME = "I9xy Cloner"
VERSION = "1.0"
WIN_W, WIN_H = 580, 900
HEADER_H = 158


def resource_path(relative: str) -> str:
    """Resolve bundled assets both from source and from a PyInstaller onefile."""
    base = getattr(sys, "_MEIPASS", None)
    if base is None:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, relative)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def rounded_points(x1: float, y1: float, x2: float, y2: float, r: float) -> list[float]:
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    return [
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
        x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    ]


def inset_for_x(x: float, w: float, r: float) -> float:
    """Vertical inset of a rounded rect's edge at column x — lets gradients
    follow the corner arcs exactly, with no mask polygons."""
    if r <= 0:
        return 0.0
    if x < r:
        return r - math.sqrt(max(0.0, r * r - (r - x) ** 2))
    if x > w - r:
        return r - math.sqrt(max(0.0, r * r - (x - (w - r)) ** 2))
    return 0.0


def band_polygon(xa: float, xb: float, y0: float, height: float, width: float, radius: float) -> list[float]:
    """Points for a vertical slice that respects the rounded corners of a
    w x h face whose top-left is (0, 0)."""
    top_a = y0 + inset_for_x(xa, width, radius)
    top_b = y0 + inset_for_x(xb, width, radius)
    bot_a = y0 + height - inset_for_x(xa, width, radius)
    bot_b = y0 + height - inset_for_x(xb, width, radius)
    return [xa, top_a, xb, top_b, xb, bot_b, xa, bot_a]


def is_light(color: str) -> bool:
    value = color.lstrip("#")
    r, g, b = int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)
    return (0.299 * r + 0.587 * g + 0.114 * b) > 150


_ANIM: Animator | None = None


def set_animator(animator: Animator) -> None:
    global _ANIM
    _ANIM = animator




def center_window(win: tk.Misc, width: int, height: int) -> None:
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    x = max(0, (sw - width) // 2)
    y = max(0, (sh - height) // 2 - 20)
    win.geometry(f"{width}x{height}+{x}+{y}")


def hex_to_bgr(value: str) -> int:
    value = value.lstrip("#")
    r, g, b = int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)
    return (b << 16) | (g << 8) | r


def dark_titlebar(win: tk.Misc) -> None:
    """Ask DWM for the dark title bar so the native frame matches the app."""
    try:
        win.update_idletasks()
        user32 = ctypes.windll.user32
        hwnd = user32.GetAncestor(win.winfo_id(), 2)  # GA_ROOT
        if not hwnd:
            hwnd = user32.GetParent(win.winfo_id())
        value = ctypes.c_int(1)
        for attr in (20, 19):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(value), ctypes.sizeof(value))
        # Win11 caption colour (BGR) so the frame melts into the app background
        color = ctypes.c_int(hex_to_bgr(T.ACTIVE.get("TITLEBAR", T.BG)))
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(color), ctypes.sizeof(color))
        text_color = ctypes.c_int(hex_to_bgr(T.TEXT_BRIGHT))
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 36, ctypes.byref(text_color), ctypes.sizeof(text_color))
    except Exception:
        pass


class RoundedFrame(tk.Canvas):
    """Canvas-backed container with a real rounded card behind its child."""

    def __init__(self, master, radius: int | None = None, fill: str | None = None,
                 border: str | None = None, pad: int = 1, **kwargs):
        super().__init__(master, bg=master.cget("bg"), highlightthickness=0, **kwargs)
        self._radius = T.RADIUS_LG if radius is None else radius
        self._fill = fill or T.BG3
        self._border = border or T.BORDER_SOFT
        self._pad = pad
        self.inner = tk.Frame(self, bg=self._fill)
        self._shape = None
        self._win = self.create_window(pad, pad, window=self.inner, anchor="nw")
        self.bind("<Configure>", self._resize)

    def _resize(self, event) -> None:
        w, h = event.width, event.height
        if self._shape is not None:
            self.delete(self._shape)
        self._shape = self.create_polygon(
            rounded_points(0.5, 0.5, w - 0.5, h - 0.5, self._radius), smooth=True,
            fill=self._fill, outline=self._border, width=1)
        self.tag_lower(self._shape)
        self.itemconfigure(self._win, width=max(1, w - self._pad * 2),
                           height=max(1, h - self._pad * 2))



class Bridge:
    """Marshals worker-thread callbacks onto the tk event loop."""

    POLL_MS = 40

    def __init__(self, root: tk.Misc):
        self.root = root
        self.queue: queue.Queue = queue.Queue()
        self._alive = True
        self._poll()

    def post(self, fn) -> None:
        self.queue.put(fn)

    def stop(self) -> None:
        self._alive = False

    def _poll(self) -> None:
        while True:
            try:
                fn = self.queue.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except tk.TclError:
                pass
            except Exception as exc:  # a bad callback must not strand the queue
                if sys.stderr is not None:
                    print(f"bridge: {exc!r}", file=sys.stderr)
        if not self._alive:
            return
        try:
            self.root.after(self.POLL_MS, self._poll)
        except tk.TclError:
            self._alive = False


# ---------------------------------------------------------------------------
# widgets
# ---------------------------------------------------------------------------
class AccentButton(tk.Canvas):
    def __init__(self, master, text: str, command=None, width: int = 132, height: int = 36,
                 font=None, variant: str = "solid", radius: int | None = None,
                 sheen: bool = False):
        super().__init__(master, width=width, height=height, bg=master.cget("bg"),
                         highlightthickness=0, cursor="hand2")
        self.text = text
        self.command = command
        self.variant = variant
        self.radius = T.RADIUS_LG if radius is None else radius
        self._font = font or T.font_btn_sm
        self._hover = False
        self._down = False
        self._enabled = True
        self._hover_t = 0.0
        self._press_t = 0.0
        self._ripple: dict | None = None
        self._sheen = sheen
        self._sheen_x: float | None = None
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.redraw()
        if self._sheen:
            self.after(700, self._start_sheen)

    # -- api ---------------------------------------------------------------
    def set_text(self, text: str) -> None:
        self.text = text
        self.redraw()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        self.configure(cursor="hand2" if enabled else "arrow")
        self.redraw()

    # -- animation ---------------------------------------------------------
    def _start_sheen(self) -> None:
        if _ANIM is None or not self._sheen:
            return
        _ANIM.loop(f"sheen{id(self)}", self._sheen_frame, 33)

    def _sheen_frame(self, elapsed: float) -> bool:
        period, sweep = 5.2, 1.25
        phase = elapsed % period
        if phase > sweep or not self.winfo_exists():
            if self._sheen_x is not None:
                self._sheen_x = None
                self.redraw()
            return True
        w = self.winfo_width() or int(self.cget("width"))
        if w <= 1:
            return True
        self._sheen_x = -70.0 + (phase / sweep) * (w + 140.0)
        self.redraw()
        return True

    def _animate_hover(self, target: float) -> None:
        if _ANIM is None:
            self._hover_t = target
            self.redraw()
            return
        start = self._hover_t
        _ANIM.tween(f"hover{id(self)}", 140,
                    lambda t: self._set_hover_t(start + (target - start) * t),
                    ease=ease_out_quad)

    def _set_hover_t(self, value: float) -> None:
        self._hover_t = max(0.0, min(1.0, value))
        self.redraw()

    def _animate_press(self, target: float, duration: int = 90,
                       ease=ease_out_quad) -> None:
        start = self._press_t
        if _ANIM is None:
            self._press_t = target
            self.redraw()
            return
        _ANIM.tween(f"press{id(self)}", duration,
                    lambda t: self._set_press_t(start + (target - start) * t), ease=ease)

    def _set_press_t(self, value: float) -> None:
        self._press_t = max(0.0, min(1.0, value))
        self.redraw()

    def _spawn_ripple(self, x: float, y: float) -> None:
        if _ANIM is None:
            return
        self._ripple = {"x": x, "y": y, "t": 0.0}
        _ANIM.tween(f"ripple{id(self)}", 480, self._ripple_frame)

    def _ripple_frame(self, t: float) -> None:
        if self._ripple is None:
            return
        self._ripple["t"] = t
        self.redraw()
        if t >= 1.0:
            self._ripple = None
            self.redraw()

    # -- drawing -----------------------------------------------------------
    def _colors(self) -> tuple[str, str, str]:
        hover = self._hover_t
        if not self._enabled:
            return T.BG3, T.BORDER_SOFT, T.TEXT_MUTED
        if self.variant == "solid":
            fill = lerp_color(T.ACCENT, T.ACCENT_BRIGHT, hover)
            if T.RADIUS_LG == 0:
                fill = lerp_color(darken(fill, 0.18), fill, hover)
            fg = T.ACTIVE.get("ACCENT_FG", T.TEXT_BRIGHT)
            return fill, fill, fg
        fill = lerp_color(T.BG3, T.BG4, hover)
        border = lerp_color(T.BORDER_SOFT, T.ACCENT, 0.5 * hover)
        fg = lerp_color(T.TEXT, T.TEXT_BRIGHT, hover)
        return fill, border, fg

    def redraw(self) -> None:
        self.delete("all")
        w = self.winfo_width() or int(self.cget("width"))
        h = self.winfo_height() or int(self.cget("height"))
        if w <= 1:
            return
        fill, outline, fg = self._colors()
        press = self._press_t
        inset = 1.0 + press * 1.4

        self._shape = self.create_polygon(
            rounded_points(inset, inset, w - inset, h - inset, self.radius),
            smooth=True, fill=fill, outline=outline, width=1,
        )

        if self._sheen_x is not None and self._enabled and self.variant == "solid":
            light = is_light(fill)
            shine = lerp_color(fill, "#000000" if light else "#ffffff", 0.10 if light else 0.28)
            for i in range(9):
                xa = self._sheen_x + i * 6.0
                xb = xa + 6.2
                if xb < self.radius or xa > w - self.radius:
                    continue
                xa = max(xa, 0.0)
                xb = min(xb, float(w))
                if xb <= xa:
                    continue
                self.create_polygon(
                    band_polygon(xa, xb, 0.0, float(h), float(w), self.radius),
                    fill=shine, outline="")

        if self._ripple is not None:
            ripple = self._ripple
            t = ripple["t"]
            cx, cy = ripple["x"], ripple["y"]
            reach = math.hypot(max(cx, w - cx), max(cy, h - cy)) + 12.0
            radius = 8.0 + t * reach
            tint = darken(fill, 0.12) if is_light(fill) else lighten(fill, 0.25)
            step = 5.0
            x = 0.0
            while x < w:
                xb = min(x + step, w)
                d = math.hypot((x + xb) / 2 - cx, h / 2 - cy)
                if d < radius:
                    edge = max(0.0, min(1.0, (radius - d) / 26.0))
                    amount = 0.32 * edge * (1.0 - t * 0.75)
                    if amount > 0.012:
                        self.create_polygon(
                            band_polygon(x, xb, 0.0, float(h), float(w), self.radius),
                            fill=lerp_color(fill, tint, amount), outline="")
                x += step

        self._label = self.create_text(w / 2, h / 2 + press * 0.6, text=self.text,
                                       font=self._font, fill=fg)

    def _set_hover(self, hover: bool) -> None:
        self._hover = hover
        self._animate_hover(1.0 if hover else 0.0)

    def _on_press(self, event) -> None:
        if not self._enabled:
            return
        self._down = True
        self._spawn_ripple(event.x, event.y)
        self._animate_press(1.0, 90)

    def _on_release(self, event) -> None:
        if not self._enabled or not self._down:
            return
        self._down = False
        self._animate_press(0.0, 260, ease_out_back)
        if 0 <= event.x <= self.winfo_width() and 0 <= event.y <= self.winfo_height():
            if self.command:
                self.command()


class MiniButton(tk.Label):
    def __init__(self, master, text: str, command=None, toggle: bool = False, padx: int = 8):
        super().__init__(master, text=text, font=T.font_tiny, bg=T.BG3, fg=T.TEXT_DIM,
                         padx=padx, pady=2, cursor="hand2")
        self.command = command
        self.toggle = toggle
        self._active = False
        self.bind("<Enter>", lambda e: self._paint(hover=True))
        self.bind("<Leave>", lambda e: self._paint(hover=False))
        self.bind("<Button-1>", self._click)

    def _click(self, _event) -> None:
        if self.toggle:
            self.set_active(not self._active)
        if self.command:
            self.command(self._active if self.toggle else None)

    def set_active(self, active: bool) -> None:
        self._active = active
        self._paint(hover=False)

    def _paint(self, hover: bool) -> None:
        target_bg = T.ACCENT_DIM if self._active else (T.BG4 if hover else T.BG3)
        target_fg = T.TEXT_BRIGHT if self._active else (T.TEXT if hover else T.TEXT_DIM)
        if _ANIM is None:
            self.configure(bg=target_bg, fg=target_fg)
            return
        _ANIM.tween_color(f"mb{id(self)}", self.cget("bg"), target_bg, 120,
                          lambda c: self.configure(bg=c))
        _ANIM.tween_color(f"mf{id(self)}", self.cget("fg"), target_fg, 120,
                          lambda c: self.configure(fg=c))


class ToggleRow(tk.Frame):
    """Checkbox row used in the clone-options dialog."""

    def __init__(self, master, label: str, value: bool, accent: str = T.ACCENT_BRIGHT):
        super().__init__(master, bg=T.BG2, height=26)
        self.var = tk.BooleanVar(value=value)
        self.accent = accent
        self._label_text = label
        box = tk.Canvas(self, width=16, height=16, bg=T.BG2, highlightthickness=0, cursor="hand2")
        box.pack(side="left", padx=(0, 10))
        self._box = box
        self._check = box.create_polygon(rounded_points(1, 1, 15, 15, T.RADIUS_SM), smooth=True,
                                         fill=T.BG3, outline=T.BORDER_SOFT)
        self._tick = box.create_text(8, 8, text="", font=("Segoe UI", 8, "bold"), fill=T.BG)
        lbl = tk.Label(self, text=label, font=T.font_small, bg=T.BG2,
                       fg=T.TEXT, cursor="hand2", anchor="w")
        lbl.pack(side="left", fill="x", expand=True)
        for widget in (self, box, lbl):
            widget.bind("<Button-1>", lambda e: self.toggle())
            widget.bind("<Enter>", lambda e: lbl.configure(fg=T.TEXT_BRIGHT))
            widget.bind("<Leave>", lambda e: lbl.configure(fg=T.TEXT))
        self._draw()

    @property
    def value(self) -> bool:
        return bool(self.var.get())

    def toggle(self) -> None:
        self.var.set(not self.var.get())
        self._draw()

    def _draw(self) -> None:
        on = self.value
        self._box.itemconfigure(self._check, fill=self.accent if on else T.BG3,
                                outline=self.accent if on else T.BORDER_SOFT)
        self._box.itemconfigure(self._tick, text="\u2713" if on else "")


class CloneBar(tk.Canvas):
    """START CLONE button that turns into a live progress bar / stop button."""

    def __init__(self, master, on_start, on_stop, anim: Animator, width: int = 520, height: int = 46):
        super().__init__(master, width=width, height=height, bg=T.BG, highlightthickness=0, cursor="hand2")
        self.on_start = on_start
        self.on_stop = on_stop
        self.anim = anim
        self._cloning = False
        self._stopping = False
        self._hover = False
        self._hover_t = 0.0
        self._press_t = 0.0
        self._pct = 0.0
        self._target = 0.0
        self._sheen_x: float | None = None
        self._stripe_phase = 0.0
        self._ripple: dict | None = None
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._click)
        self._draw()
        self.after(600, self._start_loops)

    # -- api ---------------------------------------------------------------
    def set_progress(self, done: int, total: int) -> None:
        target = 0.0 if total <= 0 else max(0.0, min(1.0, done / total))
        self.anim.tween("clonebar", 260, lambda t: self._frame_to(target, t))

    def _frame_to(self, target: float, t: float) -> None:
        self._pct = self._pct + (target - self._pct) * t
        if abs(target - self._pct) < 0.002:
            self._pct = target
        self._draw()

    def set_cloning(self, cloning: bool) -> None:
        self._cloning = cloning
        self._stopping = False
        if not cloning:
            self._pct = 0.0
            self._stripe_phase = 0.0
        self.configure(cursor="hand2")
        self._draw()

    def set_stopping(self) -> None:
        self._stopping = True
        self._draw()

    # -- animation ---------------------------------------------------------
    def _start_loops(self) -> None:
        self.anim.loop("clonebar_sheen", self._sheen_frame, 33)

    def _sheen_frame(self, elapsed: float) -> bool:
        if not self.winfo_exists():
            return False
        if self._cloning:
            if self._sheen_x is not None:
                self._sheen_x = None
            self._stripe_phase = (elapsed * 34.0) % 22.0
            self._draw()
            return True
        period, sweep = 4.6, 1.15
        phase = elapsed % period
        if phase > sweep:
            if self._sheen_x is not None:
                self._sheen_x = None
                self._draw()
            return True
        w = self.winfo_width() or int(self.cget("width"))
        self._sheen_x = -80.0 + (phase / sweep) * (w + 160.0)
        self._draw()
        return True

    def _set_hover(self, hover: bool) -> None:
        self._hover = hover
        start = self._hover_t
        target = 1.0 if hover else 0.0
        self.anim.tween("clonebar_hover", 150,
                        lambda t: self._set_hover_t(start + (target - start) * t),
                        ease=ease_out_quad)

    def _set_hover_t(self, value: float) -> None:
        self._hover_t = max(0.0, min(1.0, value))
        self._draw()

    def _on_press(self, event) -> None:
        self._animate_press(1.0, 90)
        self._spawn_ripple(float(event.x), float(event.y))

    def _animate_press(self, target: float, duration: int, ease=ease_out_quad) -> None:
        start = self._press_t
        self.anim.tween("clonebar_press", duration,
                        lambda t: self._set_press_t(start + (target - start) * t), ease=ease)

    def _set_press_t(self, value: float) -> None:
        self._press_t = max(0.0, min(1.0, value))
        self._draw()

    def _spawn_ripple(self, x: float, y: float) -> None:
        self._ripple = {"x": x, "y": y, "t": 0.0}
        self.anim.tween("clonebar_ripple", 520, self._ripple_frame)

    def _ripple_frame(self, t: float) -> None:
        if self._ripple is None:
            return
        self._ripple["t"] = t
        self._draw()
        if t >= 1.0:
            self._ripple = None
            self._draw()

    def _click(self, _event) -> None:
        self._animate_press(0.0, 260, ease_out_back)
        if self._cloning:
            if not self._stopping:
                self.on_stop()
        else:
            self.on_start()

    def _draw_ripple(self, fill: str, w: float, h: float, radius: float) -> None:
        """Soft radial flash under the pointer when the bar is pressed."""
        ripple = self._ripple
        if ripple is None:
            return
        t = ripple["t"]
        cx, cy = ripple["x"], ripple["y"]
        reach = math.hypot(max(cx, w - cx), max(cy, h - cy)) + 14.0
        current = 8.0 + t * reach
        tint = darken(fill, 0.14) if is_light(fill) else lighten(fill, 0.28)
        x = 0.0
        while x < w:
            xb = min(x + 5.0, w)
            d = math.hypot((x + xb) / 2 - cx, h / 2 - cy)
            if d < current:
                edge = max(0.0, min(1.0, (current - d) / 30.0))
                amount = 0.30 * edge * (1.0 - t * 0.7)
                if amount > 0.012:
                    self.create_polygon(band_polygon(x, xb, 0.0, h, w, radius),
                                        fill=lerp_color(fill, tint, amount), outline="")
            x += 5.0

    def _progress_points(self, x_end: float, w: float, h: float, r: float) -> list[float]:
        steps = max(8, int(x_end / 4))
        top: list[tuple[float, float]] = []
        bottom: list[tuple[float, float]] = []
        for i in range(steps + 1):
            x = x_end * i / steps
            inset = inset_for_x(x, w, r)
            top.append((x, inset))
            bottom.append((x, h - inset))
        points: list[float] = []
        for x, y in top + bottom[::-1]:
            points.extend((x, y))
        return points

    # -- drawing -----------------------------------------------------------
    def _draw(self) -> None:
        self.delete("all")
        w = self.winfo_width() or int(self.cget("width"))
        h = self.winfo_height() or int(self.cget("height"))
        if w <= 1:
            return
        pct = max(0.0, min(1.0, self._pct))
        radius = T.RADIUS_BAR
        press = self._press_t
        inset = 1.0 + press * 1.2

        if not self._cloning:
            fill = lerp_color(T.ACCENT, T.ACCENT_BRIGHT, self._hover_t)
            fg = T.ACTIVE.get("ACCENT_FG", T.TEXT_BRIGHT)
            self.create_polygon(rounded_points(inset, inset, w - inset, h - inset, radius),
                                smooth=True, fill=fill, outline=fill, width=1)
            if self._sheen_x is not None:
                light = is_light(fill)
                shine = lerp_color(fill, "#000000" if light else "#ffffff", 0.09 if light else 0.26)
                for i in range(12):
                    xa = self._sheen_x + i * 6.0
                    xb = xa + 6.4
                    if xb < radius or xa > w - radius:
                        continue
                    xa, xb = max(xa, 0.0), min(xb, float(w))
                    if xb <= xa:
                        continue
                    self.create_polygon(band_polygon(xa, xb, 0.0, float(h), float(w), radius),
                                        fill=shine, outline="")
            if self._ripple is not None:
                self._draw_ripple(fill, float(w), float(h), radius)
            self.create_text(w / 2, h / 2 + press * 0.6, text="START CLONE",
                             font=T.font_btn, fill=fg)
            return

        base = rounded_points(0.5, 0.5, w - 0.5, h - 0.5, radius)
        self.create_polygon(base, smooth=True, fill=T.BG3, outline="")
        bar_x = 3.0
        bar_end = bar_x + max(0.0, (w - 6.0) * pct)
        if bar_end - bar_x > 2:
            self.create_polygon(self._progress_points(bar_end, float(w), float(h), radius),
                                fill=T.ACCENT, outline="")
            stripe_color = lerp_color(T.ACCENT, "#000000", 0.085)
            offset = self._stripe_phase - 40.0
            x = bar_x + offset
            while x < bar_end:
                xa = max(x, bar_x)
                xb = min(x + 11.0, bar_end)
                if xb - xa > 1.0:
                    self.create_polygon(
                        band_polygon(xa, xb, 0.0, float(h), float(w), radius),
                        fill=stripe_color, outline="")
                x += 40.0
            tip = inset_for_x(bar_end, float(w), radius)
            self.create_line(bar_end, tip + 1, bar_end, h - tip - 1,
                             fill=lerp_color(T.ACCENT, "#000000", 0.3), width=2)
        self.create_polygon(base, smooth=True, fill="", outline=T.BORDER_SOFT, width=1)
        if self._stopping:
            label = "STOPPING\u2026"
        else:
            label = f"CLONING {int(pct * 100)}%   \u00b7   CLICK TO STOP"
        font = tkfont.Font(font=T.font_btn_sm)
        chip_w = font.measure(label) + 28
        chip_h = 22
        cx, cy = w / 2, h / 2
        self.create_polygon(
            rounded_points(cx - chip_w / 2, cy - chip_h / 2, cx + chip_w / 2, cy + chip_h / 2,
                           chip_h / 2),
            smooth=True, fill=T.BG3, outline=T.BORDER_SOFT, width=1)
        self.create_text(cx, cy, text=label, font=T.font_btn_sm, fill=T.TEXT_BRIGHT)



# ---------------------------------------------------------------------------
# clone options dialog
# ---------------------------------------------------------------------------
class CloneOptionsDialog(tk.Toplevel):
    CLONE_ITEMS = (
        ("name_icon", "Server Name & Icon"),
        ("categories", "Categories"),
        ("text", "Text Channels"),
        ("voice", "Voice Channels"),
        ("roles", "Roles"),
        ("emojis", "Emojis"),
        ("bans", "Bans"),
    )
    CLEAR_ITEMS = (
        ("del_channels", "Channels"),
        ("del_roles", "Roles"),
        ("del_emojis", "Emojis"),
        ("del_bans", "Bans"),
    )

    def __init__(self, parent, target_label: str):
        super().__init__(parent)
        self.result: dict | None = None
        self.withdraw()
        self.overrideredirect(True)
        self.configure(bg=T.BORDER)
        self.transient(parent)
        self._drag = (0, 0)

        shell = tk.Frame(self, bg=T.BG2)
        shell.pack(padx=1, pady=1, fill="both", expand=True)
        header = tk.Frame(shell, bg=T.BG2)
        header.pack(fill="x", padx=18, pady=(14, 0))
        logo_path = resource_path(os.path.join("assets", "logo_32.png"))
        if os.path.exists(logo_path):
            self._logo = tk.PhotoImage(file=logo_path)
            tk.Label(header, image=self._logo, bg=T.BG2).pack(side="left", padx=(0, 8))
        tk.Label(header, text="CLONE OPTIONS", font=T.font_bold, bg=T.BG2, fg=T.TEXT_BRIGHT).pack(side="left")
        close = tk.Label(header, text="\u2715", font=T.font_small, bg=T.BG2, fg=T.TEXT_DIM, cursor="hand2")
        close.pack(side="right")
        close.bind("<Button-1>", lambda e: self._cancel())
        close.bind("<Enter>", lambda e: close.configure(fg=T.DANGER))
        close.bind("<Leave>", lambda e: close.configure(fg=T.TEXT_DIM))
        for widget in [header, *header.winfo_children()]:
            widget.bind("<ButtonPress-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_move)

        tk.Label(shell, text=target_label, font=T.font_small, bg=T.BG2, fg=T.TEXT_DIM,
                 anchor="w").pack(fill="x", padx=18, pady=(2, 10))
        tk.Frame(shell, bg=T.BORDER_SOFT, height=1).pack(fill="x", padx=18)

        self._section(shell, "WHAT TO CLONE", first=True)
        self.vars: dict[str, tk.BooleanVar] = {}
        for key, label in self.CLONE_ITEMS:
            row = ToggleRow(shell, label, True)
            row.pack(fill="x", padx=18, pady=2)
            self.vars[key] = row.var

        self._section(shell, "CLEAR TARGET FIRST", warn=True)
        for key, label in self.CLEAR_ITEMS:
            row = ToggleRow(shell, label, False, accent=T.WARN)
            row.pack(fill="x", padx=18, pady=2)
            self.vars[key] = row.var

        actions = tk.Frame(shell, bg=T.BG2)
        actions.pack(fill="x", padx=18, pady=(16, 16))
        tk.Frame(actions, bg=T.BG2).pack(side="left", expand=True)
        AccentButton(actions, "CANCEL", self._cancel, width=110, height=34, variant="ghost").pack(side="left", padx=(0, 8))
        AccentButton(actions, "START CLONE", self._confirm, width=146, height=34, sheen=True).pack(side="left")

        self.bind("<Escape>", lambda e: self._cancel())
        self.bind("<Return>", lambda e: self._confirm())
        self.update_idletasks()
        w = 440
        h = self.winfo_reqheight()
        px, py = parent.winfo_rootx(), parent.winfo_rooty()
        pw, ph = parent.winfo_width(), parent.winfo_height()
        x = px + (pw - w) // 2
        y = py + max(0, (ph - h) // 2)
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.deiconify()
        self.grab_set()
        self.focus_force()

    def _section(self, master, text: str, warn: bool = False, first: bool = False) -> None:
        frame = tk.Frame(master, bg=T.BG2)
        frame.pack(fill="x", padx=18, pady=(16 if first else 18, 6))
        tk.Label(frame, text=text, font=T.font_label, bg=T.BG2,
                 fg=T.WARN if warn else T.TEXT_DIM).pack(side="left")

    def _drag_start(self, event) -> None:
        self._drag = (event.x_root - self.winfo_x(), event.y_root - self.winfo_y())

    def _drag_move(self, event) -> None:
        self.geometry(f"+{event.x_root - self._drag[0]}+{event.y_root - self._drag[1]}")

    def _confirm(self) -> None:
        self.result = {key: bool(var.get()) for key, var in self.vars.items()}
        self.grab_release()
        self.destroy()

    def _cancel(self) -> None:
        self.result = None
        self.grab_release()
        self.destroy()


# ---------------------------------------------------------------------------
# main app
# ---------------------------------------------------------------------------
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        T.load()
        self.title(APP_NAME)
        self.configure(bg=T.BG)
        # A 900 px window does not fit every laptop; the log absorbs the loss.
        screen_h = self.winfo_screenheight()
        win_h = max(700, min(WIN_H, screen_h - 80))
        self.resizable(False, win_h != WIN_H)
        self.minsize(WIN_W, min(win_h, 760))
        center_window(self, WIN_W, win_h)

        self.anim = Animator(self)
        set_animator(self.anim)
        self.bridge = Bridge(self)
        self.api = DiscordAPI()
        self.guilds: list[dict] = []
        self.user: dict | None = None
        self._validating = False
        self._active_source: str | None = None
        self._active_target: str | None = None
        self._server_rows: list[dict] = []
        self._log_counter = 0
        self._log_entries: list[tuple[str, str, str, str]] = []
        self._log_filter: str | None = None
        self._pill_boxes: list[tuple[str, float, float, float, float]] = []
        self._pill_t: dict[str, float] = {}
        self._logo_offset = 0.0
        self.stop_event = threading.Event()
        self._cloning = False

        self._build_ui()
        self._apply_window_icon()
        dark_titlebar(self)
        self.after(150, lambda: dark_titlebar(self))
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(300, self._typewriter)
        self._pulse_separator(0)
        self.anim.loop("logo_float", self._logo_frame, 40)
        self._fade_in()

    def _fade_in(self) -> None:
        try:
            self.attributes("-alpha", 0.35)
        except tk.TclError:
            return

        def set_alpha(value: float) -> None:
            try:
                self.attributes("-alpha", max(0.05, min(1.0, value)))
            except tk.TclError:
                pass

        def snap() -> None:
            try:
                self.attributes("-alpha", 1.0)
            except tk.TclError:
                pass

        self.anim.tween("window_fade", 280, set_alpha, on_done=snap, ease=ease_out_cubic)

    def _logo_frame(self, elapsed: float) -> bool:
        if not self.winfo_exists():
            return False
        offset = math.sin(elapsed * 1.1) * 1.6
        if abs(offset - self._logo_offset) > 0.05:
            self._logo_offset = offset
            try:
                self.header.coords("logo", 36 if not T.GRID else 26,
                                   (54 if not T.GRID else 52) + offset)
            except tk.TclError:
                pass
        return True

    # ------------------------------------------------------------------
    # layout
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        self._build_header()
        body = tk.Frame(self, bg=T.BG)
        body.pack(fill="x", padx=30, pady=(6, 0))
        self._build_token(body)
        self._build_servers(body)
        self._build_ids(body)
        self._build_clone(body)
        self._build_statusbar()
        self._build_log()

    def _build_header(self) -> None:
        self.header = tk.Canvas(self, width=WIN_W, height=HEADER_H, bg=T.BG, highlightthickness=0)
        self.header.pack(fill="x")
        self._header_job = None
        self._title_shown = 0
        self._title_text = T.ACTIVE.get("TITLE", "I9XY CLONER")
        self.header.bind("<Configure>", lambda e: self._draw_header())
        self.header.bind("<Button-1>", self._header_click)
        self.header.bind("<Motion>", self._header_motion)

    def _draw_header(self) -> None:
        c = self.header
        c.delete("all")
        w = WIN_W
        h = HEADER_H
        if T.GRID:
            steps = 50
            for i in range(steps):
                y1 = int(h * i / steps)
                y2 = int(h * (i + 1) / steps) + 1
                col = lerp_color(T.BG3, T.BG, i / max(1, steps - 1))
                c.create_rectangle(0, y1, w, y2, fill=col, outline="", tags="bg")
            grid_col = lerp_color(T.BG3, T.TEXT_MUTED, 0.16)
            for gx in range(0, w, 32):
                c.create_line(gx, 0, gx, h, fill=grid_col, width=1, tags="bg")
            logo_size, logo_x, logo_y = 56, 26, 52
            title_x, title_y, title_anchor = w / 2, 50, "center"
            sub_x, sub_y, sub_anchor = w / 2, 82, "center"
            pill_x0 = None
        else:
            logo_size, logo_x, logo_y = 40, 36, 54
            title_x, title_y, title_anchor = 68, 54, "w"
            sub_x, sub_y, sub_anchor = 69, 80, "w"
            pill_x0 = 36

        logo_path = resource_path(os.path.join("assets", f"logo_{logo_size}.png"))
        if os.path.exists(logo_path):
            self._logo_img = tk.PhotoImage(file=logo_path)
            c.create_image(logo_x, logo_y, image=self._logo_img, anchor="center", tags="logo")
        c.create_text(title_x, title_y, text=self._title_text[:self._title_shown],
                      font=T.font_title, fill=T.TEXT_BRIGHT, anchor=title_anchor, tags="title")
        if self._title_shown >= len(self._title_text):
            c.create_text(sub_x, sub_y, text="Discord Server Cloning Tool",
                          font=T.font_sub, fill=T.TEXT_DIM, anchor=sub_anchor, tags="sub")
            self._draw_pills(pill_x0)
        margin = 60 if T.GRID else 0
        self._sep = c.create_line(margin, h - 1, w - margin, h - 1,
                                  fill=T.BORDER_SOFT, width=1, tags="sep")

    def _draw_pills(self, x0: float | None = None) -> None:
        c = self.header
        c.delete("pills")
        self._pill_boxes.clear()
        labels = [("ROLES", "roles"), ("CHANNELS", "channels"), ("EMOJIS", "emojis"), ("BANS", "bans")]
        font = tkfont.Font(font=T.font_tiny)
        widths = [font.measure(label) + 20 for label, _ in labels]
        gap = 8
        total = sum(widths) + gap * (len(labels) - 1)
        x = (WIN_W - total) / 2 if x0 is None else x0
        y = HEADER_H - 30
        active = self._log_filter
        for (label, cat), wdt in zip(labels, widths):
            on = self._pill_t.get(cat, 1.0 if active == cat else 0.0)
            dim = 1.0 if (active is None or active == cat) else 0.0
            base_border = T.WARN if cat == "bans" else T.BORDER
            base_fg = T.WARN if cat == "bans" else T.TEXT_DIM
            if dim < 1.0:
                base_border = lerp_color(base_border, T.BORDER_SOFT, 1.0 - dim)
                base_fg = lerp_color(base_fg, T.TEXT_MUTED, 1.0 - dim)
            fill = lerp_color(T.BG, T.ACCENT_DIM, on)
            border = lerp_color(base_border, T.ACCENT_BRIGHT, on)
            fg = lerp_color(base_fg, T.TEXT_BRIGHT, on)
            c.create_polygon(rounded_points(x, y, x + wdt, y + 20, T.RADIUS_TAG), smooth=True,
                             fill=fill, outline=border, width=1, tags="pills")
            c.create_text(x + wdt / 2, y + 10, text=label, font=T.font_tiny,
                          fill=fg, tags="pills")
            self._pill_boxes.append((cat, x, y, x + wdt, y + 20))
            x += wdt + gap

    def _animate_pills(self) -> None:
        cats = ["roles", "channels", "emojis", "bans"]
        for cat in cats:
            target = 1.0 if self._log_filter == cat else 0.0
            start = self._pill_t.get(cat, 0.0)
            if abs(target - start) < 0.001:
                continue

            def frame(t, cat=cat, start=start, target=target):
                self._pill_t[cat] = start + (target - start) * t
                self._draw_pills(36 if not T.GRID else None)

            self.anim.tween(f"pill_{cat}", 190, frame, ease=ease_out_quad)

    def _pill_at(self, x: float, y: float) -> str | None:
        for cat, x1, y1, x2, y2 in self._pill_boxes:
            if x1 <= x <= x2 and y1 <= y <= y2:
                return cat
        return None

    def _header_motion(self, event) -> None:
        self.header.configure(cursor="hand2" if self._pill_at(event.x, event.y) else "")

    def _header_click(self, event) -> None:
        cat = self._pill_at(event.x, event.y)
        if not cat:
            return
        self._log_filter = None if self._log_filter == cat else cat
        self._animate_pills()
        self._rebuild_log()
        if self._log_filter:
            self.status(f"Activity filtered: {self._log_filter.upper()}  \u00b7  click again for all", "accent")
        else:
            self.status("Activity filter cleared.")

    def _typewriter(self) -> None:
        if not self.winfo_exists():
            return
        if self._title_shown < len(self._title_text):
            self._title_shown += 1
            try:
                self.header.itemconfigure("title", text=self._title_text[:self._title_shown])
            except tk.TclError:
                return
            if self._title_shown >= len(self._title_text):
                # Full redraw places the subtitle and pills where the palette wants them.
                self._draw_header()
            else:
                self.after(55, self._typewriter)

    def _pulse_separator(self, phase: int) -> None:
        if not self.winfo_exists():
            return
        try:
            t = phase / 30.0
            col = lerp_color(T.BORDER_SOFT, T.ACCENT, 0.15 + 0.35 * (1 - abs(2 * t - 1)))
            self.header.itemconfigure("sep", fill=col)
        except tk.TclError:
            pass
        try:
            self.after(80, lambda: self._pulse_separator((phase + 1) % 60))
        except tk.TclError:
            pass

    def _label(self, master, text: str, dim: bool = True) -> tk.Label:
        return tk.Label(master, text=text, font=T.font_label, bg=T.BG,
                        fg=T.TEXT_MUTED if dim else T.TEXT_BRIGHT, anchor="w")

    def _entry(self, master, textvariable=None, width: int = 40) -> tk.Entry:
        return tk.Entry(master, textvariable=textvariable, width=width, font=T.font_mono,
                        bg=T.BG3, fg=T.TEXT, insertbackground=T.ACCENT_BRIGHT,
                        relief="flat", highlightthickness=1,
                        highlightbackground=T.BORDER_SOFT, highlightcolor=T.ACCENT,
                        selectbackground=T.ACCENT_DIM, selectforeground=T.TEXT_BRIGHT)

    def _build_token(self, master) -> None:
        row = tk.Frame(master, bg=T.BG)
        row.pack(fill="x", pady=(4, 4))
        self._label(row, "TOKEN").pack(side="left")
        self.bot_btn = MiniButton(row, "BOT", toggle=True, padx=7)
        self.bot_btn.pack(side="right")
        self.show_btn = MiniButton(row, "SHOW", command=self._toggle_token_visibility,
                                   toggle=True, padx=7)
        self.show_btn.pack(side="right", padx=(0, 6))

        self.token_var = tk.StringVar()
        self.token_entry = self._entry(master, self.token_var)
        self.token_entry.pack(fill="x", ipady=9)
        self.token_entry.configure(show="\u2022")

        action = tk.Frame(master, bg=T.BG)
        action.pack(fill="x", pady=(8, 0))
        self.validate_btn = AccentButton(action, "VALIDATE", self._on_validate, width=132,
                                          height=34, variant="ghost")
        self.validate_btn.pack(side="left")
        self.user_label = tk.Label(action, text="Not connected", font=T.font_small, bg=T.BG,
                                   fg=T.TEXT_MUTED, anchor="w")
        self.user_label.pack(side="left", padx=(12, 0))

    def _toggle_token_visibility(self, active: bool | None) -> None:
        self.token_entry.configure(show="" if active else "\u2022")

    def _build_servers(self, master) -> None:
        head = tk.Frame(master, bg=T.BG)
        head.pack(fill="x", pady=(16, 6))
        self._label(head, "SERVERS").pack(side="left")
        self.refresh_btn = MiniButton(head, "REFRESH", self._on_refresh)
        self.refresh_btn.pack(side="right")

        shell = RoundedFrame(master, fill=T.BG2, height=160)
        shell.pack(fill="x")
        self.server_canvas = tk.Canvas(shell.inner, height=158, bg=T.BG2, highlightthickness=0)
        self.server_canvas.pack(fill="both", expand=True)
        self.server_inner = tk.Frame(self.server_canvas, bg=T.BG2)
        self._server_window = self.server_canvas.create_window((0, 0), window=self.server_inner, anchor="nw")
        self.server_canvas.bind("<Configure>", self._on_server_canvas_configure)
        self.server_inner.bind("<Configure>", self._on_server_inner_configure)
        self._server_empty = tk.Label(self.server_inner, text="Validate a token to load your servers.",
                                      font=T.font_small, bg=T.BG2, fg=T.TEXT_MUTED, pady=60)
        self._server_empty.pack(fill="x")
        for wheel_target in (self.server_canvas, self.server_inner, self._server_empty):
            wheel_target.bind("<MouseWheel>", self._server_wheel)

    def _on_server_canvas_configure(self, event) -> None:
        self.server_canvas.itemconfigure(self._server_window, width=event.width)

    def _on_server_inner_configure(self, _event) -> None:
        self.server_canvas.configure(scrollregion=self.server_canvas.bbox("all"))

    def _server_wheel(self, event) -> None:
        if event.delta == 0:
            return
        steps = max(1, abs(event.delta) // 120)
        self.server_canvas.yview_scroll(-steps if event.delta > 0 else steps, "units")

    def _build_ids(self, master) -> None:
        row = tk.Frame(master, bg=T.BG)
        row.pack(fill="x", pady=(16, 0))
        left = tk.Frame(row, bg=T.BG)
        left.pack(side="left", fill="x", expand=True, padx=(0, 6))
        right = tk.Frame(row, bg=T.BG)
        right.pack(side="left", fill="x", expand=True, padx=(6, 0))
        self._label(left, "FROM \u2014 SOURCE ID").pack(fill="x")
        self._label(right, "TO \u2014 TARGET ID").pack(fill="x")
        self.source_var = tk.StringVar()
        self.target_var = tk.StringVar()
        self._entry(left, self.source_var).pack(fill="x", ipady=8, pady=(4, 0))
        self._entry(right, self.target_var).pack(fill="x", ipady=8, pady=(4, 0))

    def _build_clone(self, master) -> None:
        self.clone_bar = CloneBar(master, self._on_start_click, self._on_stop, anim=self.anim,
                                  width=520, height=46)
        self.clone_bar.pack(fill="x", pady=(18, 0))

    def _build_log(self) -> None:
        head = tk.Frame(self, bg=T.BG)
        head.pack(fill="x", padx=30, pady=(16, 6))
        self._label(head, "ACTIVITY").pack(side="left")
        self.clear_btn = MiniButton(head, "CLEAR", self._clear_log)
        self.clear_btn.pack(side="right")

        shell = RoundedFrame(self, fill=T.BG2)
        shell.pack(fill="both", expand=True, padx=30)
        self.log_box = tk.Text(shell.inner, height=8, font=T.font_mono_sm, bg=T.BG2, fg=T.TEXT_DIM,
                               relief="flat", wrap="word", state="disabled", padx=12, pady=10,
                               insertbackground=T.TEXT, selectbackground=T.ACCENT_DIM)
        self.log_box.pack(side="left", fill="both", expand=True)
        scroll = tk.Scrollbar(shell.inner, orient="vertical", command=self.log_box.yview,
                              bg=T.BG3, troughcolor=T.BG2, activebackground=T.ACCENT_DIM,
                              relief="flat", bd=0, width=10, elementborderwidth=0)
        scroll.pack(side="right", fill="y", padx=(0, 2), pady=2)
        self.log_box.configure(yscrollcommand=scroll.set)
        for level, color in (("ok", T.SUCCESS), ("success", T.SUCCESS), ("warn", T.WARN),
                             ("error", T.DANGER), ("accent", T.ACCENT_BRIGHT),
                             ("info", T.TEXT_DIM), ("dim", T.TEXT_MUTED)):
            self.log_box.tag_configure(level, foreground=color)
        # A small ring of "appear" tags: each new line fades from muted to its
        # level colour, and the tag gets reused instead of piling up per line.
        self._fade_ring = [f"appear{i}" for i in range(12)]
        for tag in self._fade_ring:
            self.log_box.tag_configure(tag, foreground=T.TEXT_MUTED)

    def _build_statusbar(self) -> None:
        bar = tk.Frame(self, bg=T.BG)
        bar.pack(side="bottom", fill="x", padx=30, pady=(10, 12))
        self.status_label = tk.Label(bar, text="Ready.", font=T.font_small, bg=T.BG,
                                     fg=T.TEXT_DIM, anchor="w")
        self.status_label.pack(side="left")
        tk.Label(bar, text=f"I9XY  \u00b7  v{VERSION}", font=T.font_tiny, bg=T.BG,
                 fg=T.TEXT_MUTED, anchor="e").pack(side="right")

    # ------------------------------------------------------------------
    # logging / status
    # ------------------------------------------------------------------
    LOG_COLORS = {
        "ok": "SUCCESS", "success": "SUCCESS", "warn": "WARN", "error": "DANGER",
        "accent": "ACCENT_BRIGHT", "info": "TEXT_DIM", "dim": "TEXT_MUTED",
    }

    def log(self, level: str, message: str, cat: str = "general") -> None:
        stamp = time.strftime("%H:%M:%S") if T.LOG_TIME else ""
        self._log_entries.append((level, message, cat, stamp))
        if len(self._log_entries) > 3000:
            del self._log_entries[:1000]
            self._rebuild_log()
            return
        if self._log_filter and cat != self._log_filter:
            return
        line = f"[{stamp}] {message}" if stamp else message

        def write():
            self._log_counter += 1
            tag = self._fade_ring[self._log_counter % len(self._fade_ring)]
            self.log_box.configure(state="normal")
            self.log_box.insert("end", f"{line}\n", (level, tag))
            self.log_box.configure(state="disabled")
            self.log_box.see("end")
            final = T.ACTIVE.get(self.LOG_COLORS.get(level, "TEXT_DIM"), T.TEXT_DIM)
            self.log_box.after(300, lambda: self._settle_tag(tag, final))
        try:
            write()
        except tk.TclError:
            pass

    def _rebuild_log(self) -> None:
        try:
            self.log_box.configure(state="normal")
            self.log_box.delete("1.0", "end")
            for level, message, cat, stamp in self._log_entries:
                if self._log_filter and cat != self._log_filter:
                    continue
                line = f"[{stamp}] {message}" if stamp else message
                self.log_box.insert("end", f"{line}\n", (level,))
            self.log_box.configure(state="disabled")
            self.log_box.see("end")
        except tk.TclError:
            pass

    def _settle_tag(self, tag: str, color: str) -> None:
        try:
            self.log_box.tag_configure(tag, foreground=color)
        except tk.TclError:
            pass

    def _clear_log(self, _=None) -> None:
        self._log_entries.clear()
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

    def status(self, text: str, level: str = "dim") -> None:
        color = {"ok": T.SUCCESS, "warn": T.WARN, "error": T.DANGER,
                 "accent": T.ACCENT_BRIGHT}.get(level, T.TEXT_DIM)
        self.status_label.configure(text=text)
        self.anim.tween_color("status_fade", self.status_label.cget("fg"), color, 200,
                              lambda c: self.status_label.configure(fg=c))

    # ------------------------------------------------------------------
    # token validation
    # ------------------------------------------------------------------
    def _on_validate(self) -> None:
        if self._validating:
            return
        token = self.token_var.get().strip()
        if not token:
            self.log("warn", "Token cannot be empty.")
            return
        self._validating = True
        self.validate_btn.set_text("VALIDATING")
        self.validate_btn.set_enabled(False)
        self.status("Validating token\u2026", "accent")
        self.api.set_token(token, self.bot_btn._active)

        def task():
            try:
                user = self.api.me()
                if user:
                    self.bridge.post(lambda: self._on_valid(user))
                else:
                    self.bridge.post(self._on_invalid)
            except Exception as exc:
                self.bridge.post(lambda: self.log("error", f"Validation failed: {exc}"))
                self.bridge.post(self._reset_validate)
        threading.Thread(target=task, daemon=True).start()

    def _on_valid(self, user: dict) -> None:
        self.user = user
        name = user.get("global_name") or user.get("username") or "user"
        tag = user.get("discriminator")
        handle = f"{name}#{tag}" if tag and tag != "0" else name
        self.user_label.configure(text=f"Logged in as {handle}", fg=T.SUCCESS)
        self.log("ok", f"Authenticated: {handle}")
        self.status("Loading servers\u2026", "accent")
        self._load_guilds()

    def _on_invalid(self) -> None:
        self.user = None
        self.user_label.configure(text="Token is not valid", fg=T.DANGER)
        self.log("error", "Token invalid.")
        self.status("Token invalid.", "error")
        self._reset_validate()

    def _reset_validate(self) -> None:
        self._validating = False
        self.validate_btn.set_text("VALIDATE")
        self.validate_btn.set_enabled(True)

    def _load_guilds(self) -> None:
        def task():
            try:
                guilds = self.api.guilds()
                self.bridge.post(lambda: self._populate_guilds(guilds))
            except Exception as exc:
                self.bridge.post(lambda: self.log("error", f"Failed to load servers: {exc}"))
                self.bridge.post(self._reset_validate)
        threading.Thread(target=task, daemon=True).start()

    def _on_refresh(self, _=None) -> None:
        if not self.user:
            self.log("warn", "Validate a token first.")
            return
        self.log("info", "Fetching servers")
        self._load_guilds()

    def _populate_guilds(self, guilds: list) -> None:
        self.guilds = [g for g in guilds if isinstance(g, dict) and g.get("id")]
        for row in self._server_rows:
            row["frame"].destroy()
        self._server_rows.clear()
        if self._server_empty.winfo_exists():
            self._server_empty.pack_forget()
        if not self.guilds:
            self._server_empty.configure(text="No servers returned for this token.")
            self._server_empty.pack(fill="x")
        self.log("ok", f"Loaded {len(self.guilds)} servers.")
        self.status(f"{len(self.guilds)} servers loaded", "ok")
        for guild in self.guilds[:300]:
            self._server_rows.append(self._make_server_row(guild))
        self._reset_validate()

    def _make_server_row(self, guild: dict) -> dict:
        frame = tk.Frame(self.server_inner, bg=T.BG2, highlightthickness=0)
        frame.pack(fill="x", padx=2, pady=1)
        name = tk.Label(frame, text=(guild.get("name") or "?")[:34], font=T.font_small,
                        bg=T.BG2, fg=T.TEXT, anchor="w")
        name.pack(side="left", padx=(8, 0))
        sid = tk.Label(frame, text=guild.get("id", ""), font=T.font_mono_sm,
                       bg=T.BG2, fg=T.TEXT_MUTED, anchor="w")
        sid.pack(side="left", padx=(8, 0))
        to_btn = tk.Label(frame, text="TO", font=T.font_tiny, bg=T.BG3, fg=T.TEXT_DIM,
                          padx=7, pady=1, cursor="hand2")
        to_btn.pack(side="right", padx=(4, 6))
        from_btn = tk.Label(frame, text="FROM", font=T.font_tiny, bg=T.BG3, fg=T.TEXT_DIM,
                            padx=7, pady=1, cursor="hand2")
        from_btn.pack(side="right")
        row = {"frame": frame, "name": name, "id": sid, "from": from_btn, "to": to_btn,
               "guild": guild}
        gid = guild["id"]

        def hover(on: bool) -> None:
            target = T.BG4 if on else T.BG2
            key = f"row{id(frame)}"
            self.anim.tween_color(key, frame.cget("bg"), target, 110,
                                  lambda c: (frame.configure(bg=c), name.configure(bg=c),
                                             sid.configure(bg=c)))

        from_btn.bind("<Button-1>", lambda e: self._use_as_source(gid))
        to_btn.bind("<Button-1>", lambda e: self._use_as_target(gid))
        for widget in (frame, name, sid):
            widget.bind("<Button-1>", lambda e: self._use_as_source(gid))
            widget.bind("<Enter>", lambda e: hover(True))
            widget.bind("<Leave>", lambda e: hover(False))
            widget.bind("<MouseWheel>", self._server_wheel)
        for btn in (from_btn, to_btn):
            btn.bind("<Enter>", lambda e, b=btn: b.configure(bg=T.ACCENT_DIM, fg=T.TEXT_BRIGHT))
            btn.bind("<Leave>", lambda e, b=btn: b.configure(bg=T.BG3, fg=T.TEXT_DIM))
            btn.bind("<MouseWheel>", self._server_wheel)
        return row

    def _use_as_source(self, gid: str) -> None:
        self._active_source = gid
        self.source_var.set(gid)
        self._paint_row_state()

    def _use_as_target(self, gid: str) -> None:
        self._active_target = gid
        self.target_var.set(gid)
        self._paint_row_state()

    def _paint_row_state(self) -> None:
        for row in self._server_rows:
            gid = row["guild"]["id"]
            color = T.ACCENT_BRIGHT if gid == self._active_source else (
                T.WARN if gid == self._active_target else T.TEXT)
            row["name"].configure(fg=color)

    # ------------------------------------------------------------------
    # cloning
    # ------------------------------------------------------------------
    def _on_start_click(self) -> None:
        if self._cloning:
            return
        if not self.user:
            self.log("warn", "Enter and validate your token first.")
            self.status("Validate a token first.", "warn")
            return
        source = self.source_var.get().strip()
        target = self.target_var.get().strip()
        if not source or not target:
            self.log("warn", "Fill in both Source and Target Server IDs.")
            return
        if not (source.isdigit() and target.isdigit()):
            self.log("warn", "Server IDs must be numeric.")
            return
        if source == target:
            self.log("warn", "Source and Target cannot be the same.")
            return

        name = next((g.get("name") for g in self.guilds if g.get("id") == target), target)
        dialog = CloneOptionsDialog(self, f"Target: {name}  \u00b7  {target}")
        self.wait_window(dialog)
        if not dialog.result:
            self.log("dim", "Clone cancelled.")
            return
        self._start_clone(source, target, dialog.result)

    def _start_clone(self, source: str, target: str, opts: dict) -> None:
        self._cloning = True
        self.stop_event = threading.Event()
        self.clone_bar.set_cloning(True)
        self.clone_bar.set_progress(0, 100)
        self.status("Cloning in progress\u2026", "accent")
        self.log("accent", "Clone started")
        self.validate_btn.set_enabled(False)

        def ui_log(level: str, message: str, cat: str = "general") -> None:
            self.bridge.post(lambda: self.log(level, message, cat))

        def ui_progress(done: int, total: int) -> None:
            self.bridge.post(lambda: self.clone_bar.set_progress(done, total))

        def task():
            engine = CloneEngine(self.api, ui_log, ui_progress, self.stop_event)
            try:
                engine.run(source, target, opts)
                self.bridge.post(lambda: self._finish_clone("Clone completed successfully.", "ok"))
            except Stopped:
                self.bridge.post(lambda: self._finish_clone("Clone stopped by user.", "warn"))
            except DiscordError as exc:
                msg = f"Error: {exc.status} {exc.message}".strip()
                self.bridge.post(lambda: self._finish_clone(msg, "error"))
            except Exception as exc:
                self.bridge.post(lambda: self._finish_clone(f"Error: {exc}", "error"))

        threading.Thread(target=task, daemon=True).start()

    def _finish_clone(self, message: str, level: str) -> None:
        self._cloning = False
        self.clone_bar.set_cloning(False)
        self.validate_btn.set_enabled(True)
        self.log("success" if level == "ok" else level, message)
        self.status(message, level)

    def _on_stop(self) -> None:
        if not self._cloning:
            return
        self.stop_event.set()
        self.clone_bar.set_stopping()
        self.log("warn", "Stop requested \u2014 finishing current step")
        self.status("Stopping\u2026", "warn")

    # ------------------------------------------------------------------
    # lifecycle
    # ------------------------------------------------------------------
    def _apply_window_icon(self) -> None:
        for name in ("window_32.png", "logo_64.png"):
            icon_path = resource_path(os.path.join("assets", name))
            if not os.path.exists(icon_path):
                continue
            try:
                self._icon_img = tk.PhotoImage(file=icon_path)
                self.iconphoto(True, self._icon_img)
                return
            except tk.TclError:
                continue

    def _on_close(self) -> None:
        self.stop_event.set()
        try:
            self.anim.stop_all()
        except Exception:
            pass
        try:
            self.bridge.stop()
        except Exception:
            pass
        try:
            self.api.close()
        except Exception:
            pass
        # End the event loop first, then tear the widget tree down. destroy()
        # alone can raise mid-walk, so both calls are guarded.
        try:
            self.quit()
        except tk.TclError:
            pass
        try:
            self.destroy()
        except tk.TclError:
            pass


def run() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    app = App()
    app.mainloop()
