"""SVG jako vektorový zdroj: barvy (skupiny), velikost a vykreslení libovolného pruhu."""
import io
import re
from pathlib import Path

import numpy as np
import resvg_py
from PIL import Image, ImageColor

PX = 25.4 / 96
UNITS = {"mm": 1, "cm": 10, "in": 25.4, "pt": 25.4 / 72, "pc": 25.4 / 6, "px": PX, "": PX}
ROOT = re.compile(r"<svg\b[^>]*>", re.S)
ATTR = re.compile(r"""([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
COLOR = re.compile(r"(?:fill|stroke)\s*[:=]\s*[\"']?\s*(#[0-9a-fA-F]{3,8}|rgba?\([^)]*\)|[a-zA-Z]+)")


def _mm(value):
    m = re.fullmatch(r"\s*([\d.]+)\s*([a-z%]*)\s*", value or "")
    return None if not m or m.group(2) == "%" else float(m.group(1)) * UNITS.get(m.group(2), PX)


class SvgSource:
    def __init__(self, path):
        self.text = Path(path).read_text(encoding="utf-8-sig")
        self.root = ROOT.search(self.text)
        if not self.root:
            raise ValueError("Soubor není platné SVG.")
        attrs = {m[1]: m[2] or m[3] for m in ATTR.finditer(self.root.group())}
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

    def render(self, width, total_height, y0, y1):
        """Řádky y0..y1 celého obrázku o rozměrech width × total_height, bez vyhlazení."""
        vx, vy, vw, vh = self.viewbox
        region = f"{vx} {vy + vh * y0 / total_height} {vw} {vh * (y1 - y0) / total_height}"
        tag = re.sub(r"""\s(?:width|height|viewBox|preserveAspectRatio)\s*=\s*(?:"[^"]*"|'[^']*')""",
                     "", self.root.group())
        tag = (tag[:-1].rstrip("/") + f' width="{width}" height="{y1 - y0}" '
               f'viewBox="{region}" preserveAspectRatio="none">')
        svg = self.text[:self.root.start()] + tag + self.text[self.root.end():]
        png = resvg_py.svg_to_bytes(svg_string=svg, shape_rendering="crisp_edges",
                                    text_rendering="optimize_speed")
        return np.array(Image.open(io.BytesIO(bytes(png))).convert("RGBA"))

    def labels(self, rgba):
        """Skupina každého pixelu (přesná shoda barvy, jinak nejbližší), -1 = průhledné."""
        pack = lambda a: (a[..., 0].astype(np.uint32) << 16) | (a[..., 1].astype(np.uint32) << 8) | a[..., 2]
        packed = pack(rgba)
        labels = np.full(packed.shape, -1, np.int32)
        rest = rgba[..., 3] > 127
        for i, key in enumerate(pack(self.palette)):
            hit = rest & (packed == key)
            labels[hit] = i
            rest &= ~hit
        if rest.any():  # mezibarvy (přechody, průhlednost)
            colors, inverse = np.unique(packed[rest], return_inverse=True)
            rgb = np.stack([colors >> 16, colors >> 8 & 255, colors & 255], 1).astype(np.int32)
            nearest = ((rgb[:, None] - self.palette[None].astype(np.int32)) ** 2).sum(2).argmin(1)
            labels[rest] = nearest[inverse]
        return labels

    def preview(self, max_px):
        """Náhled v omezeném rozlišení; skupiny seřadí podle plochy."""
        scale = max_px / max(self.width_mm, self.height_mm)
        w, h = max(1, round(self.width_mm * scale)), max(1, round(self.height_mm * scale))
        rgba = self.render(w, h, 0, h)
        labels = self.labels(rgba)
        order = np.argsort(-np.bincount(labels[labels >= 0], minlength=len(self.palette)))
        remap = np.empty(len(order), np.int32)
        remap[order] = np.arange(len(order))
        self.palette = self.palette[order]
        return rgba, np.where(labels >= 0, remap[labels.clip(0)], -1)
