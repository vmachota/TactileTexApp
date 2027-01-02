"""Rastr v plném rozlišení s pyramidou zmenšenin pro rychlé zobrazení libovolné oblasti."""
import threading

import cv2
import numpy as np


def subsample(array, height, width):
    """Zmenšení výběrem pixelů (vhodné pro skupiny a masky, nevznikají nové hodnoty)."""
    ys = np.arange(height) * array.shape[0] // height
    xs = np.arange(width) * array.shape[1] // width
    return array[ys][:, xs]


class RasterSource:
    def __init__(self, rgba):
        self.height_px, self.width_px = rgba.shape[:2]
        # export používá width_mm a height_mm jen jako poměr stran
        self.width_mm, self.height_mm = float(self.width_px), float(self.height_px)
        self.rgba = rgba
        self._rgba, self._labels = [rgba], []  # úrovně pyramidy: 0 = plné rozlišení
        self._stack = None  # rastry průchodů s čísly prvků (u SVG), jinak None
        self.lookup = self.zrank = None  # číslo prvku -> skupina, pořadí prvků nad sebou (u SVG)
        self._lock = threading.Lock()

    @property
    def labels(self):
        return self._labels[0] if self._labels else None

    def set_labels(self, labels):
        self._labels = [labels]

    @property
    def stack(self):
        return self._stack

    def set_stack(self, stack, lookup=None, zrank=None):
        self._stack = list(stack) if stack else None  # nový seznam, pole zůstávají sdílená
        self.lookup, self.zrank = lookup, zrank

    def add_elements(self, groups, order):
        """Přidá nové prvky (po rozdělení obrázku do skupin): jejich skupiny a pořadí nad sebou.
        Vrací číslo prvního nového prvku."""
        first = len(self.lookup)
        self.lookup = np.append(self.lookup, groups).astype(np.int32)
        self.zrank = np.append(self.zrank, [order] * len(groups)).astype(np.int32)
        return first

    def stack_region(self, width, height, x0, y0, x1, y1):
        """Vrstvy skupin pro obdélník [x0:x1, y0:y1] obrazu width × height (nejbližší pixel) nebo None."""
        if not self._stack:
            return None
        xs = np.minimum(((np.arange(x0, x1) + 0.5) * self.width_px / width).astype(np.int64), self.width_px - 1)
        ys = np.minimum(((np.arange(y0, y1) + 0.5) * self.height_px / height).astype(np.int64), self.height_px - 1)
        return [layer[np.ix_(ys, xs)] for layer in self._stack]

    def _level(self, k, with_labels):
        """Obraz (a skupiny) zmenšený 2^k krát; zmenšeniny se tvoří postupně a ukládají."""
        with self._lock:
            while len(self._rgba) <= k:
                prev = self._rgba[-1]
                size = ((prev.shape[1] + 1) // 2, (prev.shape[0] + 1) // 2)
                self._rgba.append(cv2.resize(prev, size, interpolation=cv2.INTER_AREA))
            labels = None
            if with_labels:
                while len(self._labels) <= k:
                    self._labels.append(self._labels[-1][::2, ::2])
                labels = self._labels[k]
            return self._rgba[k], labels

    def region(self, width, height, x0, y0, x1, y1, labels=False):
        """Obdélník [x0:x1, y0:y1] obrazu zmenšeného na rozměry width × height.
        Vrací (rgba, skupiny nebo None)."""
        scale = width / self.width_px
        k = int(np.floor(np.log2(1 / scale) + 1e-9)) if scale < 1 else 0
        rgba, lab = self._level(k, labels and bool(self._labels))
        f = 2.0 ** -k / scale  # pixelů úrovně na pixel výstupu
        lh, lw = rgba.shape[:2]
        cx0, cy0 = min(int(x0 * f), lw - 1), min(int(y0 * f), lh - 1)
        cx1, cy1 = min(lw, max(cx0 + 1, int(np.ceil(x1 * f)))), min(lh, max(cy0 + 1, int(np.ceil(y1 * f))))
        out = (x1 - x0, y1 - y0)
        crop = rgba[cy0:cy1, cx0:cx1]
        if crop.shape[1] != out[0] or crop.shape[0] != out[1]:
            crop = cv2.resize(crop, out, interpolation=cv2.INTER_AREA)
        if lab is None:
            return crop, None
        lab = lab[cy0:cy1, cx0:cx1]
        if lab.shape[1] != out[0] or lab.shape[0] != out[1]:
            lab = subsample(lab, out[1], out[0])
        return crop, lab

    def strip(self, width, total_height, y0, y1):
        """Pruh obrazu a skupin pro export (stejné rozhraní jako u SvgSource)."""
        if self._stack:
            return self.rgba[y0:y1], [layer[y0:y1] for layer in self._stack]
        return self.rgba[y0:y1], self.labels[y0:y1]