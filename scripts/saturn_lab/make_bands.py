"""Original Saturn clouds, with one flow-warped surface for full and near views.

Offline only: python scripts/saturn_lab/make_bands.py [full|near|both]
No fluid solver or additional noise sampling runs on the phone.
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[2]
W, H = 3072, 1536


def smooth(a, b, value):
    t = np.clip((value - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def noise(x, y, cells_x, cells_y, seed):
    """Periodic longitude, padded latitude; no duplicated seam column."""
    grid = np.random.default_rng(seed).random((cells_y + 5, cells_x)).astype(np.float32)
    return ndimage.map_coordinates(grid, [
        np.clip(y, 0, 1) * cells_y + 2,
        np.mod(x, 1) * cells_x,
    ], order=3, mode="grid-wrap")


def flow_coordinates(x, y):
    """Backtrace all pigment and filaments through localized elliptical vortices."""
    qx = x + .009 * (noise(x, y, 8, 14, 41) - .5)
    qy = y + .008 * (noise(x, y, 9, 16, 42) - .5)
    rng = np.random.default_rng(21)
    # Coherent storms along belt interfaces, with room for quiet zones.
    for row_id, cy in enumerate([(90 - lat) / 180 for lat in (34, 24, 2, -29)]):
        count = 2
        for j in range(count):
            cx = (j / count + rng.uniform(-.10, .10) + row_id * .173) % 1
            if row_id == 2:
                cx = (.16 + j / count) % 1
            cy1 = cy + rng.uniform(-.003, .003)
            rx, ry = rng.uniform(.035, .060), rng.uniform(.016, .026)
            # Retain both sides of storms crossing longitude zero.
            cols = np.flatnonzero(np.abs((x[0] - cx + .5) % 1 - .5) < rx * 2.7)
            rows = np.flatnonzero(np.abs(y[:, 0] - cy1) < ry * 2.7)
            sl = np.ix_(rows, cols)
            dx = ((qx[sl] - cx + .5) % 1 - .5) / rx
            dy = (qy[sl] - cy1) / ry
            r2 = dx * dx + dy * dy
            angle = rng.uniform(2.5, 4.2) * (-1 if row_id % 2 else 1) * np.exp(-r2 * .7)
            # Fade to zero before the local patch edge, including displaced clouds.
            # Otherwise rectangular patch limits can leave tiny straight seams.
            original_r = np.hypot(((x[sl] - cx + .5) % 1 - .5) / rx, (y[sl] - cy1) / ry)
            angle *= 1 - smooth(1.8, 2.6, original_r)
            c, s = np.cos(angle), np.sin(angle)
            qx[sl] += rx * (dx * c - dy * s - dx)
            qy[sl] += ry * (dx * s + dy * c - dy)
    return qx, qy


BANDS = [  # latitude, pigment to its south; common to both detail levels
    (90, (.40, .50, .56)), (76, (.52, .59, .60)), (67, (.70, .71, .65)),
    (55, (.85, .81, .71)), (34, (.77, .71, .61)),
    (24, (.90, .86, .76)), (2, (.79, .73, .63)),
    (-29, (.87, .82, .72)), (-52, (.74, .71, .64)),
    (-68, (.62, .65, .63)), (-79, (.44, .54, .59)),
]


def cloud_surface(width=W, height=H):
    y, x = np.mgrid[0:height, 0:width].astype(np.float32)
    x = (x + .5) / width
    y = (y + .5) / height
    qx, qy = flow_coordinates(x, y)
    # The same meanders shape both the belt boundaries and the interior clouds.
    qy += .004 * np.sin(2 * np.pi * (qx * 3 + noise(qx, qy, 5, 12, 48)))
    col = np.zeros((height, width, 3), np.float32) + np.array(BANDS[0][1], np.float32)
    interfaces = np.zeros((height, width), np.float32)
    for lat, color in BANDS[1:]:
        edge = (90 - lat) / 180
        blend = smooth(edge - .014, edge + .014, qy)
        col = col * (1 - blend[..., None]) + np.array(color, np.float32) * blend[..., None]
        if lat in (34, 24, 2, -29):
            interfaces = np.maximum(interfaces, np.exp(-((qy - edge) / .023) ** 2))
    # Quiet interiors are the default, not a floor beneath an all-over detail
    # layer. Only broken stretches of four interfaces receive visible wisps.
    patches = smooth(.43, .72, noise(qx, qy, 7, 9, 55))
    detail_mask = interfaces * (.18 + .82 * patches)
    atmosphere = noise(qx, qy, 6, 14, 51) - .5
    grain = noise(qx, qy, 170, 260, 52) - .5
    cloud = noise(qx, qy, 28, 110, 53) - .5
    tendrils = noise(qx + .008 * cloud, qy, 48, 230, 54) - .5
    texture = .065 * atmosphere + .006 * grain + detail_mask * (.24 * cloud + .12 * tendrils)
    col *= (1 + texture)[..., None]
    cream = smooth(.10, .36, cloud + .3 * tendrils) * .06 * detail_mask
    col = col * (1 - cream[..., None]) + np.array([.98, .94, .83]) * cream[..., None]

    # Keep six readable sides, then soften corners and disturb each side.
    # A cosine alone makes a scalloped circle; a broad blend hides its corners.
    theta = x * (2 * np.pi)
    sector = (theta + .13 + np.pi / 6) % (np.pi / 3) - np.pi / 6
    jet = ndimage.gaussian_filter1d(.064 / np.cos(sector), sigma=width * .003, axis=1, mode="wrap")
    jet += .0011 * np.sin(3 * theta + .8) + .00045 * np.sin(17 * theta + .7)
    jet += .0008 * (noise(x, y, 45, 60, 60) - .5)
    distance = y - jet
    cap = 1 - smooth(-.0018, .0024, distance)
    polar_x = x + .16 * np.exp(-y / .032)
    polar_y = y + .0018 * np.sin(theta * 7 + y * 160)
    polar_cloud = noise(polar_x, polar_y, 12, 48, 61) - .5
    polar_fine = noise(polar_x, polar_y, 53, 190, 62) - .5
    polar = np.zeros_like(col) + np.array([.42, .52, .57])
    polar_detail = np.exp(-(distance / .005) ** 2)
    polar *= (1 + .045 * polar_cloud + .035 * polar_fine * polar_detail)[..., None]
    eye = np.exp(-(y / .008) ** 2)
    polar *= (1 - .25 * eye[..., None])
    # A pole converges to one color, not a pinwheel of longitude stripes.
    fade = smooth(0, .004, y)[..., None]
    polar = polar * fade + np.array([.31, .39, .43]) * (1 - fade)
    col = col * (1 - cap[..., None]) + polar * cap[..., None]
    jet_cloud = .6 + .4 * noise(x, y, 32, 100, 64)
    col += (np.exp(-(distance / .0017) ** 2) * .06 * jet_cloud)[..., None] * np.array([.85, .90, .87])
    col -= (np.exp(-((distance - .0028) / .002) ** 2) * .04 * jet_cloud)[..., None]
    return np.clip(col, 0, 1).astype(np.float32)


def main():
    variant = sys.argv[1] if len(sys.argv) > 1 else "both"
    if variant not in ("full", "near", "both"):
        raise SystemExit("variant must be full, near, or both")
    surface = cloud_surface()
    # Full view filters the SAME landmarks instead of deleting alternate belts.
    full = ndimage.gaussian_filter(surface, sigma=(.7, .7, 0), mode=("nearest", "wrap", "nearest"))
    mean = full.mean((0, 1), keepdims=True)
    full = mean + (full - mean) * .86
    for name, data in [("near", surface), ("full", full)]:
        if variant not in (name, "both"):
            continue
        path = ROOT / ("static/saturn-bands-near.jpg" if name == "near" else "static/saturn-bands.jpg")
        Image.fromarray(np.round(data * 255).astype(np.uint8)).save(path, quality=96, subsampling=0)
        print(path.name, path.stat().st_size, "mean", data.mean((0, 1)).round(3), flush=True)


if __name__ == "__main__":
    main()
