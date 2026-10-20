"""生成不规则小石头的贴图集 static/saturn-rocks.png：4×4 共 16 种形状，每格 64 像素。
石头是灰白的（手机上再按尘埃 / GAP 上色），右上受光、左下暗，边上一道亮边，带一圈很淡的光晕。"""
from pathlib import Path
import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[2]
rng = np.random.default_rng(5)
C, N = 64, 4
atlas = np.zeros((C * N, C * N, 4), np.float32)
yy, xx = (np.mgrid[0:C, 0:C] + .5 - C / 2) / (C / 2)  # -1..1
r, a = np.hypot(xx, yy), np.arctan2(yy, xx)
for k in range(N * N):
    # 不规则多边形：7–11 个顶点，半径各不相同，整体略拉长、随机朝向；每个扇区一个斜面（棱角分明，像碎石）
    nv = rng.integers(7, 12)
    ang = np.sort(rng.uniform(0, 2 * np.pi, nv))
    rv = rng.uniform(.72, 1.0, nv)
    stretch, rot = rng.uniform(1.0, 1.6), rng.uniform(0, np.pi)
    ca, sa = np.cos(rot), np.sin(rot)
    xr, yr = (ca * xx + sa * yy) / stretch, (-sa * xx + ca * yy)
    rr, aa = np.hypot(xr, yr), np.mod(np.arctan2(yr, xr), 2 * np.pi)
    idx = np.searchsorted(ang, aa) % nv
    prev = (idx - 1) % nv
    a0, a1 = ang[prev], ang[idx]
    span = np.mod(a1 - a0, 2 * np.pi); tpar = np.mod(aa - a0, 2 * np.pi) / np.where(span == 0, 1, span)
    # 两个顶点之间是直线边：沿这条边到中心的距离
    p0 = np.stack([np.cos(a0) * rv[prev], np.sin(a0) * rv[prev]]); p1 = np.stack([np.cos(a1) * rv[idx], np.sin(a1) * rv[idx]])
    ex, ey = p1[0] - p0[0], p1[1] - p0[1]
    nx_, ny_ = ey, -ex; nl = np.hypot(nx_, ny_) + 1e-6; nx_, ny_ = nx_ / nl, ny_ / nl
    dist_edge = p0[0] * nx_ + p0[1] * ny_
    dirx, diry = np.cos(aa), np.sin(aa)
    rad = np.abs(dist_edge / (dirx * nx_ + diry * ny_ + 1e-6))
    rad = np.minimum(rad, rv.max())  # 射线和边几乎平行时别拉出长条
    scale = .55
    inside = np.clip((rad * scale - rr) * C / 2 / max(stretch, 1) + .5, 0, 1)
    # 每个面的朝向：中心偏上 + 朝着这个面的方向倾斜
    mid = (a0 + span / 2)
    tilt = rng.uniform(.35, .8, nv)[prev]
    nrm = np.dstack([np.cos(mid) * tilt, np.sin(mid) * tilt, np.ones_like(rr)])
    # 转回贴图坐标
    nxw = ca * nrm[..., 0] - sa * nrm[..., 1]; nyw = sa * nrm[..., 0] + ca * nrm[..., 1]
    nrm = np.dstack([nxw, nyw, nrm[..., 2]]); nrm /= np.linalg.norm(nrm, axis=2, keepdims=True)
    Ld = np.array([.55, -.6, .58]); Ld /= np.linalg.norm(Ld)
    lit = np.clip(nrm @ Ld, 0, 1)
    grain = ndimage.gaussian_filter(rng.random((C, C)), 1.2) * .18
    edge = np.clip(1 - (rad * scale - rr) * C / 2.5, 0, 1) * inside * (lit > .55)
    shade = (.25 + .95 * lit ** 1.3 + grain + .45 * edge) * inside
    out_r = np.maximum(rr - rad * scale, 0)
    glow = np.exp(-out_r * 14) * (1 - inside) * .3  # 很淡的一圈光
    val = np.clip(shade + glow, 0, 1.5) / 1.5
    alpha = np.clip(inside + glow * 1.6, 0, 1)
    i, j = divmod(k, N)
    atlas[i * C:(i + 1) * C, j * C:(j + 1) * C] = np.dstack([val, val, val, alpha])
Image.fromarray(np.round(atlas * 255).astype(np.uint8), "RGBA").save(ROOT / "static/saturn-rocks.png", optimize=True)
print("ok")
