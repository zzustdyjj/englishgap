"""App 图标（Saturn English）：从一张 1024×1024 的图（scripts/icon-source.png，深色底上一颗土星）生成所有尺寸——
网页图标、安卓桌面图标（圆角方形、圆形、自适应图标的前景和背景）、启动图。
需要：pip install pillow。
用法：python scripts/make_icons.py [源图路径]    换了图就再跑一遍；改完要重新打 APK，手机桌面上才会变。
"""
import base64
import io
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "mobile/android/app/src/main/res"
ICONS = ROOT / "static/icons"
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("icon-source.png")
src = Image.open(SRC).convert("RGBA")
# 底色：取源图四个角的平均色。自适应图标的背景、启动图的底都用它，和图接得上
_corners = [src.convert("RGB").getpixel((x, y)) for x in (2, src.width - 3) for y in (2, src.height - 3)]
BG = tuple(sum(c[i] for c in _corners) // len(_corners) for i in range(3))


def scaled(size):
    return src.resize((size, size), Image.LANCZOS)


def masked(img, shape):
    """shape：rounded 圆角方形（角半径 22%）、round 圆形、full 不裁。抗锯齿：先在 4 倍大的蒙版上画再缩小。"""
    if shape == "full":
        return img
    n = img.size[0]
    big = Image.new("L", (n * 4, n * 4), 0)
    d = ImageDraw.Draw(big)
    if shape == "round":
        d.ellipse((0, 0, n * 4 - 1, n * 4 - 1), fill=255)
    else:
        d.rounded_rectangle((0, 0, n * 4 - 1, n * 4 - 1), radius=int(n * 4 * 0.22), fill=255)
    out = img.copy()
    out.putalpha(ImageChops.multiply(img.getchannel("A"), big.resize((n, n), Image.LANCZOS)))
    return out


def save(img, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, optimize=True)


def on_bg(size, scale):
    """画布 size，底色 BG，图缩到 scale 倍放中间，边缘羽化成底色（看不出方块）。"""
    canvas = Image.new("RGBA", (size, size), BG + (255,))
    s = int(size * scale)
    img = scaled(s)
    fade = Image.new("L", (s, s), 0)
    ImageDraw.Draw(fade).ellipse((s * 0.04, s * 0.04, s * 0.96, s * 0.96), fill=255)
    img.putalpha(ImageChops.multiply(img.getchannel("A"), fade.filter(ImageFilter.GaussianBlur(s * 0.04))))
    canvas.alpha_composite(img, ((size - s) // 2, (size - s) // 2))
    return canvas


def svg_with(png_size, shape):
    """网页里用的 SVG：里面嵌一张 PNG（浏览器标签页、登录页的图标）。"""
    buf = io.BytesIO()
    masked(scaled(png_size), shape).save(buf, "PNG", optimize=True)
    data = base64.b64encode(buf.getvalue()).decode()
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {png_size} {png_size}">'
            f'<image width="{png_size}" height="{png_size}" href="data:image/png;base64,{data}"/></svg>')


count = 0
# 网页 / PWA
(ICONS / "icon.svg").write_text(svg_with(192, "rounded"), encoding="utf-8")
(ICONS / "icon-maskable.svg").write_text(svg_with(192, "full"), encoding="utf-8")
for n in (32, 180, 192, 512):
    save(masked(scaled(n), "rounded" if n != 180 else "full"), ICONS / f"icon-{n}.png")
    count += 1
save(on_bg(512, 0.8), ICONS / "icon-maskable-512.png")  # 可裁剪图标：系统可能裁成圆，主体缩在安全区里

# 安卓桌面图标
for d, n in (("mdpi", 48), ("hdpi", 72), ("xhdpi", 96), ("xxhdpi", 144), ("xxxhdpi", 192)):
    save(masked(scaled(n), "rounded"), RES / f"mipmap-{d}/ic_launcher.png")
    save(masked(scaled(n), "round"), RES / f"mipmap-{d}/ic_launcher_round.png")
    # 自适应图标：108dp 的画布，系统按自己的形状裁，只保证中间约 72dp 露出来。前景里土星缩到画布的 74%，环的两头也不被裁
    fg = n * 108 // 48
    layer = Image.new("RGBA", (fg, fg), (0, 0, 0, 0))
    layer.alpha_composite(on_bg(int(fg * 0.74), 1.0), (int(fg * 0.13), int(fg * 0.13)))
    save(layer, RES / f"mipmap-{d}/ic_launcher_foreground.png")
    save(Image.new("RGBA", (fg, fg), BG + (255,)), RES / f"mipmap-{d}/ic_launcher_background.png")
    count += 4

# 启动图：尺寸照原来的，深色底上居中一颗土星
for p in sorted(RES.glob("drawable*/splash.png")):
    w, h = Image.open(p).size
    canvas = Image.new("RGBA", (w, h), BG + (255,))
    side = int(min(w, h) * 0.46)
    canvas.alpha_composite(on_bg(side, 1.0), ((w - side) // 2, (h - side) // 2))
    save(canvas.convert("RGB"), p)
    count += 1
print(count, "files from", SRC.name)
