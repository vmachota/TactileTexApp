"""SVG jako vektorový zdroj: strom prvků, vykreslení barev a identifikátorů prvků."""
import base64
import io
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote

import numpy as np
import resvg_py
from PIL import Image, ImageColor
from svgelements import SVG as SvgDoc

from .styles import StyleTree

SVG, SERIF = "http://www.w3.org/2000/svg", "http://www.serif.com/"
XLINK = "http://www.w3.org/1999/xlink"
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
    keys = ("fill", "stroke", "stroke-width", "fill-opacity", "stroke-opacity")
    own = {k: el.get(k) for k in keys if el.get(k) is not None}
    own.update({k: v for k, v in _style(el).items() if k in keys})
    merged = {**inherited, **own}
    # opacity se u skupin a prvků násobí (není zděděná hodnota)
    merged["alpha"] = inherited.get("alpha", 1.0) * _number(_style(el).get("opacity", el.get("opacity")))
    return merged


def _number(value, default=1.0):
    """Číslo z hodnoty atributu (i s procenty); neplatná hodnota = default."""
    try:
        text = str(value).strip()
        return float(text[:-1]) / 100 if text.endswith("%") else float(text)
    except (TypeError, ValueError):
        return default


def _alpha(paint, key):
    """Krytí výplně nebo obrysu včetně průhlednosti skupin (0 = neviditelné, 1 = plné)."""
    return round(_number(paint.get(key)) * paint.get("alpha", 1.0), 2)


def _label(color, alpha):
    return color if alpha >= 1 else f"{color} (krytí {round(alpha * 100)} %)"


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


IMAGE_TAG = re.compile(r"<image\b[^>]*>", re.S)
HREF = re.compile(r"""((?:xlink:)?href)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
        ".webp": "image/webp", ".svg": "image/svg+xml"}


def _find_file(href, directory):
    """Soubor z odkazu na obrázek: relativní i absolutní cesta, file:///, %20, zpětná lomítka."""
    path = unquote(href.strip().replace("\\", "/"))
    if path.lower().startswith("file:"):
        path = re.sub(r"^file:/{0,3}", "", path, flags=re.I)
        if not re.match(r"[A-Za-z]:", path):
            path = "/" + path
    candidates = [Path(path), Path(directory) / path, Path(directory) / Path(path).name]
    return next((c for c in candidates if c.is_file()), None)


def _inline_images(text, directory):
    """Odkazy na soubory s obrázky nahradí vloženými daty (prohlížeče zvládnou víc zápisů odkazů
    než vykreslovač). Vrací (nový text, seznam nenalezených odkazů)."""
    missing = []

    def fix(match):
        tag = match.group()
        found = HREF.search(tag)
        if not found:
            return tag
        href = found.group(2) if found.group(2) is not None else found.group(3)
        if href.strip().lower().startswith("data:"):
            return tag
        path = _find_file(href, directory)
        if path is None:
            missing.append(href[:80])
            return tag
        data = base64.b64encode(path.read_bytes()).decode()
        mime = MIME.get(path.suffix.lower(), "application/octet-stream")
        return tag[:found.start()] + f'{found.group(1)}="data:{mime};base64,{data}"' + tag[found.end():]

    return IMAGE_TAG.sub(fix, text), missing


def _overlap(a, b):
    return not (a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1])


def _color_passes(boxes):
    """Rozdělí prvky do průchodů tak, aby se v jednom průchodu žádné dva obdélníky nepřekrývaly.
    Vrací číslo průchodu každého prvku (v pořadí prvků)."""
    cells = 48
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    size_x = max((max(b[2] for b in boxes) - x0) / cells, 1e-9)
    size_y = max((max(b[3] for b in boxes) - y0) / cells, 1e-9)
    index = lambda value, origin, size: min(cells - 1, max(0, int((value - origin) / size)))
    grids, result = [], []  # pro každý průchod: buňka -> obdélníky, které do ní zasahují
    for box in boxes:
        own = [(i, j) for i in range(index(box[0], x0, size_x), index(box[2], x0, size_x) + 1)
               for j in range(index(box[1], y0, size_y), index(box[3], y0, size_y) + 1)]
        for number, grid in enumerate(grids):
            if not any(_overlap(box, other) for cell in own for other in grid.get(cell, ())):
                break
        else:
            grids.append({})
            number = len(grids) - 1
        for cell in own:
            grids[number].setdefault(cell, []).append(box)
        result.append(number)
    return result


def _hex(leaf_id):
    return "none" if leaf_id is None else "#%06x" % (leaf_id + 1)  # 0 = žádný prvek


class SvgSource:
    def __init__(self, path):
        self.dir = str(Path(path).resolve().parent)  # odtud se načítají obrázky odkazované souborem
        self.text, self.missing_images = _inline_images(Path(path).read_text(encoding="utf-8-sig"), self.dir)
        self.classified = False  # některý obrázek je rozdělený do skupin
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

        self._built = {}  # způsob skupin -> (strom stylů, identifikační kopie dokumentu, pořadí prvků)
        self._pass_cache, self._pass_of, self._active = {}, None, None  # průchody vykreslování
        self.lookup = self.zrank = None  # prvek -> skupina a pořadí prvků nad sebou
        self.mode = "elements"  # "elements", "appearance" nebo "colors"
        self.palette = np.zeros((0, 3), np.uint8)
        self._use("elements")
        if not self.tree.leaves:
            raise ValueError("V SVG nebyly nalezeny žádné kreslené prvky.")

    def _use(self, mode):
        """Zvolí strom stylů a kopii dokumentu, kde má každý prvek vlastní jednobarevnou identifikační
        barvu; při prvním použití způsobu skupin je vytvoří."""
        if mode not in self._built:
            root = ET.fromstring(self.text)
            self.tree, self.flat, self._shared, self._order = StyleTree(), mode == "appearance", {}, []
            self._drawables = []
            self._walk(root, self.tree.root, _paint(root, {"fill": "black", "stroke": "none",
                                                           "stroke-width": "1", "fill-opacity": "1",
                                                           "stroke-opacity": "1"}))
            if mode == "elements":
                self._root, self._elements = root, self._drawables
                if self._pass_of is None or len(self._pass_of) != len(self._elements):
                    self._pass_of = _color_passes(self._boxes(root))
                    self._pass_cache = {}
                self._passes = max(self._pass_of, default=-1) + 1
            self._built[mode] = (self.tree, ET.tostring(root, encoding="unicode"), self._order)
        self.tree, self.id_text, self._order = self._built[mode]

    def _boxes(self, root):
        """Ohraničující obdélníky prvků včetně obrysu (v pořadí prvků). Co se nedá změřit (text),
        zabírá celou plochu, takže se s ničím nepoplete."""
        boxes = [None] * len(self._drawables)
        try:
            doc = SvgDoc.parse(io.StringIO(ET.tostring(root, encoding="unicode")), reify=True)
            for element in doc.elements():
                number = (getattr(element, "values", None) or {}).get("data-n")
                if number is None or type(element).__name__ in ("Text", "Image", "SVGImage"):
                    continue
                try:
                    box = element.bbox(with_stroke=True)
                except Exception:
                    continue
                if box is not None and all(v is not None and np.isfinite(v) for v in box):
                    boxes[int(number)] = tuple(float(v) for v in box)
        except Exception:
            pass
        known = [b for b in boxes if b is not None]
        if not known:
            return [(0.0, 0.0, 1.0, 1.0)] * len(boxes)
        page = (min(b[0] for b in known), min(b[1] for b in known),
                max(b[2] for b in known), max(b[3] for b in known))
        pad = 0.002 * max(page[2] - page[0], page[3] - page[1], 1e-9)
        return [(b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad) if b else page for b in boxes]

    def _pass_text(self, number):
        """Identifikační kopie dokumentu, ve které jsou vidět jen prvky jednoho průchodu."""
        if number not in self._pass_cache:
            touched = []
            for element, element_pass in zip(self._elements, self._pass_of):
                if element_pass != number:
                    touched.append((element, element.get("style")))
                    element.set("style", (element.get("style") or "") + ";display:none")
            self._pass_cache[number] = ET.tostring(self._root, encoding="unicode")
            for element, old in touched:
                element.set("style", old) if old is not None else element.attrib.pop("style", None)
        return self._pass_cache[number]

    def _leaf(self, name, parent, paint, fill, stroke, unique):
        """Uzel stromu pro prvek; při třídění podle vzhledu sdílejí uzel všechny prvky se stejným vzhledem."""
        if not self.flat:
            return self.tree.add(name, parent, fill=fill, stroke=stroke)
        fill_alpha, stroke_alpha = _alpha(paint, "fill-opacity"), _alpha(paint, "stroke-opacity")
        key = unique or (paint["fill"] if fill else None, fill_alpha if fill else None,
                         paint["stroke"] if stroke else None, stroke_alpha if stroke else None,
                         paint["stroke-width"] if stroke else None)
        if key not in self._shared:
            parts = ([_label(paint["fill"], fill_alpha)] if fill else []) + (
                [f"obrys {_label(paint['stroke'], stroke_alpha)}"] if stroke else [])
            self._shared[key] = self.tree.add(name if unique else ", ".join(parts), self.tree.root,
                                              fill=fill, stroke=stroke)
        return self._shared[key]

    def _walk(self, element, parent, inherited):
        for child in element:
            if not isinstance(child.tag, str) or _local(child.tag) in SKIP:
                continue
            tag = _local(child.tag)
            paint = _paint(child, inherited)
            href = ""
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
            image = tag in ("use", "image")
            if image:  # vložený obrázek = jedna plocha (celý obdélník)
                if not (child.get("width") and child.get("height")):
                    continue
                href = child.get(f"{{{XLINK}}}href") or child.get("href") or ""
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
            node = self._leaf(base, parent, paint, fill, stroke, id(child) if image else None)
            self._order.append((node.fill_id, node.stroke_id))  # pořadí kreslených prvků
            node.image = node.image or image
            if image:
                node.href = href[:80]
            child.set("data-n", str(len(self._drawables)))  # číslo prvku pro měření obdélníků
            self._drawables.append(child)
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
                                    text_rendering="optimize_speed", resources_dir=self.dir)
        return np.array(Image.open(io.BytesIO(bytes(png))).convert("RGBA"))

    def render(self, width, total_height, y0, y1):
        """Původní barvy (barevný výstup)."""
        return self._draw(self.text, width, total_height, y0, y1)

    def render_labels(self, width, total_height, y0, y1, x0=0, x1=None, text=None, count=None):
        """Číslo listu stromu stylů v každém pixelu, -1 = žádný prvek."""
        rgba = self._draw(text or self.id_text, width, total_height, y0, y1, x0, x1)
        count = len(self.tree.leaves) if count is None else count
        packed = _pack(rgba)
        labels = packed.astype(np.int32) - 1
        labels[(rgba[..., 3] < 128) | (labels >= count)] = -1
        return labels

    def rasters(self, width, height):
        """Barevný rastr a rastry průchodů (číslo prvku, -1 = nic) v pracovním rozlišení. V jednom průchodu
        se prvky nepřekrývají, takže žádný prvek nechybí jen proto, že je nad ním jiný."""
        self._use("elements")
        count = len(self.tree.leaves)
        rgba = self._draw(self.text, width, height, 0, height)
        stack, self._active = [], []
        for number in range(self._passes):
            labels = self.render_labels(width, height, 0, height, 0, None, self._pass_text(number), count)
            if (labels >= 0).any():  # prázdné průchody se vynechají
                stack.append(labels)
                self._active.append(number)
        return rgba, stack

    def layer_labels(self, width, total_height, y0, y1):
        """Pruhy rastrů neprázdných průchodů (číslo prvku)."""
        count = len(self._built["elements"][0].leaves)
        return [self.render_labels(width, total_height, y0, y1, 0, None, self._pass_text(number), count)
                for number in self._active]

    def broken_images(self, rgba, stack):
        """Obrázky, které se nevykreslily (na jejich ploše nic není vidět): [(název, začátek odkazu)]."""
        broken = []
        for i in self.image_ids():
            mask = np.zeros(rgba.shape[:2], bool)
            for layer in stack:
                mask |= layer == i
            if mask.any() and rgba[..., 3][mask].max() == 0:
                node = self.tree.leaves[i][0]
                broken.append((node.name, node.href))
        return broken

    def image_ids(self):
        """Čísla skupin, které jsou vložené obrázky."""
        return [i for i, (node, _) in enumerate(self.tree.leaves) if node.image]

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

    def group_labels(self, mode, rgba, stack):
        """Skupiny pro zvolený způsob ("elements", "appearance", "colors") z hotových rastrů průchodů,
        bez dalšího vykreslování. Vrací (skupina nejvýše položeného prvku, typická barva skupin, rastry
        průchodů s čísly prvků). Převod prvek -> skupina a pořadí prvků jsou v self.lookup a self.zrank."""
        self.mode = mode
        if mode != "colors":  # strom se postaví znovu, ruční úpravy a rozdělené obrázky zanikají
            self._built.pop(mode, None)
            self.classified = False
        if mode == "colors":
            layers = [self._palette_groups(rgba)]
            self.lookup = np.arange(len(self.palette), dtype=np.int32)
        else:
            self._use(mode)
            if mode == "appearance":
                self.lookup = self.appearance_map()
                self._use("appearance")
            else:
                self.lookup = np.arange(len(self.tree.leaves), dtype=np.int32)
            layers = stack
        self.zrank = np.arange(len(self.lookup), dtype=np.int32)
        labels = self._top_groups(layers)
        count = len(self.palette) if mode == "colors" else len(self.tree.leaves)
        return labels, self._mean_colors(labels, rgba, count), layers

    def _top_groups(self, layers):
        """Skupina nejvýše položeného prvku v každém pixelu (-1 = nic)."""
        order, table = np.append(self.zrank, -1), np.append(self.lookup, -1)
        best = layers[0]
        best_order = order[best]
        for layer in layers[1:]:
            layer_order = order[layer]
            higher = layer_order > best_order
            best, best_order = np.where(higher, layer, best), np.where(higher, layer_order, best_order)
        return table[best].astype(np.int32)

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
        """Barevný obrázek a rastry průchodů (čísla prvků) pro řádky y0..y1 podle zvoleného způsobu skupin."""
        rgba = self.render(width, total_height, y0, y1)
        if self.mode == "colors":
            return rgba, [self._by_palette(rgba)]
        return rgba, self.layer_labels(width, total_height, y0, y1)