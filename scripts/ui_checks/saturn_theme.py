"""Check rendered near-view backgrounds, live theme changes and interrupted flight."""
import base64
import os
from pathlib import Path

from dotenv import dotenv_values
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(os.environ.get("OUT", ROOT / "output/saturn-theme"))
OUT.mkdir(parents=True, exist_ok=True)
BASE = os.environ.get("BASE", "http://127.0.0.1:8001")
errors, failures = [], []

with sync_playwright() as p:
    browser = p.chromium.launch(channel="msedge")
    ctx = browser.new_context(viewport={"width": 400, "height": 860}, device_scale_factor=2,
                              is_mobile=True, has_touch=True)
    ctx.add_init_script("localStorage.setItem('theme','light');localStorage.setItem('saturnView','full')")
    page = ctx.new_page()
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error"
            and any(word in msg.text for word in ("THREE.", "WebGL", "GL_INVALID")) else None)
    page.goto(BASE + "/login")
    page.fill("input[type=password]", dotenv_values(ROOT / ".env").get("ACCESS_PASSWORD") or "")
    page.keyboard.press("Enter")
    page.wait_for_timeout(2200)
    page.evaluate("openSaturn()")
    page.wait_for_timeout(1800)
    frame = page.frames[-1]

    def switch():
        frame.click("#ui-toggle")
        frame.click("#vm-view")

    def shot(name):
        data = page.screenshot(path=str(OUT / (name + ".png")))
        # Decode the actual screenshot, including the CSS backdrop, in an
        # offscreen 2D canvas. No WebGL preserveDrawingBuffer dependency.
        return page.evaluate("""async data => {
          const im = new Image(); im.src = data; await im.decode();
          const c = document.createElement('canvas'); c.width=im.width; c.height=im.height;
          const x=c.getContext('2d'); x.drawImage(im,0,0);
          const d=x.getImageData(c.width*.78,c.height*.12,c.width*.14,c.height*.06).data;
          let sum=0; for(let i=0;i<d.length;i+=4) sum+=.2126*d[i]+.7152*d[i+1]+.0722*d[i+2];
          return sum/(d.length/4);
        }""", "data:image/png;base64," + base64.b64encode(data).decode())

    def check(label, ok):
        print(("PASS " if ok else "FAIL ") + label, flush=True)
        if not ok:
            failures.append(label)

    shot("light-full")
    switch()
    page.wait_for_timeout(700)
    mid = shot("light-flight")
    page.wait_for_timeout(1500)
    light = shot("light-near")
    check("light near remains light instead of becoming a dark picture", light > 140)
    check("flight keeps the same light background", mid > 140)
    page.evaluate("applyTheme('dark')")
    page.wait_for_timeout(500)
    dark = shot("dark-near")
    check("live switch back to dark updates near view", dark < 100)
    page.evaluate("applyTheme('light')")
    page.wait_for_timeout(500)
    check("live switch to light updates near view", shot("light-again") > 140)
    switch()
    page.wait_for_timeout(120)
    switch()
    page.wait_for_timeout(1900)
    check("interrupted return settles in near view", frame.evaluate("document.body.dataset.view") == "near")
    check("interrupted flight retains light backdrop", shot("light-interrupted") > 140)
    page.evaluate("applyTheme('system')")
    page.emulate_media(color_scheme="dark")
    page.wait_for_timeout(300)
    check("system theme follows dark mode", frame.evaluate("document.documentElement.dataset.theme") == "dark")
    page.emulate_media(color_scheme="light")
    page.wait_for_timeout(300)
    check("system theme follows light mode", frame.evaluate("document.documentElement.dataset.theme") == "light")
    check("no page errors", not errors)
    print("luminance:", round(mid, 1), round(light, 1), round(dark, 1), "errors:", errors, flush=True)
    browser.close()

raise SystemExit(1 if failures else 0)
