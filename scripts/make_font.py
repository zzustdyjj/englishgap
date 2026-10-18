"""从思源宋体（Noto Serif SC，SIL OFL）切出抽屉要用的那几个字，粗体，做成很小的 woff2（static/fonts/serif-sc-700.woff2）。

国内手机访问不了 Google Fonts，所以字体放在自己的服务器上；只切用到的字，文件才 30KB 左右。
需要：pip install fonttools brotli；Windows 自带 C:\\Windows\\Fonts\\NotoSerifSC-VF.ttf（或下载同名可变字体，用参数传路径）。
用法：python scripts/make_font.py [字体路径]
抽屉里加了新的中文字，要把字加进下面的 TEXT 再跑一遍，否则新字会退回系统字体。
"""
import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

SRC = sys.argv[1] if len(sys.argv) > 1 else r"C:\Windows\Fonts\NotoSerifSC-VF.ttf"
OUT = Path(__file__).resolve().parent.parent / "static" / "fonts"
TEXT = ("Iris GAP 库 资料 精听 库状态 历史 设置 导出 复习 今天 学习资料 MindGap English 历史对话 Saturn"
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789 ·")

OUT.mkdir(exist_ok=True)
for wght in (700,):
    f = instancer.instantiateVariableFont(TTFont(SRC), {"wght": wght})
    opts = subset.Options()
    opts.flavor = "woff2"
    opts.layout_features = ["*"]
    opts.name_IDs = ["*"]
    sub = subset.Subsetter(opts)
    sub.populate(text=TEXT)
    sub.subset(f)
    path = OUT / f"serif-sc-{wght}.woff2"
    f.flavor = "woff2"
    f.save(path)
    print(path, path.stat().st_size, "bytes")
