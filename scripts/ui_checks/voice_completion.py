"""本地复现听力题只返回动作、不返回文字的 SSE 收尾；不采集语音、不调用模型。"""
import base64
import io
import json
import os
import wave
from pathlib import Path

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

markers = [{"kind": "review", "gap_id": 99999}, {"kind": "play", "gap_id": 99999}]
user = {"id": 1, "role": "user", "text": "测试我一个听力复习题"}


def events(text="", actions=markers):
    assistant = {"id": 2, "role": "assistant", "text": text, "markers": actions}
    parts = [{"type": "marker", **marker} for marker in actions]
    if text:
        parts.append({"type": "sentence", "text": text})
    parts.append({"type": "done", "user": user, "assistant": assistant})
    return "".join("data: " + json.dumps(part, ensure_ascii=False) + "\n\n" for part in parts)


with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="msedge", args=["--autoplay-policy=no-user-gesture-required"])
    page = browser.new_page(viewport={"width": 400, "height": 860}, has_touch=True, is_mobile=True)
    if os.environ.get("UI_APP_JS"):
        candidate = Path(os.environ["UI_APP_JS"]).read_text(encoding="utf-8")
        page.route("**/static/app.js*", lambda route: route.fulfill(content_type="text/javascript", body=candidate))
    errors = []
    card_requests = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(BASE)
    page.wait_for_function("typeof currentPage !== 'undefined' && currentPage === 'home'")

    def card(route):
        card_requests.append(route.request.url)
        route.fulfill(json={"audio_url": audio, "answer": "NEVER_SHOW_THE_ANSWER"})

    page.route("**/api/gaps/99999/card", card)
    response = events()
    page.route("**/api/conversations/99998/voice/stream", lambda route: route.fulfill(
        content_type="text/event-stream", body=response))
    page.route("**/api/conversations/99998/opener", lambda route: route.fulfill(
        content_type="text/event-stream", body=response))

    def run(entry):
        return page.evaluate("""async entry => {
          stopPlayback(); state.convId=99998; state.mode='voice'; state.status.tts='server';
          hf.on=true; hf.muted=true;
          await Promise.race([
            entry==='voice' ? sendVoice(new Blob(['test'],{type:'audio/wav'})) : startDiscussion(99999),
            new Promise((_,reject)=>setTimeout(()=>reject(new Error('turn did not finish')),4000))
          ]);
          return {busy:state.sending,typing:!!document.querySelector('#vs-ai .typing'),
            text:document.querySelector('#vs-ai').textContent, mic:hf.state};
        }""", entry)

    for entry in ("voice", "opener"):
        result = run(entry)
        assert not result["busy"] and not result["typing"], (entry, result)
        assert "听完后，说说你听到了什么" in result["text"], (entry, result)
        assert result["mic"] == "listening", (entry, result)
        assert "NEVER_SHOW_THE_ANSWER" not in result["text"]
        buttons = page.locator("#vs-ai button").filter(has_text="重播原声")
        assert buttons.count() == 1
        before = len(card_requests)
        buttons.click()
        page.wait_for_function("isIdle() && hf.state === 'listening'")
        assert len(card_requests) == before + 1, "重播应只获取一次原声"
        print("PASS", entry, "指令回复结束等待、可重播、恢复倾听且不泄露答案")

    response = events("听一遍，告诉我你听到了什么。")
    result = run("voice")
    assert not result["typing"] and "听一遍，告诉我你听到了什么。" in result["text"]
    assert "听完后，说说你听到了什么" not in result["text"], "不能覆盖模型已有的文字"
    response = events("", [])
    result = run("voice")
    assert not result["typing"] and not result["busy"], result
    print("PASS 有文字回复保留原文，无动作的空回复也能结束等待")

    before = len(card_requests)
    result = page.evaluate("""markers => {
      const message={id:2,role:'assistant',text:'',markers};
      const history=buildMessage(message,{spoken:true});
      captionAi(message.text,message.markers);
      return {text:history.textContent,buttons:history.querySelectorAll('button').length,
        home:document.querySelector('#vs-ai').textContent};
    }""", markers + [markers[1]])
    assert "听完后，说说你听到了什么" in result["text"] and "重播原声" in result["home"]
    assert result["buttons"] == 1, "历史中不应有空文字重播或重复原声按钮"
    assert len(card_requests) == before, "重新渲染历史不能自动重放原声"
    page.evaluate("""() => {
      window.savedReadEvents=readEvents;
      readEvents=async (response,callback)=>savedReadEvents(response,event=>{
        if(event.type==='done'){
          stopPlayback();++speech.turn;state.sending=true;pcm.streaming=true;hfSetState('waiting');
          newTurn();captionAi('下一轮的回复');
          callback({type:'sentence',text:'旧回复迟到的文字'});
        }
        callback(event);
      });
    }""")
    result = run("voice")
    assert result["text"] == "下一轮的回复", "旧请求结束不能覆盖下一轮气泡"
    assert result["busy"] and result["mic"] == "waiting", "旧请求收尾不能撤掉新请求的等待状态"
    assert page.locator('#vs-captions .typing').count()==0, '旧消息完成后不能遗留转圈'
    page.evaluate("() => {readEvents=window.savedReadEvents;}")
    print("PASS 历史重绘不自动播放、不重复按钮，迟到的结束事件不覆盖新一轮")

    # Waiting noise must not discard the response; intentional interruption still settles its own bubble.
    response = events('The saved answer.', [])
    for scenario in ('noise', 'muted', 'new-turn'):
        page.evaluate("""scenario => {
          window.savedReadEvents=readEvents;
          readEvents=async(res,cb)=>{
            let injected=false;
            return savedReadEvents(res,event=>{
              if(!injected){
                injected=true;
                if(scenario==='noise'){
                  Object.assign(hf,{muted:false,focusPaused:false,rate:16000,floor:.01});
                  hfFrame(new Float32Array(1600).fill(.1));
                  for(let i=0;i<15;i++)hfFrame(new Float32Array(1600));
                } else {
                  stopPlayback();
                  if(scenario==='new-turn'){
                    ++speech.turn;newTurn();captionAi('New turn pending');
                    state.sending=true;pcm.streaming=true;hfSetState('waiting');
                  }
                }
              }
              cb(event);
            });
          };
        }""",scenario)
        result=run('voice')
        assert page.locator('#vs-captions .typing').count()==0,(scenario,result)
        if scenario=='new-turn':
            assert result['text']=='New turn pending' and result['busy'],result
            assert 'The saved answer.' in page.locator('#vs-captions .vs-turn').nth(-2).inner_text()
        else:
            assert result['text']=='The saved answer.' and not result['busy'],(scenario,result)
        page.evaluate('() => {readEvents=window.savedReadEvents;}')
        print('PASS',scenario,'已完成气泡结束等待，不重新播放、不覆盖下一轮')
    assert not errors, errors
    page.evaluate("hf.on=false;stopPlayback()")
    browser.close()
