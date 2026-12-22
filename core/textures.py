"""Načtení textury a její opakování přes plochu."""
import io
from functools import lru_cache
from pathlib import Path

import numpy as np
import resvg_py
from PIL import Image


@lru_cache(maxsize=32)
def load_tile(path, width_px, invert=False):
    """Vrátí jeden vzor jako pole 0..1 (bílá = nejvýš, průhledná = 0)."""
    if Path(path).suffix.lower() == ".svg":
        svg = Path(path).read_text(encoding="utf-8-sig")
        png = resvg_py.svg_to_bytes(svg_string=svg, width=width_px)
        source = io.BytesIO(bytes(png))
    else:
        source = path
    with Image.open(source) as im:
        height_px = max(1, round(width_px * im.height / im.width))
        if im.mode.startswith("I"):  # 16bit šedá
            gray = np.array(im, np.float32) / 65535
            gray = np.array(Image.fromarray(gray).resize((width_px, height_px)))
            alpha = 1
        else:
            la = np.array(im.convert("RGBA").resize((width_px, height_px))
                          .convert("LA"), np.float32) / 255
            gray, alpha = la[..., 0], la[..., 1]
    if invert:
        gray = 1 - gray
    alpha = np.broadcast_to(alpha, gray.shape)
    visible = gray[alpha > 0.5]
    # roztažení na plný rozsah, aby výška textury odpovídala zadaným mm
    if visible.size and visible.max() - visible.min() > 1e-6:
        gray = np.clip((gray - visible.min()) / (visible.max() - visible.min()), 0, 1)
    return gray * alpha


def sample(tile, ys, xs, angle_deg):
    """Hodnoty opakované a natočené textury v zadaných pixelech."""
    a = np.radians(angle_deg)
    u = np.floor(xs * np.cos(a) + ys * np.sin(a) + 0.5).astype(np.int64)
    v = np.floor(ys * np.cos(a) - xs * np.sin(a) + 0.5).astype(np.int64)
    return tile[v % tile.shape[0], u % tile.shape[1]]