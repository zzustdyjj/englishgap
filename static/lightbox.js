// 看大图（微信 / 系统相册那样）：从缩略图的位置放大展开，关掉时缩回原处。
// 单击关掉；双击放大 / 还原；双指缩放；放大后拖着看；没放大时往下拖关掉；同一组有几张时左右滑切换。
// 对外：openLightbox(src, fromImg?)、closeLightbox() → 是否关掉了东西（安卓返回键用）
(() => {
  const X_SVG = '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" fill="none"/></svg>';
  const EASE = "cubic-bezier(.2,.8,.2,1)";
  const MS = 280;
  let lb = null;

  const visibleRect = (el) => {
    if (!el?.isConnected) return null;
    const r = el.getBoundingClientRect();
    return r.width && r.height && r.bottom > 0 && r.top < innerHeight ? r : null;
  };
  const groupOf = (img) => {
    const box = img?.closest(".vs-thumbs, #hc-refs, .gap-library-images, .rv-images, .msg");
    const imgs = box ? [...box.querySelectorAll("img")] : img ? [img] : [];
    return imgs.length ? imgs : [];
  };

  function fit(w, h) {
    const W = innerWidth, H = innerHeight;
    const s = Math.min(W / w, H / h);
    const fw = w * s, fh = h * s;
    return { left: (W - fw) / 2, top: (H - fh) / 2, width: fw, height: fh };
  }
  // 缩略图（object-fit: cover，圆角）在大图坐标里的样子：transform + clip-path
  function thumbPose(f, r, radius = 10) {
    const s = Math.max(r.width / f.width, r.height / f.height);
    const tx = r.left + r.width / 2 - (f.width * s) / 2 - f.left;
    const ty = r.top + r.height / 2 - (f.height * s) / 2 - f.top;
    const ix = Math.max(0, (f.width - r.width / s) / 2), iy = Math.max(0, (f.height - r.height / s) / 2);
    return { transform: `translate(${tx}px, ${ty}px) scale(${s})`, clip: `inset(${iy}px ${ix}px round ${radius / s}px)` };
  }

  function apply(anim) {
    const { img, z } = lb;
    img.style.transition = anim ? `transform ${MS}ms ${EASE}, clip-path ${MS}ms ${EASE}, opacity ${MS}ms` : "none";
    img.style.transform = `translate(${z.x}px, ${z.y}px) scale(${z.s})`;
  }
  function setBg(alpha, anim) {
    lb.bg.style.transition = anim ? `opacity ${MS}ms` : "none";
    lb.bg.style.opacity = String(alpha);
    lb.ui.style.opacity = alpha > 0.85 ? "1" : "0";
  }
  // 放大后不许拖出边：图比屏幕大就不露空，小就居中
  function clamp() {
    const { z, f } = lb;
    const w = f.width * z.s, h = f.height * z.s;
    const limit = (pos, size, view, off) => {
      if (size <= view) return (view - size) / 2 - off;
      return Math.min(-off, Math.max(view - size - off, pos));
    };
    z.x = limit(z.x, w, innerWidth, f.left);
    z.y = limit(z.y, h, innerHeight, f.top);
  }
  function zoomAt(scale, cx, cy) {
    const { z, f } = lb;
    const ns = Math.max(1, Math.min(5, scale));
    // 屏幕上 (cx, cy) 这一点放大前后不动
    const px = (cx - f.left - z.x) / z.s, py = (cy - f.top - z.y) / z.s;
    z.x = cx - f.left - px * ns;
    z.y = cy - f.top - py * ns;
    z.s = ns;
  }

  function layout(nw, nh) {
    lb.f = fit(nw, nh);
    Object.assign(lb.img.style, { left: lb.f.left + "px", top: lb.f.top + "px", width: lb.f.width + "px", height: lb.f.height + "px" });
  }
  function sizeOf(el, src) {
    if (el?.naturalWidth) return Promise.resolve([el.naturalWidth, el.naturalHeight]);
    return new Promise((ok) => {
      const probe = new Image();
      probe.onload = () => ok([probe.naturalWidth || 1, probe.naturalHeight || 1]);
      probe.onerror = () => ok([innerWidth, innerHeight]);
      probe.src = src;
    });
  }

  async function open(src, from = null) {
    closeNow();
    const list = from ? groupOf(from) : [];
    const index = Math.max(0, list.indexOf(from));
    const box = document.createElement("div");
    box.id = "lightbox";
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-label", "查看图片");
    const bg = document.createElement("div");
    bg.className = "lb-bg";
    const img = document.createElement("img");
    img.className = "lb-img";
    img.alt = "图片";
    img.src = src;
    img.draggable = false;
    const ui = document.createElement("div");
    ui.className = "lb-ui";
    const close = document.createElement("button");
    close.id = "lightbox-close";
    close.type = "button";
    close.setAttribute("aria-label", "关闭");
    close.innerHTML = X_SVG;
    close.addEventListener("click", (e) => { e.stopPropagation(); closeLightbox(); });
    const count = document.createElement("div");
    count.className = "lb-count";
    ui.append(close, count);
    box.append(bg, img, ui);
    document.body.append(box);
    lb = { box, bg, img, ui, count, list, index, from, z: { x: 0, y: 0, s: 1 }, f: null, pointers: new Map(), closing: false };
    updateCount();
    const [nw, nh] = await sizeOf(from, src);
    if (!lb || lb.box !== box) return;
    layout(nw, nh);
    const r = visibleRect(from);
    if (r) {
      const pose = thumbPose(lb.f, r);
      img.style.transition = "none";
      img.style.transform = pose.transform;
      img.style.clipPath = pose.clip;
      setBg(0, false);
      from.style.visibility = "hidden";
      img.getBoundingClientRect();
      requestAnimationFrame(() => {
        if (!lb || lb.box !== box) return;
        apply(true);
        img.style.clipPath = "inset(0px 0px round 0px)";
        setBg(1, true);
      });
    } else {
      img.style.opacity = "0";
      apply(false);
      setBg(0, false);
      requestAnimationFrame(() => { img.style.transition = `opacity ${MS}ms`; img.style.opacity = "1"; setBg(1, true); });
    }
    bind(box);
  }

  function updateCount() {
    lb.count.textContent = lb.list.length > 1 ? `${lb.index + 1} / ${lb.list.length}` : "";
  }

  function closeNow() {
    if (!lb) return;
    if (lb.from) lb.from.style.visibility = "";
    lb.box.remove();
    lb = null;
  }
  function closeLightbox() {
    if (!lb) return false;
    if (lb.closing) return true;
    const cur = lb;
    cur.closing = true;
    const r = visibleRect(cur.from);
    if (r && cur.f) {
      const pose = thumbPose(cur.f, r);
      cur.img.style.transition = `transform ${MS}ms ${EASE}, clip-path ${MS}ms ${EASE}`;
      cur.img.style.transform = pose.transform;
      cur.img.style.clipPath = pose.clip;
    } else {
      cur.img.style.transition = `opacity ${MS}ms, transform ${MS}ms ${EASE}`;
      cur.img.style.opacity = "0";
      cur.img.style.transform = `translate(${cur.z.x}px, ${cur.z.y + 40}px) scale(${cur.z.s * 0.92})`;
    }
    setBg(0, true);
    setTimeout(() => { if (lb === cur) closeNow(); }, MS + 20);
    return true;
  }

  // 同一组里换一张：当前这张滑出去，新的从另一边滑进来
  async function go(step) {
    const next = lb.index + step;
    if (next < 0 || next >= lb.list.length) { lb.z.x = 0; apply(true); return; }
    const cur = lb, dir = step > 0 ? -1 : 1;
    cur.img.style.transition = `transform ${MS * 0.8}ms ${EASE}`;
    cur.img.style.transform = `translate(${dir * innerWidth}px, 0px) scale(1)`;
    const el = cur.list[next], src = el.currentSrc || el.src;
    const [nw, nh] = await sizeOf(el, src);
    await new Promise((ok) => setTimeout(ok, MS * 0.6));
    if (lb !== cur) return;
    if (cur.from) cur.from.style.visibility = "";
    cur.index = next;
    cur.from = el;
    el.style.visibility = "hidden";
    cur.img.src = src;
    layout(nw, nh);
    cur.z = { x: -dir * innerWidth, y: 0, s: 1 };
    apply(false);
    cur.img.getBoundingClientRect();
    cur.z.x = 0;
    apply(true);
    updateCount();
  }

  function bind(box) {
    let gesture = null, lastTap = 0, tapTimer = 0;
    const pts = () => [...lb.pointers.values()];
    const dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
    box.addEventListener("pointerdown", (e) => {
      if (!lb || lb.closing || e.target.closest(".lb-ui button")) return;
      box.setPointerCapture?.(e.pointerId);
      lb.pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      const p = pts();
      if (p.length === 2) {
        gesture = { kind: "pinch", d: dist(p[0], p[1]), s: lb.z.s, x: lb.z.x, y: lb.z.y,
          mx: (p[0].x + p[1].x) / 2, my: (p[0].y + p[1].y) / 2 };
      } else if (p.length === 1) {
        gesture = { kind: null, sx: e.clientX, sy: e.clientY, x: lb.z.x, y: lb.z.y, t: performance.now(), moved: false };
      }
    });
    box.addEventListener("pointermove", (e) => {
      if (!lb || !lb.pointers.has(e.pointerId) || !gesture) return;
      lb.pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      const p = pts();
      if (gesture.kind === "pinch" && p.length >= 2) {
        const mx = (p[0].x + p[1].x) / 2, my = (p[0].y + p[1].y) / 2;
        lb.z = { x: gesture.x, y: gesture.y, s: gesture.s };
        zoomAt(gesture.s * dist(p[0], p[1]) / gesture.d, gesture.mx, gesture.my);
        lb.z.x += mx - gesture.mx;
        lb.z.y += my - gesture.my;
        apply(false);
        return;
      }
      const dx = e.clientX - gesture.sx, dy = e.clientY - gesture.sy;
      if (!gesture.kind) {
        if (Math.hypot(dx, dy) < 8) return;
        gesture.moved = true;
        if (lb.z.s > 1.01) gesture.kind = "pan";
        else if (Math.abs(dy) > Math.abs(dx)) gesture.kind = "dismiss";
        else gesture.kind = lb.list.length > 1 ? "swipe" : "dismiss";
      }
      if (gesture.kind === "pan") {
        lb.z.x = gesture.x + dx; lb.z.y = gesture.y + dy;
        apply(false);
      } else if (gesture.kind === "swipe") {
        lb.z.x = dx; apply(false);
      } else if (gesture.kind === "dismiss") {
        const k = Math.min(1, Math.abs(dy) / (innerHeight * 0.6));
        const s = 1 - k * 0.35;
        // 跟着手指走，同时缩小，缩小以手指所在的位置为中心
        lb.z = { x: dx + (gesture.sx - lb.f.left) * (1 - s), y: dy + (gesture.sy - lb.f.top) * (1 - s), s };
        apply(false);
        setBg(1 - k, false);
      }
    });
    const end = (e) => {
      if (!lb || !lb.pointers.has(e.pointerId)) return;
      lb.pointers.delete(e.pointerId);
      if (!gesture) return;
      if (gesture.kind === "pinch") {
        if (lb.pointers.size) { // 松开一根手指：剩下那根接着拖
          const [q] = pts();
          gesture = { kind: lb.z.s > 1.01 ? "pan" : null, sx: q.x, sy: q.y, x: lb.z.x, y: lb.z.y, t: 0, moved: true };
          return;
        }
        if (lb.z.s <= 1.01) lb.z = { x: 0, y: 0, s: 1 }; else clamp();
        apply(true); gesture = null; return;
      }
      const dt = performance.now() - gesture.t;
      const dx = e.clientX - gesture.sx, dy = e.clientY - gesture.sy;
      if (gesture.kind === "dismiss") {
        if (Math.abs(dy) > 90 || Math.abs(dy) / dt > 0.6) closeLightbox();
        else { lb.z = { x: 0, y: 0, s: 1 }; apply(true); setBg(1, true); }
      } else if (gesture.kind === "swipe") {
        if (Math.abs(dx) > innerWidth * 0.22 || Math.abs(dx) / dt > 0.5) go(dx < 0 ? 1 : -1);
        else { lb.z.x = 0; apply(true); }
      } else if (gesture.kind === "pan") {
        clamp(); apply(true);
      } else if (!gesture.moved && e.type === "pointerup") {
        const now = performance.now(), x = e.clientX, y = e.clientY;
        if (now - lastTap < 280) { // 双击：放大到点的位置 / 还原
          clearTimeout(tapTimer); lastTap = 0;
          if (lb.z.s > 1.01) lb.z = { x: 0, y: 0, s: 1 };
          else { zoomAt(2.5, x, y); clamp(); }
          apply(true);
        } else {
          lastTap = now;
          tapTimer = setTimeout(() => { if (lb && lastTap === now) closeLightbox(); }, 280);
        }
      }
      gesture = null;
    };
    box.addEventListener("pointerup", end);
    box.addEventListener("pointercancel", end);
    box.addEventListener("wheel", (e) => { // 电脑上：滚轮缩放
      if (!lb) return;
      e.preventDefault();
      zoomAt(lb.z.s * (e.deltaY < 0 ? 1.15 : 1 / 1.15), e.clientX, e.clientY);
      if (lb.z.s <= 1.01) lb.z = { x: 0, y: 0, s: 1 }; else clamp();
      apply(false);
    }, { passive: false });
  }

  addEventListener("keydown", (e) => {
    if (!lb) return;
    if (e.key === "Escape") closeLightbox();
    else if (e.key === "ArrowRight" && lb.list.length > 1) go(1);
    else if (e.key === "ArrowLeft" && lb.list.length > 1) go(-1);
  });
  addEventListener("resize", () => { if (lb?.f) { const w = lb.img.naturalWidth, h = lb.img.naturalHeight; if (w) { layout(w, h); lb.z = { x: 0, y: 0, s: 1 }; apply(false); } } });

  window.openLightbox = (src, from) => { open(src, from || null); };
  window.closeLightbox = closeLightbox;
})();
