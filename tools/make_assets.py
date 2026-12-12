r"""Regenerate app assets (transparent PNGs + ICO) from a source image.

Usage:
    python tools/make_assets.py path/to/logo.jpg

Produces in assets\:
    logo_56.png / logo_64.png / logo_128.png   (luminance-keyed, transparent)
    i9xy.ico                                   (16..256 multi-size icon)
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"


def key_black(img: Image.Image) -> Image.Image:
    """Turn a black background into alpha and lift the silver into a clean mark.

    Luminance (autocontrasted) becomes alpha; the colour is a neutral silver, so
    the logo reads the same on every dark palette.
    """
    lum = ImageOps.autocontrast(img.convert("L"), cutoff=0)
    alpha = lum.point(lambda v: min(255, int((v / 255) ** 0.80 * 255 * 1.15)))
    silver = Image.new("RGB", img.size, (235, 235, 240))
    return Image.merge("RGBA", (*silver.split(), alpha))


def square(img: Image.Image, size: int, margin: float = 0.0) -> Image.Image:
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    inner = int(size * (1 - margin * 2))
    scaled = img.copy()
    scaled.thumbnail((inner, inner), Image.LANCZOS)
    canvas.paste(scaled, ((size - scaled.width) // 2, (size - scaled.height) // 2), scaled)
    return canvas


def brighten(img: Image.Image, gamma: float = 0.62, gain: float = 1.30) -> Image.Image:
    """Lift the alpha so thin strokes hold up at small render sizes."""
    alpha = img.getchannel("A").point(lambda v: min(255, int((v / 255) ** gamma * 255 * gain)))
    return Image.merge("RGBA", (*img.convert("RGB").split(), alpha))


def simple_eye(size: int) -> Image.Image:
    """Minimal eye glyph for 16/24/32 px, where the ornate art turns to noise."""
    s = 512
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    col = (238, 238, 244, 255)
    cx, cy = s / 2, s / 2
    w, h = s * 0.86, s * 0.34
    n = 120
    top = [(cx - w / 2 + w * i / n, cy - h * math.sin(math.pi * i / n)) for i in range(n + 1)]
    bot = [(cx - w / 2 + w * i / n, cy + h * 0.86 * math.sin(math.pi * i / n)) for i in range(n + 1)][::-1]
    pts = top + bot
    d.line(pts + [pts[0]], fill=col, width=int(s * 0.11), joint="curve")
    r = s * 0.13
    d.ellipse((cx - r * 1.15, cy - r, cx + r * 1.15, cy + r), fill=col)
    return im.resize((size, size), Image.LANCZOS)


def icon_frame(img: Image.Image, size: int) -> Image.Image:
    if size <= 32:
        return simple_eye(size)
    margin = 0.02 if size <= 48 else 0.05
    return square(img, size, margin)


def main() -> None:
    if len(sys.argv) < 2:
        print("usage: python tools/make_assets.py path\\to\\logo.jpg")
        raise SystemExit(2)
    src = Path(sys.argv[1])
    if not src.exists():
        print(f"no such file: {src}")
        raise SystemExit(2)
    img = key_black(Image.open(src))
    small = brighten(img)
    ASSETS.mkdir(exist_ok=True)

    for size, margin in ((24, 0.0), (32, 0.0), (40, 0.0), (56, 0.0), (64, 0.0), (128, 0.0)):
        source = small if size <= 48 else img
        square(source, size, margin).save(ASSETS / f"logo_{size}.png")

    simple_eye(32).save(ASSETS / "window_32.png")

    icon_sizes = [256, 128, 64, 48, 32, 24, 16]
    frames = [icon_frame(img, s) for s in icon_sizes]
    frames[0].save(ASSETS / "i9xy.ico", format="ICO", sizes=[(s, s) for s in icon_sizes],
                   append_images=frames[1:])
    print("wrote:", ", ".join(p.name for p in sorted(ASSETS.iterdir())))


if __name__ == "__main__":
    main()
