"""Export SVG po pruzích, aby šlo zpracovat i velké tisky."""
import os
import tempfile

import numpy as np
import png

from . import depthmap

STRIP_PIXELS = 12_000_000


def export(svg, styles, width_mm, dpi, base, progress, base_mode="visible"):
    """Uloží barevný obrázek a 16bit depthmapu. Vrací cesty, nebo None při zrušení."""
    W = max(1, round(width_mm / 25.4 * dpi))
    H = max(1, round(W * svg.height_mm / svg.width_mm))
    rows = max(1, STRIP_PIXELS // W)
    px_per_mm = dpi / 25.4
    dpm = round(dpi / 0.0254)
    color_path = f"{base}_color.png"
    state = {"max": 0.0, "cancel": False}

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        heights = np.memmap(os.path.join(tmp, "h.f32"), np.float32, "w+", shape=(H, W))

        def color_rows():
            for y0 in range(0, H, rows):
                if not progress(y0 / H / 2):
                    state["cancel"] = True
                    return
                y1 = min(H, y0 + rows)
                rgba, labels = svg.strip(W, H, y0, y1)
                strip = depthmap.build(labels, styles, px_per_mm, y_offset=y0, base_mode=base_mode,
                                    lookup=svg.lookup, zrank=svg.zrank)
                heights[y0:y1] = strip
                state["max"] = max(state["max"], float(strip.max()))
                yield from rgba.reshape(y1 - y0, -1)

        writer = png.Writer(W, H, greyscale=False, alpha=True, bitdepth=8, x_pixels_per_unit=dpm, y_pixels_per_unit=dpm, unit_is_meter=True)
        with open(color_path, "wb") as f:
            try:
                writer.write(f, color_rows())
            except Exception:
                if not state["cancel"]:
                    raise
        if state["cancel"]:
            del heights
            os.remove(color_path)
            return None

        scale = 65535 / state["max"] if state["max"] > 0 else 0
        depth_path = f"{base}_depth_{state['max']:.2f}mm.png"

        def depth_rows():
            for y0 in range(0, H, rows):
                progress(0.5 + y0 / H / 2)
                yield from np.round(heights[y0:y0 + rows] * scale).astype(np.uint16)

        writer = png.Writer(W, H, greyscale=True, bitdepth=16, x_pixels_per_unit=dpm, y_pixels_per_unit=dpm, unit_is_meter=True)
        with open(depth_path, "wb") as f:
            writer.write(f, depth_rows())
        del heights
    return color_path, depth_path