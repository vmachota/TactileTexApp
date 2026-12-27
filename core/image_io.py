"""Načítání a ukládání obrázků."""
import numpy as np
from PIL import Image, ImageOps


def load_rgba(path):
    """Vrátí (RGBA pole, dpi uložené v souboru nebo None)."""
    with Image.open(path) as im:
        dpi = im.info.get("dpi")
        dpi = float(dpi[0]) if dpi and dpi[0] > 1 else None
        return np.array(ImageOps.exif_transpose(im).convert("RGBA")), dpi