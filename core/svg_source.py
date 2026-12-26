"""SVG jako vektorový zdroj: strom prvků, vykreslení barev a identifikátorů prvků."""
import io
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import resvg_py
from PIL import Image

from .styles import StyleTree

SVG, SERIF = "http://www.w3.org/2000/svg", "http://www.serif.com/"
for _prefix, _uri in (("", SVG), ("xlink", "http://www.w3.org/1999/xlink"), ("serif", SERIF)):
    ET.register_namespace(_prefix, _uri)

PX = 25.4 / 96
UNITS = {"mm": 1, "cm": 10, "in": 25.4, "pt": 25.4 / 72, "pc": 25.4 / 6, "px": PX, "": PX}
ROOT = re.compile(r"<svg\b[^>]*>", re.S)
ATTR = re.compile(r"""([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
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

        # kopie dokumentu, kde má každý prvek vlastní jednobarevnou "identifikační" barvu
        id_root = ET.fromstring(self.text)
        self.tree = StyleTree()
        self._walk(id_root, self.tree.root, _paint(id_root, {"fill": "black", "stroke": "none",
                                                               "stroke-width": "1"}))
        if not self.tree.leaves:
            raise ValueError("V SVG nebyly nalezeny žádné kreslené prvky.")
        self.id_text = ET.tostring(id_root, encoding="unicode")
        self.colors = []

    def _walk(self, element, parent, inherited):
        for child in element:
            if not isinstance(child.tag, str) or _local(child.tag) in SKIP:
                continue
            tag = _local(child.tag)
            paint = _paint(child, inherited)
            base = child.get(f"{{{SERIF}}}id") or child.get("id") or NAMES.get(tag, tag.capitalize())
            if tag in ("g", "a"):
                _clean(child)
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
            if fill and stroke:  # výplň a obrys jsou dvě části jednoho prvku
                node = self.tree.add(base, parent)
                fid = self.tree.add("Výplň", node, True).leaf_id
                sid = self.tree.add("Obrys", node, True).leaf_id
            else:
                leaf_id = self.tree.add(base, parent, True).leaf_id
                fid, sid = (leaf_id, None) if fill else (None, leaf_id)
            _clean(child, {"fill": _hex(fid), "stroke": _hex(sid),
                           "fill-opacity": "1", "stroke-opacity": "1"})

    def _draw(self, text, width, total_height, y0, y1):
        """Řádky y0..y1 obrázku width × total_height, bez vyhlazení hran."""
        root = ROOT.search(text)
        vx, vy, vw, vh = self.viewbox
        region = f"{vx} {vy + vh * y0 / total_height} {vw} {vh * (y1 - y0) / total_height}"
        tag = re.sub(r"""\s(?:width|height|viewBox|preserveAspectRatio)\s*=\s*(?:"[^"]*"|'[^']*')""",
                     "", root.group())
        tag = (tag[:-1].rstrip("/") + f' width="{width}" height="{y1 - y0}" '
               f'viewBox="{region}" preserveAspectRatio="none">')
        svg = text[:root.start()] + tag + text[root.end():]
        png = resvg_py.svg_to_bytes(svg_string=svg, shape_rendering="crisp_edges",
                                    text_rendering="optimize_speed")
        return np.array(Image.open(io.BytesIO(bytes(png))).convert("RGBA"))

    def render(self, width, total_height, y0, y1):
        """Původní barvy (barevný výstup)."""
        return self._draw(self.text, width, total_height, y0, y1)

    def render_labels(self, width, total_height, y0, y1):
        """Číslo listu stromu stylů v každém pixelu, -1 = žádný prvek."""
        rgba = self._draw(self.id_text, width, total_height, y0, y1)
        packed = ((rgba[..., 0].astype(np.uint32) << 16) | (rgba[..., 1].astype(np.uint32) << 8)
                  | rgba[..., 2])
        labels = packed.astype(np.int32) - 1
        labels[(rgba[..., 3] < 128) | (labels >= len(self.tree.leaves))] = -1
        return labels

    def preview(self, max_px):
        """Náhled v omezeném rozlišení; zároveň zjistí typickou barvu každého listu."""
        scale = max_px / max(self.width_mm, self.height_mm)
        w, h = max(1, round(self.width_mm * scale)), max(1, round(self.height_mm * scale))
        rgba, labels = self.render(w, h, 0, h), self.render_labels(w, h, 0, h)
        self.colors = []
        for i in range(len(self.tree.leaves)):
            mask = labels == i
            self.colors.append(rgba[..., :3][mask].mean(axis=0).astype(np.uint8) if mask.any()
                               else np.array([128, 128, 128], np.uint8))
        return rgba, labels