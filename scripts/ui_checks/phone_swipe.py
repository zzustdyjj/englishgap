"""在手机上真实地右划（adb input swipe），每次看抽屉有没有打开，然后按返回关掉。"""
import io
import os
import subprocess
import sys
import time

from PIL import Image

OUT = os.environ.get("OUT", "output")

ADB = os.path.expandvars(r"%LOCALAPPDATA%\Android\Sdk\platform-tools\adb.exe")


def adb(*a):
    return subprocess.run([ADB, *a], capture_output=True).stdout


def shot():
    return Image.open(io.BytesIO(adb("exec-out", "screencap", "-p"))).convert("RGB")


def drawer_open(img):
    # 抽屉打开时左边是功能列表（不透明的面板），右边是被压暗的首页：比较左右两侧中部的亮度差
    w, h = img.size
    left = img.crop((40, h // 3, w // 3, h * 2 // 3)).resize((1, 1)).getpixel((0, 0))
    right = img.crop((w * 3 // 4, h // 3, w - 20, h * 2 // 3)).resize((1, 1)).getpixel((0, 0))
    return sum(left) / 3, sum(right) / 3


cases = [(int(a), int(b), int(c), int(d)) for a, b, c, d in (x.split(",") for x in sys.argv[1:])]
for i, (x0, y, x1, ms) in enumerate(cases):
    adb("shell", "input", "swipe", str(x0), str(y), str(x1), str(y), str(ms))
    time.sleep(1.2)
    img = shot()
    img.resize((270, 586)).save(f"{OUT}/sw_{i}.png")
    print(f"swipe {x0}->{x1} at y={y} ({ms}ms): brightness left/right = {drawer_open(img)}")
    adb("shell", "input", "keyevent", "KEYCODE_BACK")  # 抽屉开着就关上
    time.sleep(1.0)
