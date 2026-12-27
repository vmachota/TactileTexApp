"""SVG jako vektorový zdroj: strom prvků, vykreslení barev a identifikátorů prvků."""
import io
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import resvg_py
from PIL import Image, ImageColor

from .styles import StyleTree

SVG, SERIF = "http://www.w3.org/2000/svg", "http://www.serif.com/"
for _prefix, _uri in (("", SVG), ("xlink", "http://www.w3.org/1999/xlink"), ("serif", SERIF)):
    ET.register_namespace(_prefix, _uri)

PX = 25.4 / 96
UNITS = {"mm": 1, "cm": 10, "in": 25.4, "pt": 25.4 / 72, "pc": 25.4 / 6, "px": PX, "": PX}
ROOT = re.compile(r"<svg\b[^>]*>", re.S)
ATTR = re.compile(r"""([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
COLOR = re.compile(r"(?:fill|stroke)\s*[:=]\s*[\"']?\s*(#[0-9a-fA-F]{3,8}|rgba?\([^)]*\)|[a-zA-Z]+)")
SHAPES = {"rect", "circle", "ellipse", "path", "polygon", "polyline", "line", "text"}
SKIP = {"defs", "clipPath", "mask", "pattern", "symbol", "style", "title", "desc", "metadata",
        "linearGradient", "radialGradient", "filter", "marker"}
NAMES = {"rect": "Rectangle", "use": "Image", "image": "Image", "g": "Group"}
NO_PAINT = ("none", "transparent")


def _mm(value):
    m = re.fullmatch(r"\s*([\d.]+)\s*([a-z%]*)\s*", value or "")
    return None if not m or m.group(2) == "%" else float(m.group(1)) * UNITS.get(m.group(2), PX)


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _style(el):
    d = {}
    for part in el.get("style", "").split(";"):
        k, _, v = part.partition(":")
        if k.strip():
            d[k.strip()] = v.strip()
    return d


def _paint(el, inherited):
    """Výplň a obrys prvku včetně zděděných hodnot."""
    own = {k: el.get(k) for k in ("fill", "stroke", "stroke-width") if el.get(k) is not None}
    own.update({k: v for k, v in _style(el).items() if k in ("fill", "stroke", "stroke-width")})
    return {**inherited, **own}


def _stroke_visible(paint):
    if paint["stroke"] in NO_PAINT:
        return False
    m = re.match(r"\s*([\d.]+)", paint["stroke-width"])
    return not m or float(m.group(1)) > 0


def _clean(el, paints=None):
    """Odstraní průhlednost a filtry a případně nastaví barvy výplně a obrysu."""
    d = _style(el)
    for k in ("fill", "stroke", "opacity", "fill-opacity", "stroke-opacity", "filter", "mask"):
        el.attrib.pop(k, None)
        d.pop(k, None)
    d["opacity"] = "1"
    d.update(paints or {})
    el.set("style", ";".join(f"{k}:{v}" for k, v in d.items()))


def _pack(rgb):
    """Barvy (..., 3+) do jednoho čísla 0xRRGGBB."""
    return (rgb[..., 0].astype(np.uint32) << 16) | (rgb[..., 1].astype(np.uint32) << 8) | rgb[..., 2]


def _hex(leaf_id):
    return "none" if leaf_id is None else "#%06x" % (leaf_id + 1)  # 0 = žádný prvek


class SvgSource:
    def __init__(self, path):
        self.text = Path(path).read_text(encoding="utf-8-sig")
        root = ROOT.search(self.text)
        if not root:
            raise ValueError("Soubor není platné SVG.")
        attrs = {m[1]: m[2] or m[3] for m in ATTR.finditer(root.group())}
        box = attrs.get("viewBox", "").replace(",", " ").split()
        w, h = _mm(attrs.get("width")), _mm(attrs.get("height"))
        if len(box) == 4:
            self.viewbox = tuple(map(float, box))
        elif w and h:
            self.viewbox = (0, 0, w / PX, h / PX)
        else:
            raise ValueError("SVG nemá rozměry (width/height nebo viewBox).")
        self.width_mm = w or self.viewbox[2] * PX
        self.height_mm = h or self.viewbox[3] * PX

        self._built = {}  # způsob skupin -> (strom stylů, identifikační kopie dokumentu)
        self.mode = "elements"  # "elements", "appearance" nebo "colors"
        self.palette = np.zeros((0, 3), np.uint8)
        self._use("elements")
        if not self.tree.leaves:
            raise ValueError("V SVG nebyly nalezeny žádné kreslené prvky.")

    def _use(self, mode):
        """Zvolí strom stylů a kopii dokumentu, kde má každá skupina vlastní jednobarevnou
        identifikační barvu; při prvním použití způsobu skupin je vytvoří."""
        if mode not in self._built:
            root = ET.fromstring(self.text)
            self.tree, self.flat, self._shared, self._order = StyleTree(), mode == "appearance", {}, []
            self._walk(root, self.tree.root, _paint(root, {"fill": "black", "stroke": "none",
                                                           "stroke-width": "1"}))
            self._built[mode] = (self.tree, ET.tostring(root, encoding="unicode"), self._order)
        self.tree, self.id_text, self._order = self._built[mode]

    def _leaf(self, name, parent, paint, fill, stroke, unique):
        """Uzel stromu pro prvek; při třídění podle vzhledu sdílejí uzel všechny prvky se stejným vzhledem."""
        if not self.flat:
            return self.tree.add(name, parent, fill=fill, stroke=stroke)
        key = unique or (paint["fill"] if fill else None, paint["stroke"] if stroke else None,
                         paint["stroke-width"] if stroke else None)
        if key not in self._shared:
            parts = ([paint["fill"]] if fill else []) + ([f"obrys {paint['stroke']}"] if stroke else [])
            self._shared[key] = self.tree.add(name if unique else ", ".join(parts), self.tree.root,
                                              fill=fill, stroke=stroke)
        return self._shared[key]

    def _walk(self, element, parent, inherited):
        for child in element:
            if not isinstance(child.tag, str) or _local(child.tag) in SKIP:
                continue
            tag = _local(child.tag)
            paint = _paint(child, inherited)
            base = child.get(f"{{{SERIF}}}id") or child.get("id") or NAMES.get(tag, tag.capitalize())
            if tag in ("g", "a"):
                _clean(child)
                if self.flat:  # podle vzhledu se struktura skupin nepoužije
                    self._walk(child, parent, paint)
                    continue
                node = self.tree.add(base, parent)
                self._walk(child, node, paint)
                if not node.children:
                    parent.children.remove(node)
                continue
            if tag in ("use", "image"):  # vložený obrázek = jedna plocha
                if not (child.get("width") and child.get("height")):
                    continue
                child.tag = f"{{{SVG}}}rect"
                for key in [k for k in child.attrib if k.endswith("href")]:
                    del child.attrib[key]
                fill, stroke = True, False
            elif tag in SHAPES:
                fill = tag != "line" and paint["fill"] not in NO_PAINT
                stroke = _stroke_visible(paint)
            else:
                continue
            if not (fill or stroke):
                continue
            node = self._leaf(base, parent, paint, fill, stroke, id(child) if tag in ("use", "image") else None)
            self._order.append((node.fill_id, node.stroke_id))  # pořadí kreslených prvků
            _clean(child, {"fill": _hex(node.fill_id), "stroke": _hex(node.stroke_id),
                           "fill-opacity": "1", "stroke-opacity": "1"})

    def _draw(self, text, width, total_height, y0, y1, x0=0, x1=None):
        """Obdélník [x0:x1, y0:y1] obrázku width × total_height, bez vyhlazení hran."""
        x1 = width if x1 is None else x1
        root = ROOT.search(text)
        vx, vy, vw, vh = self.viewbox
        region = (f"{vx + vw * x0 / width} {vy + vh * y0 / total_height} "
                  f"{vw * (x1 - x0) / width} {vh * (y1 - y0) / total_height}")
        tag = re.sub(r"""\s(?:width|height|viewBox|preserveAspectRatio)\s*=\s*(?:"[^"]*"|'[^']*')""",
                     "", root.group())
        tag = (tag[:-1].rstrip("/") + f' width="{x1 - x0}" height="{y1 - y0}" '
               f'viewBox="{region}" preserveAspectRatio="none">')
        svg = text[:root.start()] + tag + text[root.end():]
        png = resvg_py.svg_to_bytes(svg_string=svg, shape_rendering="crisp_edges",
                                    text_rendering="optimize_speed")
        return np.array(Image.open(io.BytesIO(bytes(png))).convert("RGBA"))

    def render(self, width, total_height, y0, y1):
        """Původní barvy (barevný výstup)."""
        return self._draw(self.text, width, total_height, y0, y1)

    def render_labels(self, width, total_height, y0, y1, x0=0, x1=None):
        """Číslo listu stromu stylů v každém pixelu, -1 = žádný prvek."""
        rgba = self._draw(self.id_text, width, total_height, y0, y1, x0, x1)
        packed = _pack(rgba)
        labels = packed.astype(np.int32) - 1
        labels[(rgba[..., 3] < 128) | (labels >= len(self.tree.leaves))] = -1
        return labels

    def rasters(self, width, height):
        """Barevný rastr a rastr prvků (číslo listu stromu 'elements', -1 = nic) v pracovním rozlišení."""
        self._use("elements")
        return self._draw(self.text, width, height, 0, height), self.render_labels(width, height, 0, height)

    def appearance_map(self):
        """Pro každý list stromu 'elements' číslo skupiny se stejným vzhledem."""
        self._use("elements")
        self._use("appearance")
        elements, appearance = self._built["elements"], self._built["appearance"]
        mapping = np.full(len(elements[0].leaves), -1, np.int32)
        for (e_fill, e_stroke), (a_fill, a_stroke) in zip(elements[2], appearance[2]):
            if e_fill is not None:
                mapping[e_fill] = a_fill
            if e_stroke is not None:
                mapping[e_stroke] = a_stroke
        return mapping

    def group_labels(self, mode, rgba, ids):
        """Skupiny pro zvolený způsob ("elements", "appearance", "colors") z hotových rastrů,
        bez dalšího vykreslování. Vrací (skupiny, typická barva každé skupiny)."""
        self.mode = mode
        if mode == "colors":
            labels = self._palette_groups(rgba)
        elif mode == "appearance":
            mapping = self.appearance_map()
            labels = np.where(ids >= 0, mapping[ids.clip(0)], -1).astype(np.int32)
            self._use("appearance")
        else:
            self._use("elements")
            labels = ids
        count = len(self.palette) if mode == "colors" else len(self.tree.leaves)
        return labels, self._mean_colors(labels, rgba, count)

    def _palette_groups(self, rgba):
        """Skupiny podle barev zapsaných v SVG (výplň a obrys); ostatní barvy se přiřadí nejbližší."""
        found = []
        for value in COLOR.findall(self.text):
            try:
                rgb = ImageColor.getrgb(value)[:3]
            except ValueError:
                continue  # none, url(...), currentColor
            if rgb not in found:
                found.append(rgb)
        if not found:
            raise ValueError("V SVG nebyly nalezeny žádné barvy.")
        self.palette = np.array(found, np.uint8)
        labels = self._by_palette(rgba)
        order = np.argsort(-np.bincount(labels[labels >= 0], minlength=len(found)))  # největší plocha první
        remap = np.empty(len(order), np.int32)
        remap[order] = np.arange(len(order))
        self.palette = self.palette[order]
        return np.where(labels >= 0, remap[labels.clip(0)], -1).astype(np.int32)

    @staticmethod
    def _mean_colors(labels, rgba, count):
        valid = labels >= 0
        index = labels[valid]
        counts = np.bincount(index, minlength=count)
        sums = [np.bincount(index, weights=rgba[..., c][valid], minlength=count) for c in range(3)]
        return [(np.array([s[i] / counts[i] for s in sums]) if counts[i] else np.full(3, 128.0)).astype(np.uint8)
                for i in range(count)]

    def _by_palette(self, rgba):
        """Skupina pixelu = přesná shoda barvy, jinak nejbližší barva (mezibarvy)."""
        packed = _pack(rgba)
        labels = np.full(packed.shape, -1, np.int32)
        rest = rgba[..., 3] > 127
        for i, key in enumerate(_pack(self.palette)):
            hit = rest & (packed == key)
            labels[hit] = i
            rest &= ~hit
        if rest.any():
            colors, inverse = np.unique(packed[rest], return_inverse=True)
            rgb = np.stack([colors >> 16, colors >> 8 & 255, colors & 255], 1).astype(np.int32)
            nearest = ((rgb[:, None] - self.palette[None].astype(np.int32)) ** 2).sum(2).argmin(1)
            labels[rest] = nearest[inverse]
        return labels

    def strip(self, width, total_height, y0, y1):
        """Barevný obrázek a mřížka skupin pro řádky y0..y1 podle zvoleného způsobu skupin."""
        rgba = self.render(width, total_height, y0, y1)
        if self.mode == "colors":
            return rgba, self._by_palette(rgba)
        return rgba, self.render_labels(width, total_height, y0, y1)