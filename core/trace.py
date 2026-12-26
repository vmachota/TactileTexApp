"""Klasifikace podle tvarů: jisté plochy + hranové pixely podle nejbližší jisté plochy."""
import cv2
import numpy as np

KERNEL = np.ones((3, 3), np.uint8)


def edges(rgba, threshold, smooth=0):
    """Vrátí (Lab obraz, maska hranových pixelů). Hrana = velký barevný rozdíl v okolí 3×3."""
    lab = cv2.cvtColor(rgba[..., :3].astype(np.float32) / 255, cv2.COLOR_RGB2Lab)
    if smooth > 0:
        lab = cv2.bilateralFilter(lab, 2 * smooth + 1, 15, smooth)
    spread = cv2.dilate(lab, KERNEL) - cv2.erode(lab, KERNEL)
    return lab, np.sqrt((spread ** 2).sum(axis=2)) > threshold


def _group_colors(colors, tolerance, max_groups):
    """Skupina každé barvy: nejčastější barvy jsou vedoucí, ostatní se přidají do tolerance."""
    bins = np.round(colors / 2).astype(np.int64)
    keys = (bins[:, 0] << 16) | ((bins[:, 1] + 64) << 8) | (bins[:, 2] + 64)
    unique, inverse, counts = np.unique(keys, return_inverse=True, return_counts=True)
    centers = np.stack([unique >> 16, ((unique >> 8) & 255) - 64, (unique & 255) - 64], 1) * 2.0
    owner = np.full(len(unique), -1)
    leaders = []
    for i in np.argsort(-counts):
        if owner[i] >= 0:
            continue
        if len(leaders) >= max_groups:
            break
        near = (owner < 0) & (np.linalg.norm(centers - centers[i], axis=1) <= tolerance)
        owner[near] = len(leaders)
        leaders.append(i)
    rest = owner < 0
    if rest.any():  # barvy mimo toleranci dostanou nejbližšího vedoucího
        distance = ((centers[rest, None] - centers[leaders][None]) ** 2).sum(2)
        owner[rest] = distance.argmin(1)
    return owner[inverse]


def _drop_small(labels, min_area):
    out = labels.copy()
    for g in range(labels.max() + 1):
        count, comp, stats, _ = cv2.connectedComponentsWithStats(
            (labels == g).astype(np.uint8), connectivity=4)
        keep = stats[:, cv2.CC_STAT_AREA] >= min_area
        keep[0] = True  # pozadí
        out[~keep[comp]] = -1
    return out


def _fill(labels, opaque):
    """Neurčené pixely dostanou skupinu nejbližšího určeného pixelu."""
    known = labels >= 0
    _, near = cv2.distanceTransformWithLabels(
        (~known).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    lookup = np.full(near.max() + 1, -1, np.int32)
    lookup[near[known]] = labels[known]
    out = lookup[near]
    out[~opaque] = -1
    return out


def classify_regions(rgba, edge_threshold=15, tolerance=15, min_area=4, max_groups=12, smooth=0):
    """Vrátí (labels, colors) ve stejné podobě jako classify.classify."""
    opaque = rgba[..., 3] > 127
    lab, edge = edges(rgba, edge_threshold, smooth)
    sure = opaque & ~edge
    if not sure.any():
        raise ValueError("Práh hran je příliš nízký, nezbyly žádné jisté pixely. Zvyšte ho.")
    labels = np.full(opaque.shape, -1, np.int32)
    labels[sure] = _group_colors(lab[sure], tolerance, max_groups)
    if min_area > 0:
        labels = _drop_small(labels, min_area)
    if not (labels >= 0).any():
        raise ValueError("Minimální plocha je příliš velká, nezbyly žádné plochy.")
    labels = _fill(labels, opaque)

    sizes = np.bincount(labels[opaque], minlength=labels.max() + 1)
    order = [g for g in np.argsort(-sizes) if sizes[g] > 0]
    remap = np.full(len(sizes), -1, np.int32)
    remap[order] = np.arange(len(order))
    sure_labels = np.where(sure & (labels >= 0), remap[labels.clip(0)], -1)
    labels = np.where(labels >= 0, remap[labels.clip(0)], -1)
    colors = []
    for i in range(len(order)):  # barva skupiny z jistých pixelů, ne ze směsí na hranách
        mask = sure_labels == i
        colors.append(rgba[..., :3][mask if mask.any() else labels == i].mean(axis=0).astype(np.uint8))
    return labels, colors
