"""Výpočet výšek v milimetrech."""
from dataclasses import dataclass

import numpy as np

from . import textures

OPERATIONS = {"visible": 0, "add": 1, "subtract": 2}


@dataclass
class ClassStyle:
    height_mm: float = 0.0
    texture_path: str = ""
    texture_height_mm: float = 0.3
    pattern_size_mm: float = 5.0
    angle: float = 0.0
    invert: bool = False
    operation: str = "visible"  # visible = základ, add = přičíst, subtract = odečíst


def build(stack, styles, px_per_mm, y_offset=0, x_offset=0):
    """Výška v každém pixelu: základ podle viditelného prvku (bez něj 0), k němu se přičtou prvky
    "add", odečtou prvky "subtract" a výsledek se zdola omezí na 0.
    stack = pole skupin, nebo seznam polí (vrstvy odspodu nahoru). Uvnitř vrstvy platí horní prvek,
    mezi vrstvami se přičítá a odečítá."""
    if isinstance(stack, np.ndarray):
        stack = [stack]
    base = np.zeros(stack[0].shape, np.float32)
    delta = np.zeros(stack[0].shape, np.float32)
    heights = np.array([s.height_mm for s in styles] + [0.0], np.float32)  # poslední = bez prvku (-1)
    ops = np.array([OPERATIONS[s.operation] for s in styles] + [-1], np.int8)
    for labels in stack:
        values = heights[labels]
        for index, style in enumerate(styles):
            if not style.texture_path:
                continue
            ys, xs = np.nonzero(labels == index)
            if len(ys) == 0:
                continue
            width_px = max(1, round(style.pattern_size_mm * px_per_mm))
            tile = textures.load_tile(style.texture_path, width_px, style.invert)
            values[ys, xs] += textures.sample(tile, ys + y_offset, xs + x_offset,
                                              style.angle) * style.texture_height_mm
        op = ops[labels]
        visible = op == 0
        base[visible] = values[visible]
        add, subtract = op == 1, op == 2
        delta[add] += values[add]
        delta[subtract] -= values[subtract]
    return np.maximum(base + delta, 0)