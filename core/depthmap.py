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


def build(stack, styles, px_per_mm, y_offset=0, x_offset=0, base_mode="visible", lookup=None, zrank=None):
    """Výška v každém pixelu: základ (bez prvku základu 0), k němu se přičtou prvky "add", odečtou prvky
    "subtract" a výsledek se zdola omezí na 0. Prvky "ignore" se nepočítají. Stejná skupina se v jednom
    pixelu přičte nebo odečte nejvýš jednou.
    Základ určuje base_mode: "visible" = prvek základu, který je nahoře (podle zrank), "highest" = nejvyšší
    výška ze všech prvků základu. stack = pole, nebo seznam polí (průchody) s čísly prvků; lookup převádí
    číslo prvku na číslo skupiny (styly), zrank je pořadí prvků nad sebou. Bez nich jsou čísla prvků
    čísly skupin a nahoře je prvek z pozdějšího pole."""
    if isinstance(stack, np.ndarray):
        stack = [stack]
    shape = stack[0].shape
    base, delta = np.zeros(shape, np.float32), np.zeros(shape, np.float32)
    best_order = np.full(shape, -1, np.int32)
    heights = np.array([s.height_mm for s in styles] + [0.0], np.float32)  # poslední = bez prvku (-1)
    ops = np.array([OPERATIONS[s.operation] for s in styles] + [-1], np.int8)
    group_of = None if lookup is None else np.append(lookup, -1)
    order_of = None if zrank is None else np.append(zrank, -1)
    seen = []
    for labels in stack:
        groups = labels if group_of is None else group_of[labels]
        values = heights[groups]
        for index, style in enumerate(styles):
            if not style.texture_path:
                continue
            ys, xs = np.nonzero(groups == index)
            if len(ys) == 0:
                continue
            width_px = max(1, round(style.pattern_size_mm * px_per_mm))
            tile = textures.load_tile(style.texture_path, width_px, style.invert)
            values[ys, xs] += textures.sample(tile, ys + y_offset, xs + x_offset,
                                              style.angle) * style.texture_height_mm
        op = ops[groups]
        basic = op == 0
        if base_mode == "highest":
            base[basic] = np.maximum(base[basic], values[basic])
        else:
            if order_of is None:
                take = basic
            else:
                order = order_of[labels]
                take = basic & (order > best_order)
                best_order[take] = order[take]
            base[take] = values[take]
        repeated = np.zeros(shape, bool)  # stejná skupina už byla v jiném průchodu
        for lower in seen:
            repeated |= lower == groups
        seen.append(groups)
        add, subtract = (op == 1) & ~repeated, (op == 2) & ~repeated
        delta[add] += values[add]
        delta[subtract] -= values[subtract]
    return np.maximum(base + delta, 0)