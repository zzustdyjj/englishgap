"""本地 mock 页面中用静音音频验证实际 Web Audio / HTMLAudio 排队和焦点暂停，不开麦、不调模型。"""
import base64
import io
import json
import os
import wave
from pathlib import Path

from dotenv import dotenv_values
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
BASE = os.environ.get("BASE", "http://127.0.0.1:8796")
if not BASE.startswith(("http://127.0.0.1:", "http://localhost:")):
    raise SystemExit("只允许本机 mock 服务")
with io.BytesIO() as buf:
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(b"\x00\x00" * 12000)
    url = "data:audio/wav;base64," + base64.b64encode(buf.getvalue()).decode()
pcm = base64.b64encode(b"\x00\x00" * 8400).decode()

with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="msedge", args=["--autoplay-policy=no-user-gesture-required"])
    page = browser.new_page(viewport={"width": 400, "height": 860}, has_touch=True, is_mobile=True)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(BASE + "/login")
    if page.locator("input[type=password]").count():
        password = dotenv_values(os.environ.get("UI_ENV_FILE", ROOT / ".env")).get("ACCESS_PASSWORD") or ""
        page.fill("input[type=password]", password)
        page.keyboard.press("Enter")
    page.wait_for_function("typeof currentPage !== 'undefined' && currentPage === 'home'")
    page.route("**/api/gaps/99999/card", lambda route: route.fulfill(json={"audio_url": url}))
    result = page.evaluate("""async ({data}) => {
      stopPlayback(); const turn=++speech.turn; const ctx=pcmContext(); await ctx.resume();
      let overlap=false, sawFile=false, endedFile=false, pcmAfterFile=false;
      const probe=setInterval(()=>{
        if(!player.paused){sawFile=true;if(pcm.sources.size)overlap=true;}
        if(endedFile&&pcm.sources.size)pcmAfterFile=true;
      },10);
      const ended=()=>{endedFile=true;};player.addEventListener('ended',ended);
      pcm.streaming=true;playPcm(data,24000,turn);
      const card=playGapAudio(99999,turn,true);playPcm(data,24000,turn);
      await card;pcm.streaming=false;checkIdle();await playbackIdle();
      clearInterval(probe);player.removeEventListener('ended',ended);
      return {overlap,sawFile,pcmAfterFile,idle:isIdle(),context:ctx.state};
    }""", {"data": pcm})
    assert result == {"overlap": False, "sawFile": True, "pcmAfterFile": True, "idle": True, "context": "running"}, result
    print("PASS 实际浏览器：PCM → GAP 原声 → PCM，无重叠且队列正常结束")
    result = page.evaluate("""async ({data}) => {
      hf.on=true;hf.muted=false;stopPlayback();const turn=++speech.turn;
      playPcm(data,24000,turn);handleAudioFocus('focus_transient');await pcm.ctx.suspend();
      const t=pcm.ctx.currentTime;await new Promise(r=>setTimeout(r,450));
      const paused=pcm.ctx.state==='suspended'&&pcm.ctx.currentTime===t;
      hf.muted=true;handleAudioFocus('focus_gain');await playbackIdle();
      const keptMute=hf.muted;hf.on=false;stopPlayback();
      return {paused,keptMute,idle:isIdle()};
    }""", {"data": pcm})
    assert result == {"paused": True, "keptMute": True, "idle": True}, result
    print("PASS 实际浏览器：临时失焦保留音频位置，恢复后播完，用户静音不被取消")
    assert not errors, errors
    browser.close()
