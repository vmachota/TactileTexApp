"""Výpočet výšek v milimetrech."""
from dataclasses import dataclass

import numpy as np

from . import textures

OPERATIONS = {"base": 0, "add": 1, "subtract": 2, "ignore": 3}


@dataclass
class ClassStyle:
    height_mm: float = 0.0
    texture_path: str = ""
    texture_height_mm: float = 0.3
    pattern_size_mm: float = 5.0
    angle: float = 0.0
    invert: bool = False
    operation: str = "base"  # base = základ, add = přičíst, subtract = odečíst, ignore = nic


def build(stack, styles, px_per_mm, y_offset=0, x_offset=0, base_mode="visible"):
    """Výška v každém pixelu: základ (bez prvku základu 0), k němu se přičtou prvky
    "add", odečtou prvky "subtract" a výsledek se zdola omezí na 0. Prvky "ignore" se nepočítají.
    Stejná skupina se v jednom pixelu přičte nebo odečte nejvýš jednou, i když je ve více vrstvách.
    Základ určuje base_mode: "visible" = viditelný (nejvyšší vrstva) prvek základu, "highest" = nejvyšší
    výška ze všech prvků základu. stack = pole skupin, nebo seznam polí (vrstvy odspodu nahoru).
    Uvnitř vrstvy platí horní prvek, mezi vrstvami se přičítá a odečítá."""
    if isinstance(stack, np.ndarray):
        stack = [stack]
    base = np.zeros(stack[0].shape, np.float32)
    delta = np.zeros(stack[0].shape, np.float32)
    heights = np.array([s.height_mm for s in styles] + [0.0], np.float32)  # poslední = bez prvku (-1)
    ops = np.array([OPERATIONS[s.operation] for s in styles] + [-1], np.int8)
    for k, labels in enumerate(stack):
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
        basic = op == 0
        if base_mode == "highest":
            base[basic] = np.maximum(base[basic], values[basic])
        else:
            base[basic] = values[basic]
        repeated = np.zeros(labels.shape, bool)  # stejná skupina už byla v nižší vrstvě
        for lower in stack[:k]:
            repeated |= lower == labels
        add, subtract = (op == 1) & ~repeated, (op == 2) & ~repeated
        delta[add] += values[add]
        delta[subtract] -= values[subtract]
    return np.maximum(base + delta, 0)