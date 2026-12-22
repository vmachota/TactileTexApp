"""Načítání a ukládání obrázků."""
import numpy as np
from PIL import Image, ImageOps


def load_rgba(path):
    """Vrátí (RGBA pole, dpi uložené v souboru nebo None)."""
    with Image.open(path) as im:
        dpi = im.info.get("dpi")
        dpi = float(dpi[0]) if dpi and dpi[0] > 1 else None
        return np.array(ImageOps.exif_transpose(im).convert("RGBA")), dpi


def export(folder_and_name, rgba, heights, width_mm):
    """Uloží barevný obrázek a 16bit depthmapu se stejnými rozměry."""
    max_mm = float(heights.max())
    scale = 65535 / max_mm if max_mm > 0 else 0
    depth = np.round(heights * scale).astype(np.uint16)
    dpi = rgba.shape[1] / width_mm * 25.4
    color_path = f"{folder_and_name}_color.png"
    depth_path = f"{folder_and_name}_depth_{max_mm:.2f}mm.png"
    Image.fromarray(rgba).save(color_path, dpi=(dpi, dpi))
    Image.fromarray(depth).save(depth_path, dpi=(dpi, dpi))
    return color_path, depth_path