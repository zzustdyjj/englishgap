// Only exchanges playback state with the Saturn parent. No native interface is exposed.
(() => {
  const parentOrigin = "https://47.96.26.185:8000";
  const params = new URLSearchParams(location.search);
  const bvid = params.get("bvid");
  if (window === parent || location.pathname !== "/player.html" || params.get("saturnPractice") !== "1"
      || !/^BV[0-9A-Za-z]{10}$/.test(bvid)) return;
  const channel = "saturn-pron-video-v1";
  let media, lastUpdate = 0;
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
      media?.pause();
      if (media?.paused) report("paused", m.id);
    }
  });
  addEventListener("pagehide", () => { if (media) report(media.ended ? "ended" : "pause"); });
  report("ready");
})();
