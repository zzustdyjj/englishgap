"""离线画近景：星球 + 细线星环，输出一张和手机屏幕一样大的图（App 近景直接显示）。

形状：环坐标 u（field.py 从壁纸细线走向求出的）、星球的圆、“环挡在星球前面 / 这里有环”的遮罩。
统计：按 u 分段统计壁纸每一圈的平均颜色和亮度（只取统计量，不取像素）。
细线：在 u 上撒很多根线，疏密和亮度按统计来；每个像素按它覆盖的那一小段 u 精确求“里面有几根线、多亮”
（累积和做盒式滤波），所以没有锯齿、没有摩尔纹，线密到比像素还密时自然融成一片光。
沿环方向用很长的噪声让每根线有明有暗、有断续。
用法：python render_lines.py <工作目录>   输出 static/saturn-near.jpg 和工作目录里的对比图。"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

work = Path(sys.argv[1])
rng = np.random.default_rng(7)
ref = np.asarray(Image.open(work / "orig.jpg").convert("RGB")).astype(np.float32) / 255
H, W, _ = ref.shape
# ---- 形状 ----
u_raw = np.load(work / "u_field.npy")
u_grid = ndimage.gaussian_filter(u_raw, 5.0)
# 上面（状态栏、青带以外线很少）和底下（图标挡住）的环坐标不可靠：换成平滑得多的那一版，过渡要缓
u_far = ndimage.gaussian_filter(u_raw, 28.0)
gyy = np.arange(u_raw.shape[0])[:, None] * 6 / (u_raw.shape[1] * 6) / (2344 / 1080)
wf = np.clip((0.24 - gyy) / 0.1, 0, 1) + np.clip((gyy - 0.66) / 0.12, 0, 1)
u_grid = u_grid * (1 - wf) + u_far * wf
step = 6
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
U = ndimage.map_coordinates(u_grid, [(yy + 0.5 - step / 2) / step, (xx + 0.5 - step / 2) / step], order=3, mode="nearest").astype(np.float32)
gu_y, gu_x = np.gradient(U)
du = np.hypot(gu_x, gu_y) + 1e-7  # 一个像素跨过多少 u
cx, cy, pr = np.load(work / "planet_fit.npy")
X, Y = (xx + 0.5) / W, (yy + 0.5) / W
pd = np.hypot(X - cx, Y - cy) / pr
inside = np.clip((1 - pd) * pr * W, 0, 1)  # 1 像素的抗锯齿边
field = np.asarray(Image.open(Path(__file__).resolve().parents[2] / "static" / "saturn-ring-field.png")).astype(np.float32) / 255
front = ndimage.gaussian_filter(ndimage.zoom(field[..., 2], (H / field.shape[0], W / field.shape[1]), order=1)[:H, :W], 18)
here = ndimage.zoom(field[..., 3], (H / field.shape[0], W / field.shape[1]), order=1)[:H, :W]

# ---- 每一圈的颜色和亮度：照壁纸从内到外（暗金细线 → 亮金主带 → 橙 → 玫红 → 紫 → 青蓝 → 外面很淡）----
KEYS = [  # u, 颜色, 线的亮度, 线的密度（每单位 u 多少根）
    (-0.02, (0.55, 0.38, 0.18), 0.0, 120),
    (0.00, (0.80, 0.58, 0.30), 0.7, 200),   # 内沿：间隔清楚的细金线
    (0.18, (0.85, 0.62, 0.32), 0.75, 300),
    (0.28, (1.00, 0.80, 0.45), 1.0, 800),   # 金色主带：密而亮
    (0.39, (1.00, 0.86, 0.55), 1.15, 1100),
    (0.50, (1.00, 0.76, 0.40), 1.0, 800),
    (0.58, (0.95, 0.52, 0.22), 0.8, 600),   # 橙
    (0.66, (0.78, 0.28, 0.40), 0.65, 520),  # 玫红
    (0.78, (0.55, 0.22, 0.55), 0.55, 480),  # 紫
    (0.90, (0.30, 0.30, 0.62), 0.5, 420),   # 蓝
    (1.00, (0.20, 0.58, 0.62), 0.6, 380),   # 青
    (1.08, (0.25, 0.40, 0.50), 0.25, 160),
    (1.20, (0.30, 0.30, 0.36), 0.0, 100),   # 再往外：几乎没有
]
ku = np.array([k[0] for k in KEYS]); kc = np.array([k[1] for k in KEYS]); kl = np.array([k[2] for k in KEYS]); kd = np.array([k[3] for k in KEYS])
# ---- 在 u 上撒线：线越密的地方亮度越高；每根线亮度随机 ----
lines_u, lines_a = [], []
u = -0.05
while u < 1.25:
    u += rng.exponential(1 / np.interp(u, ku, kd))  # 随机间隔，平均疏密按上表
    lines_u.append(u); lines_a.append(np.interp(u, ku, kl) * rng.uniform(0.2, 1.0) ** 1.4)
lines_u = np.array(lines_u); lines_a = np.array(lines_a)
print("lines", len(lines_u))
# 精细的一维表：每根线是一个“冲激”，做累积和；像素值 = 它覆盖的 u 区间里所有线的亮度之和（盒式滤波）
N = 600000
grid = np.linspace(-0.2, 1.5, N)
imp = np.zeros(N); np.add.at(imp, np.clip(np.searchsorted(grid, lines_u), 0, N - 1), lines_a)
cum = np.concatenate([[0], np.cumsum(imp)])
def box(u0, u1):
    i0 = np.clip(np.searchsorted(grid, u0), 0, N); i1 = np.clip(np.searchsorted(grid, u1), 0, N)
    return cum[i1] - cum[i0]
half = du * 0.75  # 每个像素看 1.5 像素宽的一段（略软一点，线像壁纸那样细而不硬）
I = box(U - half, U + half).astype(np.float32)
# 沿环方向的明暗、断续：极坐标角（绕暗缝里一点）× u 上的细频率，噪声沿环拉得很长
gx0, gy0 = 0.5, 0.33 * H / W
phi = np.arctan2(Y - gy0, X - gx0)
def vnoise(a, b, seed):
    r = np.random.default_rng(seed).random((257, 257)).astype(np.float32)
    ia, ib = np.floor(a).astype(int), np.floor(b).astype(int); fa, fb = a - ia, b - ib
    fa, fb = fa * fa * (3 - 2 * fa), fb * fb * (3 - 2 * fb)
    ia, ib = ia % 256, ib % 256
    v = lambda i, j: r[(ia + i) % 256, (ib + j) % 256]
    return (v(0, 0) * (1 - fa) + v(1, 0) * fa) * (1 - fb) + (v(0, 1) * (1 - fa) + v(1, 1) * fa) * fb
mod = 0.35 + 0.95 * vnoise(U * 260, phi * 5.0, 1) * (0.6 + 0.6 * vnoise(U * 40, phi * 1.5, 2))
I *= mod
# 颜色、整体亮度（按统计），色调映射
C = np.stack([np.interp(U, ku, kc[:, ch]) for ch in range(3)], 2).astype(np.float32)
glow = ndimage.gaussian_filter(np.interp(U, ku, kl).astype(np.float32) * here, 10) * 0.32  # 线之间柔和的底光
hot = np.clip(1 - np.abs(U - 0.39) / 0.12, 0, 1)[..., None] * 0.35  # 主带中间偏白
ring = (C + (1 - C) * hot) * (1 - np.exp(-I[..., None] * 0.75)) * 1.2 + C * glow[..., None]
ring *= here[..., None]
# ---- 星球：照原图的明暗（右上亮、左下暗、边缘细亮边）----
nx, ny = (X - cx) / pr, (Y - cy) / pr
nz = np.sqrt(np.clip(1 - nx * nx - ny * ny, 0, 1))
Ld = np.array([0.55, -0.62, 0.56]); Ld /= np.linalg.norm(Ld)
diff = np.clip(nx * Ld[0] + ny * Ld[1] + nz * Ld[2], 0, 1)
pl_dark, pl_mid, pl_lit = np.array([0.13, 0.09, 0.05]), np.array([0.52, 0.38, 0.20]), np.array([0.90, 0.80, 0.60])
t = diff[..., None]
planet = np.where(t < 0.55, pl_dark + (pl_mid - pl_dark) * (t / 0.55), pl_mid + (pl_lit - pl_mid) * ((t - 0.55) / 0.45))
rim = np.clip(1 - nz, 0, 1) ** 6 * np.clip(diff * 2, 0, 1)
planet += rim[..., None] * np.array([0.35, 0.28, 0.16])
sky = np.array([0.03, 0.025, 0.035])
# 前面那段环遮住星球：靠近内沿那一条是半透明的（细线之间透出星球），再往下基本挡住
cover = front * np.clip(0.4 + U / 0.1, 0.4, 1.0)
img = sky * (1 - inside[..., None]) + planet * inside[..., None] * (1 - cover[..., None])
img = img + ring * (1 - inside[..., None] * (1 - front[..., None]))
img = np.clip(img, 0, 1)
out = Path(__file__).resolve().parents[2] / "static" / "saturn-near.jpg"
Image.fromarray((img * 255).astype(np.uint8)).save(out, quality=92)
print(out, out.stat().st_size)
# 对比图：整幅 + 三处放大
full = np.concatenate([ref, img], 1)
Image.fromarray((full * 255).astype(np.uint8)).resize((1080, 1172)).save(work / "cmp_full.png")
crops = [(int(0.55 * W), int(0.27 * H)), (int(0.55 * W), int(0.47 * H)), (int(0.62 * W), int(0.66 * H))]
rows = []
for x0, y0 in crops:
    a = ref[y0:y0 + 300, x0:x0 + 300]; b = img[y0:y0 + 300, x0:x0 + 300]
    rows.append(np.concatenate([a, np.ones((300, 6, 3)), b], 1))
Image.fromarray((np.concatenate(rows, 0) * 255).astype(np.uint8)).save(work / "cmp_crops.png")
