"""App 图标（Saturn English）：深空里一颗土星——有条带和明暗的暖色星球，几道倾斜的环（中间有卡西尼缝），
背景有星点和一抹星云。整体是朦胧的：没有硬线条，环和星球边缘都化开。配色和 Saturn 页的土星一致。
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
  <radialGradient id="bg" cx=".5" cy=".45" r=".78"><stop offset="0" stop-color="#22172a"/><stop offset=".6" stop-color="#110c16"/>
    <stop offset="1" stop-color="#07060a"/></radialGradient>
  <radialGradient id="nebula" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#c06a8a" stop-opacity=".22"/>
    <stop offset="1" stop-color="#c06a8a" stop-opacity="0"/></radialGradient>
  <radialGradient id="glow" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#f6c99a" stop-opacity=".30"/>
    <stop offset=".6" stop-color="#f6c99a" stop-opacity=".08"/><stop offset="1" stop-color="#f6c99a" stop-opacity="0"/></radialGradient>
  <linearGradient id="planet" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f9dcb6"/><stop offset=".5" stop-color="#eebb8a"/>
    <stop offset="1" stop-color="#d9946c"/></linearGradient>
  <radialGradient id="shade" cx=".3" cy=".26" r=".95"><stop offset="0" stop-color="#fff3e2" stop-opacity=".55"/>
    <stop offset=".38" stop-color="#fff3e2" stop-opacity="0"/><stop offset=".72" stop-color="#2a1018" stop-opacity=".25"/>
    <stop offset="1" stop-color="#14070c" stop-opacity=".78"/></radialGradient>
  <radialGradient id="rim" cx=".5" cy=".5" r=".5"><stop offset=".86" stop-color="#ffd9b0" stop-opacity="0"/>
    <stop offset=".97" stop-color="#ffd9b0" stop-opacity=".35"/><stop offset="1" stop-color="#ffd9b0" stop-opacity="0"/></radialGradient>
  <linearGradient id="ring" x1="0" x2="1"><stop offset="0" stop-color="#e9c9a6" stop-opacity=".25"/><stop offset=".3" stop-color="#f6dcc0" stop-opacity=".85"/>
    <stop offset=".5" stop-color="#fff1e2"/><stop offset=".7" stop-color="#f6dcc0" stop-opacity=".85"/><stop offset="1" stop-color="#e9c9a6" stop-opacity=".25"/></linearGradient>
  <clipPath id="ball"><circle cx="50" cy="50" r="19.5"/></clipPath>
  <!-- 朦胧感：环和条带都化开；星球边缘渐隐进光晕里 -->
  <filter id="soft" x="-30%" y="-80%" width="160%" height="260%"><feGaussianBlur stdDeviation=".75"/></filter>
  <filter id="haze" x="-40%" y="-150%" width="180%" height="400%"><feGaussianBlur stdDeviation="2.6"/></filter>
  <filter id="smear" x="-10%" y="-10%" width="120%" height="120%"><feGaussianBlur stdDeviation="1.1"/></filter>
  <filter id="bloom" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="3.2"/></filter>
  <radialGradient id="edge" cx=".5" cy=".5" r=".5"><stop offset=".78" stop-color="#fff"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>
  <mask id="fade" maskContentUnits="userSpaceOnUse"><circle cx="50" cy="50" r="21" fill="url(#edge)"/></mask>
</defs>'''
STARS = '<circle cx="61.9" cy="77.0" r="0.22" fill="#fff4ea" opacity="0.60"/><circle cx="80.5" cy="9.8" r="0.22" fill="#fff4ea" opacity="0.45"/><circle cx="26.3" cy="6.8" r="0.42" fill="#fff4ea" opacity="0.53"/><circle cx="58.4" cy="22.0" r="0.3" fill="#fff4ea" opacity="0.70"/><circle cx="95.8" cy="95.6" r="0.22" fill="#fff4ea" opacity="0.74"/><circle cx="33.0" cy="25.1" r="0.3" fill="#fff4ea" opacity="0.37"/><circle cx="55.8" cy="13.9" r="0.22" fill="#fff4ea" opacity="0.82"/><circle cx="39.6" cy="92.1" r="0.22" fill="#fff4ea" opacity="0.47"/><circle cx="89.3" cy="8.8" r="0.42" fill="#fff4ea" opacity="0.89"/><circle cx="40.6" cy="10.7" r="0.3" fill="#fff4ea" opacity="0.78"/><circle cx="28.8" cy="12.0" r="0.3" fill="#fff4ea" opacity="0.36"/><circle cx="41.7" cy="88.9" r="0.3" fill="#fff4ea" opacity="0.49"/><circle cx="13.3" cy="9.5" r="0.42" fill="#fff4ea" opacity="0.45"/><circle cx="21.5" cy="71.3" r="0.3" fill="#fff4ea" opacity="0.58"/><circle cx="95.1" cy="4.0" r="0.55" fill="#fff4ea" opacity="0.52"/><circle cx="85.4" cy="23.4" r="0.42" fill="#fff4ea" opacity="0.90"/><circle cx="7.9" cy="17.5" r="0.42" fill="#fff4ea" opacity="0.49"/><circle cx="31.3" cy="10.8" r="0.22" fill="#fff4ea" opacity="0.46"/><circle cx="62.6" cy="5.4" r="0.3" fill="#fff4ea" opacity="0.55"/><circle cx="45.7" cy="92.2" r="0.42" fill="#fff4ea" opacity="0.81"/><circle cx="70.7" cy="18.6" r="0.55" fill="#fff4ea" opacity="0.46"/><circle cx="91.4" cy="85.2" r="0.55" fill="#fff4ea" opacity="0.39"/>'
# 深空背景：底色 + 一抹偏左上的星云 + 星点（星球和环那片不放）
SPACE = '<rect width="100" height="100" fill="url(#bg)"/><ellipse cx="30" cy="30" rx="38" ry="26" fill="url(#nebula)"/>' + STARS


def rings(front):
    """几道环。front=True 画下弧（压在星球上），False 画上弧（被星球挡住）。"""
    arc = (lambda rx, ry: f"M{50 + rx} 50 A{rx} {ry} 0 0 1 {50 - rx} 50") if front else \
          (lambda rx, ry: f"M{50 - rx} 50 A{rx} {ry} 0 0 1 {50 + rx} 50")
    bands = [  # (横半径, 竖半径, 粗细, 不透明度)：C 环（暗）、B 环（宽亮）、A 环、F 环（细）；B 和 A 之间空出卡西尼缝
        (26.5, 7.2, 1.6, .28), (30.6, 8.3, 3.6, .92), (35.6, 9.65, 2.2, .72), (39.4, 10.7, .5, .5)]
    paths = "".join(f'<path d="{arc(rx, ry)}" stroke-width="{w}" opacity="{o}"/>' for rx, ry, w, o in bands)
    g = f'<g transform="rotate(-16 50 50)" fill="none" stroke="url(#ring)" stroke-linecap="butt"'
    # 一层很散的光雾在下面，一层柔和的环在上面：看得出一道道，但没有硬边
    return f'{g} filter="url(#haze)" opacity=".75">{paths}</g>{g} filter="url(#soft)">{paths}</g>'


# 星球：底色 → 条带 → 环投下的影子 → 晨昏线的明暗 → 边缘一圈大气光
BANDS = "".join(f'<rect x="20" y="{y}" width="60" height="{h}" fill="{c}" opacity="{o}"/>' for y, h, c, o in [
    (34.5, 3.2, "#fff0dc", .35), (39.5, 2.2, "#c98a62", .35), (43, 4.5, "#f7d3a8", .3), (49, 1.6, "#b8745a", .4),
    (52.5, 3.8, "#e6a77c", .35), (58, 2.4, "#c7825f", .35), (62, 3.5, "#f0c49a", .25)])
PLANET = ('<circle cx="50" cy="50" r="20" fill="#f2c99a" opacity=".55" filter="url(#bloom)"/>'  # 星球自己发的一圈光
          '<g mask="url(#fade)"><g clip-path="url(#ball)"><circle cx="50" cy="50" r="21" fill="url(#planet)"/>'
          f'<g transform="rotate(-16 50 50)" filter="url(#smear)">{BANDS}</g>'
          '<g transform="rotate(-16 50 50)" fill="none" stroke="#1b0a10" stroke-opacity=".38">'
          '<path d="M80.6 46.6 A30.6 8.3 0 0 1 19.4 46.6" stroke-width="3.2" filter="url(#smear)"/></g>'
          '<circle cx="50" cy="50" r="21" fill="url(#shade)"/></g></g>'
          '<circle cx="50" cy="50" r="20.2" fill="url(#rim)" filter="url(#smear)"/>')
MARK = (f'<circle cx="50" cy="50" r="42" fill="url(#glow)"/>{rings(False)}{PLANET}{rings(True)}')


def svg(kind):
    """kind: full（方形满底）、rounded、round、fg（自适应前景，透明底，缩进安全区）、bg（自适应背景）、mark（只有图形，透明底）"""
    if kind == "bg":
        return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">{DEFS}{SPACE}</svg>'
    if kind in ("fg", "mark"):
        s = 0.72 if kind == "fg" else 1  # 自适应图标只保证中间 66/108 一定露出来
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">{DEFS}'
                f'<g transform="translate({50 - 50 * s} {50 - 50 * s}) scale({s})">{MARK}</g></svg>')
    clip = {"full": "", "rounded": '<clipPath id="c"><rect width="100" height="100" rx="22"/></clipPath>',
            "round": '<clipPath id="c"><circle cx="50" cy="50" r="50"/></clipPath>'}[kind]
    attr = ' clip-path="url(#c)"' if clip else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">{DEFS}<defs>{clip}</defs>'
            f'<g{attr}>{SPACE}{MARK}</g></svg>')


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
