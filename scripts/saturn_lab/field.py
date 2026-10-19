"""从壁纸的细线走向求“环坐标” u：沿线 u 不变（∇u ⟂ 线的切向），内沿 u=0，青带 u=1。
1) 结构张量求每处细线的方向和清晰度；2) 在粗网格上解最小二乘；3) 画出 u 的等值线叠在原图上检查。"""
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage, sparse
from scipy.sparse.linalg import lsqr

im = np.asarray(Image.open('orig.jpg').convert('RGB')).astype(float) / 255
H, W, _ = im.shape
A = H / W
L = im.mean(2)
gx = ndimage.gaussian_filter(L, 1.5, order=(0, 1)); gy = ndimage.gaussian_filter(L, 1.5, order=(1, 0))
s = 7
Jxx, Jyy, Jxy = (ndimage.gaussian_filter(v, s) for v in (gx * gx, gy * gy, gx * gy))
tr = Jxx + Jyy; det = np.sqrt((Jxx - Jyy) ** 2 + 4 * Jxy ** 2)
coh = det / (tr + 1e-6)
ang = 0.5 * np.arctan2(2 * Jxy, Jxx - Jyy)  # 梯度方向
tx, ty = -np.sin(ang), np.cos(ang)  # 线的切向（垂直于梯度）
strength = ndimage.gaussian_filter(np.abs(L - ndimage.gaussian_filter(L, 2.5)), 4)

step = 6
gh, gw = H // step, W // step
ys, xs = np.mgrid[0:gh, 0:gw] * step + step // 2
Tx, Ty, C, S = tx[ys, xs], ty[ys, xs], coh[ys, xs], strength[ys, xs]
icon = ys > H * 0.8
cx, cy, pr = np.load('planet_fit.npy')
inplanet = np.hypot(xs / W - cx, ys / W - cy) < pr
idx = np.arange(gh * gw).reshape(gh, gw)
rows, cols, vals, rhs = [], [], [], []
eq = 0


def add(cs, ws, b):
    global eq
    for c_, w_ in zip(cs, ws):
        rows.append(eq); cols.append(c_); vals.append(w_)
    rhs.append(b); eq += 1


wline = np.clip((C - 0.25) / 0.5, 0, 1) * np.clip(S / 0.02, 0, 1) * (~icon)
# 图标挡住的那一块：线的走向沿用紧挨着上方那一行（那里的环是笔直的斜线）
ref_i = int(H * 0.78 / step)
for i in range(gh):
    if ys[i, 0] > H * 0.8:
        Tx[i], Ty[i] = Tx[ref_i], Ty[ref_i]
        wline[i] = wline[ref_i]
for i in range(1, gh - 1):
    for j in range(1, gw - 1):
        w = wline[i, j]
        if w > 0.02:  # 沿线方向的导数 = 0（中心差分）
            add([idx[i, j + 1], idx[i, j - 1], idx[i + 1, j], idx[i - 1, j]],
                [w * Tx[i, j] / 2, -w * Tx[i, j] / 2, w * Ty[i, j] / 2, -w * Ty[i, j] / 2], 0)
        sm = 0.06  # 很弱的平滑：把没有线的地方（星球、夜空）补上
        add([idx[i, j + 1], idx[i, j]], [sm, -sm], 0)
        add([idx[i + 1, j], idx[i, j]], [sm, -sm], 0)
# 锚点：内沿 u=0，青带 u=1
anch = [(np.load('inner_pts.npy'), 0.0)]
tp = np.load('teal_pts.npy'); tp = tp[tp[:, 1] < 0.3 * A]
anch.append((tp, 1.0))
anch.append((np.load('gold_ridge.npy'), 0.39))
anch.append((np.load('teal_lower.npy'), 1.0))
for pts, val in anch:
    for x, y in pts:
        i, j = int(y * W / step), int(x * W / step)
        if 0 <= i < gh and 0 <= j < gw:
            add([idx[i, j]], [3.0], 3.0 * val)
M = sparse.csr_matrix((vals, (rows, cols)), shape=(eq, gh * gw))
u = lsqr(M, np.array(rhs), atol=1e-8, btol=1e-8, iter_lim=20000)[0].reshape(gh, gw)
np.save('u_field.npy', u)
print("u range", np.percentile(u, [1, 50, 99]))
# 等值线叠在原图上
img = Image.open('orig.jpg').convert('RGB'); d = ImageDraw.Draw(img)
U = ndimage.zoom(u, step, order=1)[:H, :W]
for lv in np.arange(-0.4, 1.8, 0.1):
    m = (U[:-1, :] - lv) * (U[1:, :] - lv) < 0
    m2 = (U[:, :-1] - lv) * (U[:, 1:] - lv) < 0
    yy, xx = np.nonzero(m[:, :-1] | m2[:-1, :])
    col = (0, 255, 0) if abs(lv) < 1e-6 else (0, 220, 255) if abs(lv - 1) < 1e-6 else (255, 255, 255)
    for y_, x_ in zip(yy[::2], xx[::2]):
        d.point((x_, y_), fill=col)
img.resize((540, 1172)).save('field.png')
