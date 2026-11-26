// Only exchanges playback state with the Saturn parent. No native interface is exposed.
(() => {
  const parentOrigin = "https://47.96.26.185:8000";
  const params = new URLSearchParams(location.search);
  const bvid = params.get("bvid");
  const mobile = location.origin === "https://www.bilibili.com" && location.pathname === "/blackboard/webplayer/mbplayer.html";
  const desktop = location.origin === "https://player.bilibili.com" && location.pathname === "/player.html";
  if (window === parent || (!mobile && !desktop) || params.get("saturnPractice") !== "1"
      || !/^BV[0-9A-Za-z]{10}$/.test(bvid)) return;
  const channel = "saturn-pron-video-v1";
  let media, lastUpdate = 0;
  // The mobile embed applies its own default even with danmaku=0. Use its switch,
  // so the overlay and the visible control agree. A user's later tap takes priority.
  if (mobile && params.get("danmaku") === "0") {
    const initDanmaku = () => {
      const on = document.querySelector(".gsl-wrap.gsl-lazy-loaded .gsl-dm-btn.gsl-active");
      if (on) on.click();
    };
    const observer = new MutationObserver(initDanmaku);
    observer.observe(document,{subtree:true,childList:true,attributes:true,attributeFilter:["class"]});
    function done() {
      observer.disconnect();
      document.removeEventListener("pointerdown", allowChange, true);
      document.removeEventListener("keydown", allowChange, true);
    }
    function allowChange(e) { if (e.target.closest?.(".gsl-control-dm,.gsl-sendbar-dm")) done(); }
    document.addEventListener("pointerdown", allowChange, true);
    document.addEventListener("keydown", allowChange, true);
    document.addEventListener("playing", () => { initDanmaku(); done(); }, {capture:true,once:true});
  }
  function report(type, id) {
    parent.postMessage({channel, bvid, type, id, position:media?.currentTime || 0,
      duration:Number.isFinite(media?.duration) ? media.duration : 0}, parentOrigin);
  }
  for (const type of ["playing","play","pause","seeked","timeupdate","ended"]) {
    document.addEventListener(type, e => {
      if (!(e.target instanceof HTMLVideoElement)) return;
      media = e.target;
      if (type === "timeupdate" && performance.now() - lastUpdate < 800) return;
      lastUpdate = performance.now();
      report(type);
    }, true);
  }
  addEventListener("message", e => {
    const m = e.data;
    if (e.source !== parent || e.origin !== parentOrigin || m?.channel !== channel || m.bvid !== bvid) return;
    media = document.querySelector("video") || media;
    if (m.type === "hello") report("ready");
    if (m.type === "pause") {
      if (!media || media.paused) { report("paused", m.id); return; }
      const toggle = mobile && document.querySelector(".gsl-play-state.gsl-active");
      if (toggle) toggle.click();
      else media.pause();
      if (media.paused) report("paused", m.id);
      else setTimeout(() => {
        if (!media.paused) media.pause();
        if (media.paused) report("paused", m.id);
      }, 160);
    }
  });
  addEventListener("pagehide", () => { if (media) report(media.ended ? "ended" : "pause"); });
  report("ready");
})();
