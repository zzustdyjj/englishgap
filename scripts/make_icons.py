"""App 图标（Saturn English）：深色底上一颗土星——暖色的星球，一道倾斜的细环，和 GAP 库里的土星同一个配色。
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
  <radialGradient id="bg" cx=".5" cy=".42" r=".75"><stop offset="0" stop-color="#241a26"/><stop offset="1" stop-color="#0b090e"/></radialGradient>
  <radialGradient id="planet" cx=".36" cy=".32" r=".78"><stop offset="0" stop-color="#ffe6c8"/><stop offset=".45" stop-color="#f2be8e"/>
    <stop offset="1" stop-color="#b8674f"/></radialGradient>
  <radialGradient id="glow" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#f2c99a" stop-opacity=".28"/>
    <stop offset="1" stop-color="#f2c99a" stop-opacity="0"/></radialGradient>
  <linearGradient id="ring" x1="0" x2="1"><stop offset="0" stop-color="#f6dcc0" stop-opacity=".35"/><stop offset=".5" stop-color="#fff1e2"/>
    <stop offset="1" stop-color="#f6dcc0" stop-opacity=".35"/></linearGradient>
</defs>'''
# 土星，画在 100×100 的坐标里，居中。环：后半圈（上弧）先画、被星球挡住；前半圈（下弧）最后画、压在星球上
RING_BACK = ('<g transform="rotate(-16 50 50)" fill="none" stroke="url(#ring)" stroke-linecap="butt">'
             '<path d="M15 50 A35 9.5 0 0 1 85 50" stroke-width="2.4"/><path d="M10 50 A40 11.5 0 0 1 90 50" stroke-width=".9" opacity=".55"/></g>')
RING_FRONT = ('<g transform="rotate(-16 50 50)" fill="none" stroke="url(#ring)" stroke-linecap="butt">'
              '<path d="M85 50 A35 9.5 0 0 1 15 50" stroke-width="2.4"/><path d="M90 50 A40 11.5 0 0 1 10 50" stroke-width=".9" opacity=".55"/></g>')
MARK = (f'<circle cx="50" cy="50" r="34" fill="url(#glow)"/>{RING_BACK}'
        f'<circle cx="50" cy="50" r="19.5" fill="url(#planet)"/>{RING_FRONT}')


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
