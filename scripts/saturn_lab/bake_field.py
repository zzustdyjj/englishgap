"""把从土星壁纸求出的“环坐标场”烘焙成近景用的一张图 static/saturn-ring-field.png。

只用壁纸的形状（每一圈环在屏幕上怎么弯、星球在哪、环从哪里挡在星球前面），不用它的像素颜色；
质感（细线、亮度、颜色、闪点）都在 saturn-art.js 里自己生成。

输入：环坐标 u 的网格解（u_field.npy，内沿 u=0、金带 u≈0.39、青带 u=1，见 field.py）、壁纸原图、星球的圆。
输出：RGBA 8 位，宽 W/3：
  R、G：u 的 16 位（u 映射到 [-0.5, 1.75]）
  B：环挡在星球前面的程度（星球圆内、原图那里有环线的地方）
  A：这里有没有环（左上角夜空等没有环的地方为 0）
用法：python bake_field.py <工作目录>   （工作目录里要有 orig.jpg、u_field.npy、planet_fit.npy）"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

work = Path(sys.argv[1])
out = Path(__file__).resolve().parents[2] / "static" / "saturn-ring-field.png"
im = np.asarray(Image.open(work / "orig.jpg").convert("RGB")).astype(float) / 255
H, W, _ = im.shape
L = im.mean(2)
u = ndimage.gaussian_filter(np.load(work / "u_field.npy"), 3.0)  # 平滑：每一圈都是顺的曲线
step = 6
tw, th = W // 3, H // 3
gy, gx = np.mgrid[0:th, 0:tw]
U = ndimage.map_coordinates(u, [(gy * 3 + 1.5 - step / 2) / step, (gx * 3 + 1.5 - step / 2) / step], order=3, mode="nearest")
cx, cy, pr = np.load(work / "planet_fit.npy")
X, Y = (gx * 3 + 1.5) / W, (gy * 3 + 1.5) / W
inside = np.hypot(X - cx, Y - cy) < pr
E = ndimage.gaussian_filter(np.abs(L - ndimage.gaussian_filter(L, 2.5)), 6)[gy * 3, gx * 3]
lum = ndimage.gaussian_filter(L, 10)[gy * 3, gx * 3]
ring_here = ndimage.gaussian_filter(np.clip((E - 0.012) / 0.02, 0, 1), 3)
# 环挡在星球前面的区域：星球圆内、在“前面那段内沿”以下（内沿是在原图上描的点）
A = H / W
edge = np.array([(0.62, 0.36), (0.55, 0.38), (0.45, 0.43), (0.3, 0.5), (0.15, 0.565), (0.0, 0.63), (-0.1, 0.67)])
edge_y = np.interp(X, edge[::-1, 0], edge[::-1, 1] * A)
front = ndimage.gaussian_filter((inside & (Y > edge_y)).astype(float), 1.5)
icon = (gy * 3) > H * 0.8
# 星球外：有细线的地方就有环（暗缝、左上角夜空自然是 0）；图标挡住的底部当作有环；星球里：只有前面那段
lines = ring_here > 0.25
bar = int(th * 0.05)  # 状态栏：图标会被当成细线，沿用下面一行
lines[:bar] = lines[bar]
# 补上环里的小黑洞（光丝之间偶尔的空隙），但不碰暗缝那一大块
lines = ndimage.binary_closing(lines, structure=np.ones((21, 21)), iterations=1) | lines
outside = ndimage.gaussian_filter(ndimage.binary_dilation(lines, iterations=2).astype(float), 2)
# 暗缝：原图里星球右肩和内沿之间那块连成一片的暗区（只取形状）
Ls = ndimage.uniform_filter(L, 5)
lab, _ = ndimage.label(Ls < 0.16)
gap = lab == lab[int(0.32 * H), int(0.48 * W)]
gap = ndimage.binary_dilation(gap, iterations=3)[gy * 3, gx * 3]
outside *= 1 - ndimage.gaussian_filter(gap.astype(float), 1.5)
presence = np.where(inside, front, np.where(icon, 1.0, outside))
q = np.clip((U + 0.5) / 2.25, 0, 1) * 65535
rgba = np.stack([q // 256, q % 256, np.clip(front, 0, 1) * 255, np.clip(presence, 0, 1) * 255], 2).astype(np.uint8)
Image.fromarray(rgba, "RGBA").save(out, optimize=True)
meta = {"planet": [float(cx), float(cy), float(pr)], "aspect": H / W, "u_range": [-0.5, 1.75], "gold_u": 0.39}
print(out, out.stat().st_size, json.dumps(meta))
