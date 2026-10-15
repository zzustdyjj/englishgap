"""App 图标：深色底上一朵白色细线鸢尾（和抽屉里的 Iris 图标、通知栏小图标、悬浮球里是同一朵）。
生成网页图标、安卓桌面图标（旧式 / 圆形 / 自适应前景+背景）、启动图。
需要：pip install playwright（用本机的 Edge 渲染，channel="msedge"）。
用法：python scripts/make_icons.py    改完后要重新打 APK，手机桌面上才会变。
"""
import struct
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "mobile/android/app/src/main/res"

IRIS = ('<path d="M12 11.2C10.4 8.6 10.6 5.2 12 2.6c1.4 2.6 1.6 6 0 8.6z"/><path d="M11.4 10.6C9.2 9.4 7.9 7.2 8.1 4.6c2 .9 3.3 3 3.3 6z"/>'
        '<path d="M12.6 10.6c2.2-1.2 3.5-3.4 3.3-6-2 .9-3.3 3-3.3 6z"/><path d="M12 11.2c-2.6-.9-5.6-.2-7.6 2.2 1.1 1.6 2.8 2.1 4.3 1.6 1.5-.6 2.5-2 3.3-3.8z"/>'
        '<path d="M12 11.2c2.6-.9 5.6-.2 7.6 2.2-1.1 1.6-2.8 2.1-4.3 1.6-1.5-.6-2.5-2-3.3-3.8z"/><path d="M12 12.5v9"/><path d="M12 20.2c1.3-1.8 2.9-2.8 4.6-3.1"/>')
DEFS = '''<defs>
  <radialGradient id="bg" cx=".5" cy=".42" r=".75"><stop offset="0" stop-color="#2a1d2b"/><stop offset="1" stop-color="#0d0a10"/></radialGradient>
  <radialGradient id="orb" cx=".42" cy=".38" r=".62"><stop offset="0" stop-color="#ffd2a0"/><stop offset=".35" stop-color="#ff8a5c"/>
    <stop offset=".7" stop-color="#e8508a" stop-opacity=".85"/><stop offset="1" stop-color="#e8508a" stop-opacity="0"/></radialGradient>
  <filter id="mist" x="-50%" y="-50%" width="200%" height="200%"><feTurbulence type="fractalNoise" baseFrequency=".035" numOctaves="3" seed="7"/>
    <feDisplacementMap in="SourceGraphic" scale="14"/><feGaussianBlur stdDeviation="2.2"/></filter>
</defs>'''
# 只有一朵白色细线鸢尾（不打光），画在 100×100 的坐标里，居中
MARK = (f'<g transform="translate(15.8 15.7) scale(2.85)" fill="none" stroke="#fff6ee" stroke-width="1.3" stroke-linecap="round" '
        f'stroke-linejoin="round">{IRIS}</g>')


def svg(kind):
    """kind: full（方形满底）、rounded、round、fg（自适应前景，透明底，缩进安全区）、bg（自适应背景）、mark（只有图形，透明底）"""
    if kind == "bg":
        return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">{DEFS}<rect width="100" height="100" fill="url(#bg)"/></svg>'
    if kind in ("fg", "mark"):
        s = 0.72 if kind == "fg" else 1  # 自适应图标只保证中间 66/108 一定露出来
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">{DEFS}'
                f'<g transform="translate({50 - 50 * s} {50 - 50 * s}) scale({s})">{MARK}</g></svg>')
    clip = {"full": "", "rounded": '<clipPath id="c"><rect width="100" height="100" rx="22"/></clipPath>',
            "round": '<clipPath id="c"><circle cx="50" cy="50" r="50"/></clipPath>'}[kind]
    attr = ' clip-path="url(#c)"' if clip else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">{DEFS}<defs>{clip}</defs>'
            f'<g{attr}><rect width="100" height="100" fill="url(#bg)"/>{MARK}</g></svg>')


def splash_html(w, h):
    size = int(min(w, h) * 0.34)
    mark = svg("mark").replace("<svg ", '<svg width="100%" height="100%" ')
    return (f'<html><body style="margin:0;width:{w}px;height:{h}px;background:#0e0c12;display:flex;align-items:center;justify-content:center">'
            f'<div style="width:{size}px;height:{size}px">{mark}</div></body></html>')


def png_size(p):
    b = p.read_bytes()[:24]
    return struct.unpack(">II", b[16:24])


jobs = []  # (路径, 宽, 高, html, 透明)
def icon(path, size, kind):
    body = svg(kind).replace("<svg ", f'<svg width="{size}" height="{size}" ')
    jobs.append((path, size, size, f'<html><body style="margin:0;background:transparent">{body}</body></html>', kind not in ("full", "bg")))


# 网页 / PWA
(ROOT / "static/icons/icon.svg").write_text(svg("rounded"), encoding="utf-8")
(ROOT / "static/icons/icon-maskable.svg").write_text(svg("full"), encoding="utf-8")
for n in (32, 180, 192, 512):
    icon(ROOT / f"static/icons/icon-{n}.png", n, "rounded" if n != 180 else "full")
icon(ROOT / "static/icons/icon-maskable-512.png", 512, "full")
# 安卓桌面图标
for d, n in (("mdpi", 48), ("hdpi", 72), ("xhdpi", 96), ("xxhdpi", 144), ("xxxhdpi", 192)):
    icon(RES / f"mipmap-{d}/ic_launcher.png", n, "rounded")
    icon(RES / f"mipmap-{d}/ic_launcher_round.png", n, "round")
    fg = n * 108 // 48
    icon(RES / f"mipmap-{d}/ic_launcher_foreground.png", fg, "fg")
    icon(RES / f"mipmap-{d}/ic_launcher_background.png", fg, "bg")
# 启动图：尺寸照原来的
for p in sorted(RES.glob("drawable*/splash.png")):
    w, h = png_size(p)
    jobs.append((p, w, h, splash_html(w, h), False))

with sync_playwright() as pw:
    b = pw.chromium.launch(channel="msedge")
    for path, w, h, html, transparent in jobs:
        page = b.new_page(viewport={"width": w, "height": h})
        page.set_content(html)
        page.wait_for_timeout(150)
        page.screenshot(path=str(path), omit_background=transparent)
        page.close()
    b.close()
print(len(jobs), "files")
