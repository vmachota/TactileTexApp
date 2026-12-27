"""Výpočet výšek v milimetrech."""
from dataclasses import dataclass

import numpy as np

from . import textures


@dataclass
class ClassStyle:
    height_mm: float = 0.0
    texture_path: str = ""
    texture_height_mm: float = 0.3
    pattern_size_mm: float = 5.0
    angle: float = 0.0
    invert: bool = False


def build(labels, styles, px_per_mm, y_offset=0, x_offset=0):
    """Výška = výška skupiny + textura (0..1) * výška textury."""
    heights = np.zeros(labels.shape, np.float32)
    for index, style in enumerate(styles):
        ys, xs = np.nonzero(labels == index)
        values = np.full(len(ys), style.height_mm, np.float32)
        if style.texture_path:
            width_px = max(1, round(style.pattern_size_mm * px_per_mm))
            tile = textures.load_tile(style.texture_path, width_px, style.invert)
            values += textures.sample(tile, ys + y_offset, xs + x_offset, style.angle) * style.texture_height_mm
        heights[ys, xs] = values
    return heights