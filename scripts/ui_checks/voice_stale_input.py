"""本地 mock：被打断录音的无语音/异常必须结束自己的占位，不能覆盖下一轮。"""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = os.environ.get('BASE', 'http://127.0.0.1:8796')
if not BASE.startswith(('http://127.0.0.1:', 'http://localhost:')):
    raise SystemExit('只允许本机 mock 服务')

with sync_playwright() as pw:
    browser = pw.chromium.launch(channel='msedge')
    page = browser.new_page()
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    if os.environ.get('UI_APP_JS'):
        candidate = Path(os.environ['UI_APP_JS']).read_text(encoding='utf-8')
        page.route('**/static/app.js*', lambda r: r.fulfill(content_type='text/javascript', body=candidate))
    page.goto(BASE)
    page.wait_for_function("typeof currentPage !== 'undefined' && currentPage === 'home'")
    page.route('**/api/conversations/99998/voice/stream', lambda r: r.fulfill(
        content_type='text/event-stream', body=''))
    for scenario in ('no-speech', 'error', 'disconnect', 'eof', 'transcript-error'):
        result = page.evaluate("""async scenario => {
          stopPlayback();document.querySelector('#vs-captions').replaceChildren();
          document.querySelector('#messages').replaceChildren();
          Object.assign(hf,{on:true,muted:false,state:'listening'});
          Object.assign(state,{convId:99998,mode:'voice'});state.status.tts='server';
          const read=readEvents;
          readEvents=async(_res,callback)=>{
            stopPlayback();++speech.turn;newTurn();caption('you','New input');captionAi('New answer');
            state.sending=true;pcm.streaming=true;hfSetState('waiting');
            if(scenario==='eof')return;
            if(scenario==='disconnect')throw new TypeError('connection lost');
            if(scenario==='transcript-error')callback({type:'transcript',text:'Old recognized input'});
            callback({type:'error',detail:scenario==='no-speech'?'没听到你说话：再说一次试试':'test failure'});
          };
          try {
            await sendVoice(new Blob(['test'],{type:'audio/wav'}));
            const turns=[...document.querySelectorAll('#vs-captions .vs-turn')];
            return {pending:document.querySelectorAll('#vs-captions .typing').length,
              text:document.querySelector('#vs-captions').textContent,
              current:document.querySelector('#vs-you').textContent,
              count:turns.length,busy:state.sending,mic:hf.state};
          } finally {readEvents=read;hf.on=false;stopPlayback();}
        }""", scenario)
        assert result['pending'] == 0 and '识别中' not in result['text'], (scenario, result)
        assert result['current'] == 'New input' and result['busy'] and result['mic'] == 'waiting', result
        if scenario == 'no-speech':
            assert result['count'] == 1, result
        else:
            assert result['count'] == 2 and '重试' in result['text'], result
        if scenario == 'transcript-error':
            assert 'Old recognized input' in result['text'], result
        print('PASS', scenario, '旧占位结束，当前录音状态保持')
    assert not errors, errors
    browser.close()
