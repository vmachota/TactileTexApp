"""Klasifikace pixelů podle barvy (k-means v prostoru Lab)."""
import cv2
import numpy as np


def classify(rgba, count):
    """Vrátí (labels, colors). Průhledné pixely mají label -1."""
    opaque = rgba[..., 3] > 0
    rgb = rgba[..., :3][opaque]
    if len(rgb) == 0:
        raise ValueError("Obrázek je celý průhledný.")
    lab = cv2.cvtColor(rgb[None].astype(np.float32) / 255, cv2.COLOR_RGB2Lab)[0]

    rng = np.random.default_rng(0)
    sample = lab[rng.choice(len(lab), min(len(lab), 100_000), replace=False)]
    count = min(count, len(np.unique(sample, axis=0)))
    cv2.setRNGSeed(0)
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.2)
    _, _, centers = cv2.kmeans(sample, count, None, criteria, 5,
                               cv2.KMEANS_PP_CENTERS)

    distance = np.stack([((lab - c) ** 2).sum(axis=1) for c in centers])
    nearest = distance.argmin(axis=0)

    # největší skupina bude první
    order = np.argsort(-np.bincount(nearest, minlength=count))
    order = [i for i in order if np.any(nearest == i)]
    remap = np.zeros(count, np.int32)
    remap[order] = np.arange(len(order))

    labels = np.full(opaque.shape, -1, np.int32)
    labels[opaque] = remap[nearest]
    colors = [rgb[nearest == i].mean(axis=0).astype(np.uint8) for i in order]
    return labels, colors
