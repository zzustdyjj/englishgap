"""本机 mock 页面：重播结束恢复收听、慢速、主动暂停及朗读失败回退。不开麦、不调用模型。"""
import base64
import io
import os
import wave

from playwright.sync_api import sync_playwright

BASE = os.environ.get("BASE", "http://127.0.0.1:8796")
if not BASE.startswith(("http://127.0.0.1:", "http://localhost:")):
    raise SystemExit("只允许本机 mock 服务")
with io.BytesIO() as buf:
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(b"\x00\x00" * 4800)
    audio = "data:audio/wav;base64," + base64.b64encode(buf.getvalue()).decode()

with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="msedge", args=["--autoplay-policy=no-user-gesture-required"])
    page = browser.new_page(viewport={"width": 400, "height": 860}, has_touch=True, is_mobile=True)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(BASE)
    page.wait_for_function("typeof currentPage !== 'undefined' && currentPage === 'home'")
    result = page.evaluate("""async url => {
      const finish=p=>Promise.race([p,new Promise((_,reject)=>setTimeout(()=>reject(Error('replay stuck')),4000))]);
      hf.on=true;hf.muted=false;hf.state='listening';state.sending=false;
      const p=replayMessage({audio_url:url},.75);
      const during={state:hf.state,playing:speech.playing,rate:player.playbackRate};
      await finish(p);
      const after={state:hf.state,muted:hf.muted,idle:isIdle()};
      const paused=replayMessage({audio_url:url});pauseMic();await finish(paused);
      const keptPause=hf.muted;
      hf.muted=false;
      const old=replayMessage({audio_url:url});
      const newer=replayMessage({audio_url:url});await old;
      const oldDidNotReset=hf.state==='speaking';await finish(newer);
      hf.on=false;stopPlayback();return {during,after,keptPause,oldDidNotReset};
    }""", audio)
    assert result == {
        "during": {"state": "speaking", "playing": True, "rate": .75},
        "after": {"state": "listening", "muted": False, "idle": True},
        "keptPause": True, "oldDidNotReset": True,
    }, result
    print("PASS 重播/慢速结束恢复监听；保留主动暂停；旧重播不覆盖新状态")
    # 合成失败时只模拟设备朗读完成事件，检查同一套生命周期。
    page.route("**/api/tts/stream", lambda route: route.fulfill(status=503, body="test"))
    result = page.evaluate("""async () => {
      hf.on=true;hf.muted=false;state.status.tts='server';
      const original=speakNow;let speaking=false;
      speakNow=(_text,_rate,done)=>{speaking=hf.state==='speaking';setTimeout(done,20);};
      try {
        await readAloud('test');
        return {speaking,state:hf.state,muted:hf.muted,idle:isIdle()};
      } finally {speakNow=original;hf.on=false;stopPlayback();}
    }""")
    assert result == {"speaking": True, "state": "listening", "muted": False, "idle": True}, result
    assert not errors, errors
    print("PASS 朗读失败回退也恢复监听，无脚本错误")
    browser.close()
