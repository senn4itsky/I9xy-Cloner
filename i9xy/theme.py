"""I9xy Cloner — theme system.

Every colour, corner radius and font the UI uses lives here. Change values in
PALETTES and the whole app follows. Switch the active palette with the
I9XY_THEME environment variable or by editing DEFAULT_PALETTE.

Palettes may override any font via their "FONTS" key; the override only applies
while that palette is active.

Optional keys a palette may set:
    ACCENT_FG   text colour that sits on ACCENT / ACCENT_BRIGHT fills
    TITLE       wordmark string the header typewriter prints
    GRID        1 = hairline vertical grid in the header
    LOG_TIME    1 = timestamp every activity line

Usage elsewhere:  from . import theme as T   ->   T.BG, T.ACCENT, T.font_title ...
"""

from __future__ import annotations

import os

# --------------------------------------------------------------------------
# Fonts — (family, size, style)
# --------------------------------------------------------------------------
FONTS_BASE = {
    "font_title":  ("Segoe UI", 26, "bold"),
    "font_sub":    ("Segoe UI", 11),
    "font_label":  ("Segoe UI", 10, "bold"),
    "font_bold":   ("Segoe UI", 11, "bold"),
    "font_small":  ("Segoe UI", 9),
    "font_tiny":   ("Segoe UI", 8),
    "font_mono":   ("Consolas", 10),
    "font_mono_sm": ("Consolas", 9),
    "font_btn":    ("Segoe UI", 12, "bold"),
    "font_btn_sm": ("Segoe UI", 9, "bold"),
}
FONTS: dict = dict(FONTS_BASE)

# --------------------------------------------------------------------------
# Palettes — the reskin surface. Same keys in every palette.
# RADIUS_* are pixel corner radii; GRID=1 adds a console-style hairline grid
# to the header. FONTS is optional and replaces entries from FONTS_BASE.
# --------------------------------------------------------------------------
PALETTES = {
    # soft graphite field, sunken near-black wells, near-white CTA.
    # catches the lazy.so register: low contrast, big air, serif display.
    "lazy": {
        "BG": "#27282d", "BG2": "#1a1b1f", "BG3": "#131416", "BG4": "#303138",
        "BORDER": "#3a3c44", "BORDER_SOFT": "#33353c",
        "ACCENT": "#e2e2de", "ACCENT_BRIGHT": "#ffffff",
        "ACCENT_FG": "#131416",
        "ACCENT_DIM": "#3d3e46", "ACCENT_GLOW": "#4a4b54",
        "ALT": "#b8b8b8", "ALT_DIM": "#2b2c32",
        "TEXT": "#e0e0e0", "TEXT_DIM": "#8a8c93", "TEXT_MUTED": "#62646a",
        "TEXT_BRIGHT": "#ffffff",
        "SUCCESS": "#9ed3a8", "WARN": "#d9b070", "INFO": "#8ab4d6", "DANGER": "#d98d8d",
        "TITLE": "I9xy Cloner",
        "RADIUS_LG": 10, "RADIUS_SM": 4, "RADIUS_TAG": 8, "RADIUS_BAR": 10,
        "GRID": 0, "LOG_TIME": 0,
        "FONTS": {
            "font_title":  ("Sitka Display", 30),
            "font_sub":    ("Segoe UI", 10),
            "font_label":  ("Segoe UI", 8, "bold"),
            "font_bold":   ("Segoe UI", 10, "bold"),
            "font_small":  ("Segoe UI", 9),
            "font_tiny":   ("Segoe UI", 8, "bold"),
            "font_mono":   ("Consolas", 10),
            "font_mono_sm": ("Consolas", 9),
            "font_btn":    ("Segoe UI", 11, "bold"),
            "font_btn_sm": ("Segoe UI", 8, "bold"),
        },
    },
    # graphite + ember, squared hairlines, console type
    "obsidian": {
        "BG": "#0b0b0d", "BG2": "#111114", "BG3": "#17171b", "BG4": "#1e1e23",
        "BORDER": "#2a2a30", "BORDER_SOFT": "#1f1f24",
        "ACCENT": "#c2410c", "ACCENT_BRIGHT": "#ff6b35",
        "ACCENT_FG": "#fafafa",
        "ACCENT_DIM": "#38150a", "ACCENT_GLOW": "#7c2d12",
        "ALT": "#9aa0a6", "ALT_DIM": "#222226",
        "TEXT": "#d4d4d8", "TEXT_DIM": "#8b8b93", "TEXT_MUTED": "#52525b",
        "TEXT_BRIGHT": "#fafafa",
        "SUCCESS": "#4ade80", "WARN": "#f59e0b", "INFO": "#60a5fa", "DANGER": "#f87171",
        "TITLE": "I9XY CLONER",
        "RADIUS_LG": 0, "RADIUS_SM": 0, "RADIUS_TAG": 0, "RADIUS_BAR": 2,
        "GRID": 1, "LOG_TIME": 1,
        "FONTS": {
            "font_title":  ("Consolas", 25, "bold"),
            "font_sub":    ("Consolas", 10),
            "font_label":  ("Consolas", 9, "bold"),
            "font_bold":   ("Consolas", 10, "bold"),
            "font_small":  ("Segoe UI", 9),
            "font_tiny":   ("Consolas", 8, "bold"),
            "font_mono":   ("Consolas", 10),
            "font_mono_sm": ("Consolas", 9),
            "font_btn":    ("Consolas", 12, "bold"),
            "font_btn_sm": ("Consolas", 9, "bold"),
        },
    },
    "crimson": {
        "BG": "#0d0d0f", "BG2": "#131318", "BG3": "#1a1a22", "BG4": "#1f1f28",
        "BORDER": "#2a0f0f", "BORDER_SOFT": "#252530",
        "ACCENT": "#c0392b", "ACCENT_BRIGHT": "#e74c3c",
        "ACCENT_FG": "#f0f0ff",
        "ACCENT_DIM": "#5a1818", "ACCENT_GLOW": "#8b0000",
        "ALT": "#00d4aa", "ALT_DIM": "#0a2e27",
        "TEXT": "#dddde8", "TEXT_DIM": "#8a8a9a", "TEXT_MUTED": "#4a4a58",
        "TEXT_BRIGHT": "#f0f0ff",
        "SUCCESS": "#2ecc71", "WARN": "#f39c12", "INFO": "#3498db", "DANGER": "#e74c3c",
        "TITLE": "I9XY CLONER",
        "RADIUS_LG": 9, "RADIUS_SM": 4, "RADIUS_TAG": 9, "RADIUS_BAR": 12,
        "GRID": 0, "LOG_TIME": 0,
    },
    "midnight": {
        "BG": "#0a0d14", "BG2": "#0f1420", "BG3": "#151c2b", "BG4": "#1b2436",
        "BORDER": "#12203a", "BORDER_SOFT": "#1e2a40",
        "ACCENT": "#2f6fed", "ACCENT_BRIGHT": "#4a8bff",
        "ACCENT_FG": "#f4f8ff",
        "ACCENT_DIM": "#15294f", "ACCENT_GLOW": "#0b2a6b",
        "ALT": "#22d3ee", "ALT_DIM": "#0a2b33",
        "TEXT": "#dbe3f0", "TEXT_DIM": "#8b97ad", "TEXT_MUTED": "#4a5568",
        "TEXT_BRIGHT": "#f4f8ff",
        "SUCCESS": "#34d399", "WARN": "#fbbf24", "INFO": "#60a5fa", "DANGER": "#f87171",
        "TITLE": "I9XY CLONER",
        "RADIUS_LG": 10, "RADIUS_SM": 4, "RADIUS_TAG": 9, "RADIUS_BAR": 12,
        "GRID": 0, "LOG_TIME": 0,
    },
    "toxic": {
        "BG": "#0b0f0c", "BG2": "#101711", "BG3": "#161f18", "BG4": "#1c281e",
        "BORDER": "#12260f", "BORDER_SOFT": "#22321f",
        "ACCENT": "#3fa34d", "ACCENT_BRIGHT": "#57c46a",
        "ACCENT_FG": "#0b0f0c",
        "ACCENT_DIM": "#1a3a1f", "ACCENT_GLOW": "#14521c",
        "ALT": "#b6e34b", "ALT_DIM": "#2a3310",
        "TEXT": "#dfe8df", "TEXT_DIM": "#93a394", "TEXT_MUTED": "#4c5a4d",
        "TEXT_BRIGHT": "#f2fff3",
        "SUCCESS": "#41c26b", "WARN": "#e8b93f", "INFO": "#5aa9e6", "DANGER": "#e56060",
        "TITLE": "I9XY CLONER",
        "RADIUS_LG": 8, "RADIUS_SM": 4, "RADIUS_TAG": 9, "RADIUS_BAR": 12,
        "GRID": 0, "LOG_TIME": 0,
    },
    "violet": {
        "BG": "#0d0a12", "BG2": "#14101c", "BG3": "#1c1626", "BG4": "#241c30",
        "BORDER": "#241436", "BORDER_SOFT": "#2e2440",
        "ACCENT": "#8b5cf6", "ACCENT_BRIGHT": "#a78bfa",
        "ACCENT_FG": "#f8f4ff",
        "ACCENT_DIM": "#2e1f52", "ACCENT_GLOW": "#4c1d95",
        "ALT": "#f472b6", "ALT_DIM": "#3a1029",
        "TEXT": "#e6e0f0", "TEXT_DIM": "#9b90ad", "TEXT_MUTED": "#564c66",
        "TEXT_BRIGHT": "#f8f4ff",
        "SUCCESS": "#4ade80", "WARN": "#fbbf24", "INFO": "#7dd3fc", "DANGER": "#fb7185",
        "TITLE": "I9XY CLONER",
        "RADIUS_LG": 12, "RADIUS_SM": 5, "RADIUS_TAG": 9, "RADIUS_BAR": 14,
        "GRID": 0, "LOG_TIME": 0,
    },
}

DEFAULT_PALETTE = "lazy"

ACTIVE: dict = {}
name: str = DEFAULT_PALETTE


def load(palette: str | None = None) -> str:
    """Activate a palette by name (falls back to DEFAULT_PALETTE)."""
    global ACTIVE, FONTS, name
    palette = palette or os.environ.get("I9XY_THEME") or DEFAULT_PALETTE
    if palette not in PALETTES:
        palette = DEFAULT_PALETTE
    source = PALETTES[palette]
    ACTIVE = {k: v for k, v in source.items() if k != "FONTS"}
    FONTS = dict(FONTS_BASE)
    FONTS.update(source.get("FONTS", {}))
    name = palette
    return name


def __getattr__(attr: str):
    # PEP 562: lets callers do T.BG / T.font_title while keeping one source of truth.
    if attr in ACTIVE:
        return ACTIVE[attr]
    if attr in FONTS:
        return FONTS[attr]
    raise AttributeError(attr)


load()
