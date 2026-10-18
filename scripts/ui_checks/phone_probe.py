"""接上手机 WebView：记下一次右划过程中的指针事件，看手势在哪儿被收走。
用法：phone_probe.py x0 y x1 [ms]"""
import os
import subprocess
import sys
import time

from playwright.sync_api import sync_playwright

ADB = os.path.expandvars(r"%LOCALAPPDATA%\Android\Sdk\platform-tools\adb.exe")
x0, y, x1 = (int(v) for v in sys.argv[1:4])
ms = sys.argv[4] if len(sys.argv) > 4 else "250"

with sync_playwright() as pw:
    b = pw.chromium.connect_over_cdp("http://127.0.0.1:9333")
    pg = next(p for c in b.contexts for p in c.pages if "47.96.26.185" in p.url)
    J = pg.evaluate
    J("""(() => {
      window.__log = [];
      if (window.__probe) return;
      window.__probe = true;
      const dpr = devicePixelRatio;
      for (const t of ['pointerdown', 'pointermove', 'pointerup', 'pointercancel', 'touchstart', 'touchend', 'touchcancel']) {
        addEventListener(t, (e) => {
          const el = e.target, cls = el.id ? '#' + el.id : (el.className && typeof el.className === 'string' ? '.' + el.className.split(' ')[0] : el.tagName);
          const last = window.__log.at(-1);
          if (t === 'pointermove' && last && last.t === 'pointermove') { last.n++; last.navx = Math.round(nav.x); return; }
          window.__log.push({t, target: cls, x: Math.round((e.clientX ?? e.touches?.[0]?.clientX ?? 0)), navx: Math.round(nav.x),
                             drag: nav.drag ? (nav.drag.axis || '?') : null, n: 1});
        }, true);
      }
      window.irisBack = ((orig) => () => { window.__log.push({t: 'BACK', navx: Math.round(nav.x)}); return orig(); })(window.irisBack);
    })()""")
    print("dpr", J("devicePixelRatio"), "target at start:", J(f"(() => {{ const e = document.elementFromPoint({x0}/devicePixelRatio, {y}/devicePixelRatio); return e && (e.id || e.className || e.tagName); }})()"))
    subprocess.run([ADB, "shell", "input", "swipe", str(x0), str(y), str(x1), str(y), ms])
    time.sleep(1.2)
    for row in J("window.__log"):
        print(row)
    print("drawer-open:", J("document.body.classList.contains('drawer-open')"))
    J("document.body.classList.remove('drawer-open')")
