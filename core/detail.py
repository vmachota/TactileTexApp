"""Výpočet detailu viditelné oblasti (běží na pozadí)."""
from . import depthmap


def render_detail(source, size, region, styles, px_per_mm, with_labels, base_mode="visible"):
    """size = rozměr celého obrazu v mřížce zvoleného měřítka, region = (x0, y0, x1, y1) v ní.
    Vrací (rgba, skupiny, výšky, vrstvy skupin) oblasti; textury navazují podle polohy v celé mřížce."""
    width, height = size
    rgba, labels = source.region(width, height, *region, labels=with_labels)
    heights = stack = None
    if labels is not None:
        stack = source.stack_region(width, height, *region)
        heights = depthmap.build(stack if stack else labels, styles, px_per_mm,
                                 y_offset=region[1], x_offset=region[0], base_mode=base_mode,
                                 lookup=source.lookup, zrank=source.zrank)
    return rgba, labels, heights, stack