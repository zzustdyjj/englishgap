"""土星表面的展开图（等距圆柱：横向经度 0–360°，纵向从北极到南极）：static/saturn-bands.jpg。
全景的 3D 球直接贴它；近景按每个像素的经纬度查它，并随时间沿经度平移（看得出在自转）。

参照真实土星照片：一层一层颜色分明的纬度带（奶白、米黄、浅褐、橙，近两极偏青灰），带的分界是互相交错、起伏的波浪线，
带里有沿经度拉长的细纹、几个小涡旋和白斑；北极是一个六边形。经度方向首尾相接（无缝）。"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[2]
# full：全景用，条带少一半、对比柔和（远看像真实土星）；near：近景用，分界起伏频率高、幅度大、相邻分界互相交错
VARIANT = sys.argv[1] if len(sys.argv) > 1 else "full"
NEAR = VARIANT == "near"
rng = np.random.default_rng(3)
W, H = 2048, 1024
lon = (np.arange(W) + .5) / W * 2 * np.pi            # 0..2π
lat = np.pi / 2 - (np.arange(H) + .5) / H * np.pi     # 北 +π/2 … 南 -π/2
LON, LAT = np.meshgrid(lon, lat)


def wrap_noise(cells_x, cells_y, seed):
    """经度方向无缝的平滑噪声 0..1"""
    g = np.random.default_rng(seed).random((cells_y + 3, cells_x)).astype(np.float32)
    g = np.concatenate([g, g[:, :3]], 1)
    return ndimage.map_coordinates(g, [(LAT * -1 + np.pi / 2) / np.pi * cells_y + 1, LON / (2 * np.pi) * cells_x], order=3, mode="nearest")


# 纬度带：分界线 = 纬度 + 沿经度起伏（几个整数频率的正弦，首尾相接，每条分界各不相同）+ 噪声
def wobble_for(seed, amp):
    r = np.random.default_rng(seed); w = np.zeros_like(LAT)
    ks = [(5, 1.0), (9, .85), (14, .6), (22, .3)] if NEAR else [(2, 1.0), (4, .8), (7, .55), (11, .4), (17, .25), (27, .15)]
    for k, a in ks:
        w += a * np.sin(k * LON + r.uniform(0, 6.3))
    return amp * w / 3.2

# 颜色表：每条带一种颜色，分界清楚（层级分明），边上 0.2° 的过渡
BANDS = [  # (分界纬度°，这一条往南的颜色)
    (90, (0.40, 0.50, 0.57)), (79, (0.46, 0.55, 0.60)), (72, (0.60, 0.64, 0.63)), (66, (0.78, 0.75, 0.66)),
    (60, (0.66, 0.60, 0.50)), (55, (0.88, 0.84, 0.72)), (50, (0.74, 0.64, 0.48)), (45, (0.92, 0.88, 0.77)),
    (40, (0.80, 0.68, 0.50)), (35, (0.95, 0.91, 0.81)), (30, (0.86, 0.73, 0.54)), (26, (0.96, 0.92, 0.82)),
    (21, (0.89, 0.66, 0.42)), (17, (0.93, 0.78, 0.56)), (12, (0.97, 0.93, 0.83)), (5, (0.95, 0.89, 0.74)),
    (-2, (0.97, 0.94, 0.85)), (-8, (0.90, 0.78, 0.58)), (-14, (0.95, 0.89, 0.75)), (-20, (0.84, 0.70, 0.50)),
    (-26, (0.93, 0.87, 0.74)), (-33, (0.80, 0.69, 0.53)), (-40, (0.90, 0.86, 0.76)), (-48, (0.76, 0.69, 0.57)),
    (-57, (0.84, 0.81, 0.72)), (-66, (0.64, 0.65, 0.62)), (-76, (0.52, 0.57, 0.60)),
]
if not NEAR:  # 全景：隔一条去一条，条带少一半
    BANDS = BANDS[:1] + BANDS[1::2]
col = np.zeros((H, W, 3)); col[:] = BANDS[0][1]
for i, (b, c) in enumerate(BANDS[1:], 1):
    amp = (.018 + .028 * np.cos(np.radians(b))) if NEAR else (.008 + .012 * np.cos(np.radians(b)))  # 中纬度起伏大，近两极小
    edge = np.radians(b) + wobble_for(100 + i, amp) + (.004 if NEAR else .004) * (wrap_noise(40, 40, 200 + i) - .5)
    t = 1 / (1 + np.exp(np.clip((LAT - edge) / (.0018 if NEAR else .004), -60, 60)))  # 1 = 在分界以南
    col = col * (1 - t[..., None]) + np.array(c) * t[..., None]
    # 分界上一道细线：有的深、有的亮
    col *= (1 + np.random.default_rng(i).uniform(-.10, .07) * np.exp(-((LAT - edge) / .0022) ** 2))[..., None]
# 带里沿经度拉长的细纹（丝状，不是颗粒）
# 细丝跟着起伏走（近景）：用一个起伏的纬度去取噪声
if NEAR:
    curl = wobble_for(999, .025) + wobble_for(998, .012)
    LAT_s = LAT.copy(); LAT = LAT + curl
streak = wrap_noise(10, 700, 11) - .5
streak2 = wrap_noise(28, 300, 12) - .5
if NEAR: LAT = LAT_s
col *= (1 + (.09 if NEAR else .04) * streak + (.06 if NEAR else .03) * streak2)[..., None]
if not NEAR:  # 全景：对比柔和一些
    m = col.reshape(-1, 3).mean(0); col = m + (col - m) * .7
# 几个小涡旋 / 白斑（在中纬度带里，横向拉长）
for _ in range(14):
    clat, clon = np.radians(rng.uniform(-45, 45)), rng.uniform(0, 2 * np.pi)
    dl = np.angle(np.exp(1j * (LON - clon)))
    r = np.hypot(dl / rng.uniform(.04, .09), (LAT - clat) / rng.uniform(.010, .02))
    spot = np.exp(-r ** 2)
    tone = np.array([.99, .96, .9]) if rng.random() < .7 else np.array([.86, .62, .4])  # 白斑为主，偶尔一个橙色涡旋
    col = col * (1 - .65 * spot[..., None]) + tone * (.65 * spot[..., None])
# 北极六边形：极坐标里的正六边形边界（纬度约 78°），里面青灰，边上一道亮线
colat = np.pi / 2 - LAT
seg = np.mod(LON, np.pi / 3) - np.pi / 6
hex_r = np.radians(12) * np.cos(np.pi / 6) / np.cos(seg)
inside = 1 / (1 + np.exp(np.clip((colat - hex_r) / .004, -60, 60)))
rim = np.exp(-((colat - hex_r) / .006) ** 2)
col = col * (1 - inside[..., None]) + np.array([.38, .48, .55]) * inside[..., None] * (0.9 + .2 * streak[..., None])
col += rim[..., None] * np.array([.18, .17, .14])
col = np.clip(col, 0, 1)
out = ROOT / ("static/saturn-bands-near.jpg" if NEAR else "static/saturn-bands.jpg")
Image.fromarray((col * 255).astype(np.uint8)).save(out, quality=92)
print(out, out.stat().st_size, "mean", col.reshape(-1, 3).mean(0).round(3))
