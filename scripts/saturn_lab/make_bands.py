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
    qx = x + .016 * (noise(x, y, 8, 17, 41) - .5)
    qy = y + .010 * (noise(x, y, 13, 22, 42) - .5)
    qx += .008 * (noise(qx, qy, 23, 37, 43) - .5)
    qy += .0045 * (noise(qx, qy, 42, 43, 44) - .5)
    rng = np.random.default_rng(21)
    # Coherent storms along belt interfaces, with room for quiet zones.
    for row_id, cy in enumerate([.23, .34, .44, .60, .72, .81]):
        count = 3 if row_id in (1, 4) else 2
        for j in range(count):
            cx = (j / count + rng.uniform(-.10, .10) + row_id * .173) % 1
            cy1 = cy + rng.uniform(-.009, .009)
            rx, ry = rng.uniform(.022, .043), rng.uniform(.008, .017)
            # Retain both sides of storms crossing longitude zero.
            cols = np.flatnonzero(np.abs((x[0] - cx + .5) % 1 - .5) < rx * 2.7)
            rows = np.flatnonzero(np.abs(y[:, 0] - cy1) < ry * 2.7)
            sl = np.ix_(rows, cols)
            dx = ((qx[sl] - cx + .5) % 1 - .5) / rx
            dy = (qy[sl] - cy1) / ry
            r2 = dx * dx + dy * dy
            angle = rng.uniform(3.2, 6.0) * (-1 if row_id % 2 else 1) * np.exp(-r2 * .7)
            # Fade to zero before the local patch edge, including displaced clouds.
            # Otherwise rectangular patch limits can leave tiny straight seams.
            original_r = np.hypot(((x[sl] - cx + .5) % 1 - .5) / rx, (y[sl] - cy1) / ry)
            angle *= 1 - smooth(1.8, 2.6, original_r)
            c, s = np.cos(angle), np.sin(angle)
            qx[sl] += rx * (dx * c - dy * s - dx)
            qy[sl] += ry * (dx * s + dy * c - dy)
    qy += .0016 * (noise(qx, qy, 78, 110, 46) - .5)
    return qx, qy


BANDS = [  # latitude, pigment to its south; common to both detail levels
    (90, (.40, .50, .56)), (76, (.52, .59, .60)), (67, (.70, .71, .65)),
    (57, (.81, .77, .65)), (48, (.65, .59, .48)), (40, (.91, .86, .73)),
    (31, (.76, .63, .46)), (24, (.94, .89, .77)), (17, (.86, .64, .41)),
    (10, (.95, .88, .72)), (-2, (.93, .89, .79)), (-12, (.77, .65, .48)),
    (-21, (.91, .85, .71)), (-31, (.70, .60, .47)), (-42, (.87, .82, .71)),
    (-53, (.72, .67, .57)), (-65, (.62, .65, .63)), (-76, (.44, .54, .59)),
]


def cloud_surface(width=W, height=H):
    y, x = np.mgrid[0:height, 0:width].astype(np.float32)
    x = (x + .5) / width
    y = (y + .5) / height
    qx, qy = flow_coordinates(x, y)
    # The same meanders shape both the belt boundaries and the interior clouds.
    qy += .007 * np.sin(2 * np.pi * (qx * 3 + noise(qx, qy, 5, 12, 48)))
    col = np.zeros((height, width, 3), np.float32) + np.array(BANDS[0][1], np.float32)
    for lat, color in BANDS[1:]:
        edge = (90 - lat) / 180
        blend = smooth(edge - .005, edge + .005, qy)
        col = col * (1 - blend[..., None]) + np.array(color, np.float32) * blend[..., None]
    # Fine pigment strands wind around the SAME storm centers.
    ribbons = noise(qx, qy, 24, 290, 51) - .5
    fine = noise(qx, qy, 75, 620, 52) - .5
    cloud = noise(qx, qy, 60, 150, 53) - .5
    tendrils = noise(qx + .015 * ribbons, qy + .003 * cloud, 38, 430, 54) - .5
    texture = .24 * ribbons + .11 * fine + .11 * cloud + .16 * tendrils
    col *= (1 + texture)[..., None]
    cream = smooth(.10, .36, ribbons + .32 * tendrils) * .16
    col = col * (1 - cream[..., None]) + np.array([.98, .94, .83]) * cream[..., None]

    # A sixfold wandering polar jet, not a regular polygon with a solid outline.
    theta = x * (2 * np.pi)
    jet = (.0665 + .0048 * np.cos(6 * theta + .13)
           + .0007 * np.cos(12 * theta + .4)
           + .0011 * np.sin(3 * theta + .8)
           + .00065 * np.sin(17 * theta + .7))
    jet += .0014 * (noise(x, y, 45, 60, 60) - .5)
    distance = y - jet
    cap = 1 - smooth(-.004, .005, distance)
    polar_x = x + .16 * np.exp(-y / .032)
    polar_y = y + .0018 * np.sin(theta * 7 + y * 160)
    polar_cloud = noise(polar_x, polar_y, 24, 160, 61) - .5
    polar_fine = noise(polar_x, polar_y, 53, 500, 62) - .5
    polar = np.zeros_like(col) + np.array([.42, .52, .57])
    polar *= (1 + .22 * polar_cloud + .12 * polar_fine)[..., None]
    eye = np.exp(-(y / .008) ** 2)
    polar *= (1 - .25 * eye[..., None])
    # A pole converges to one color, not a pinwheel of longitude stripes.
    fade = smooth(0, .004, y)[..., None]
    polar = polar * fade + np.array([.31, .39, .43]) * (1 - fade)
    col = col * (1 - cap[..., None]) + polar * cap[..., None]
    jet_cloud = .6 + .4 * noise(x, y, 32, 100, 64)
    col += (np.exp(-(distance / .0032) ** 2) * .045 * jet_cloud)[..., None] * np.array([.85, .90, .87])
    col -= (np.exp(-((distance - .004) / .0026) ** 2) * .035 * jet_cloud)[..., None]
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
