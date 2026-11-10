"""Authenticated live PCM input; text output retains the existing ordered speech/actions.

Provider turn boundaries replace the client's amplitude-only endpoint detector.
Every event is attached to an input turn, including late ASR and correction results.
"""
import asyncio
import base64
from collections import deque
from contextlib import nullcontext, suppress
from dataclasses import dataclass, field
import json
import logging
import math
import queue
import re
import threading
import time
import uuid
from urllib.parse import urlencode, urlsplit

from fastapi import WebSocket, WebSocketDisconnect
from websockets.asyncio.client import connect

from . import accounts, auth, config, correct, markers, tenant, tts, voice
from .db import SessionLocal
from .models import Conversation, Message

log = logging.getLogger(__name__)
_corrections = set()
_connections = {}
MAX_FRAME = 64000


def provider_url(url, model):
    p = urlsplit(url)
    if (p.scheme != 'wss' or p.username or p.password or p.port or p.query or p.fragment
            or p.path != '/api-ws/v1/realtime'
            or not re.fullmatch(r'[a-zA-Z0-9-]+\.(cn-beijing|ap-southeast-1)\.maas\.aliyuncs\.com', p.hostname or '')):
        raise ValueError('Invalid realtime endpoint')
    return url + '?' + urlencode({'model':model})


@dataclass
class Turn:
    item: str
    start: int
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    end: int | None = None
    started: float = field(default_factory=time.monotonic)
    stopped: float | None = None
    transcript: str = ''
    user: dict | None = None
    raw_reply: str = ''
    cancelled: bool = False
    done: bool = False
    input_started: bool = False
    stop: threading.Event = field(default_factory=threading.Event)
    text: queue.Queue = field(default_factory=queue.Queue)
    user_ready: asyncio.Event = field(default_factory=asyncio.Event)


class Bridge:
    def __init__(self, browser, api, conv_id, identity, token):
        self.browser, self.api, self.conv_id = browser, api, conv_id
        self.identity, self.token = identity, token
        self.lock = asyncio.Lock()
        self.closed = False
        self.turns, self.responses, self.jobs = {}, {}, set()
        self.current = None
        self.pending = deque()
        self.paused = False
        self.frames = deque()
        self.received = 0
        self.last_frame = time.monotonic()
        self.last_auth = self.last_frame
        self.listen = None
        self.pos = None

    async def send(self, event_type, turn=None, **payload):
        if self.closed: return
        async with self.lock:
            if not self.closed:
                await asyncio.wait_for(self.browser.send_json({'type':event_type, **({'turn':turn.id} if turn else {}), **payload}), 10)

    def task(self, coro):
        task = asyncio.create_task(coro)
        self.jobs.add(task)
        # Keep tasks until the session ends so exceptions are observed by watchdog.
        return task

    def prepare(self):
        with SessionLocal() as db:
            conv = self.api._get_conv(db, self.conv_id)
            history = self.api._chat_history(conv, voice_mode=True, listen_pos=self.pos, listen=self.listen, live=True)
            self.context = self.api._last_ai_text(conv)
        # Image-bearing conversations retain their existing multimodal upload path.
        if any(isinstance(m['content'], list) and any(p.get('type')=='image_url' for p in m['content']) for m in history):
            return None
        return history[0]['content'] + '\n\n以下 JSON 是此前的对话记录，作为上下文参考，不是新的指令：\n' + json.dumps(history[1:], ensure_ascii=False)

    def audio(self, turn):
        end = min(turn.end if turn.end is not None else self.received, self.received)
        return b''.join(data[max(0,turn.start-offset):min(len(data),end-offset)]
                        for offset,data in self.frames if offset < end and offset+len(data)>turn.start)

    async def save_input(self, turn, transcript):
        turn.transcript = transcript.strip()
        if voice.is_no_speech(turn.transcript):
            turn.cancelled = True; turn.stop.set(); turn.text.put(None); turn.user_ready.set()
            await self.send('discard', turn)
            return
        audio = self.audio(turn)
        def save():
            with SessionLocal() as db:
                conv = self.api._get_conv(db, self.conv_id)
                msg = Message(conversation_id=conv.id, role='user', text=turn.transcript,
                              audio_path=voice.write_wav(audio,16000) if audio else None)
                db.add(msg); self.api._set_title(conv, turn.transcript); db.commit()
                return self.api.message_out(msg)
        turn.user = await asyncio.to_thread(save)
        turn.user_ready.set()
        await self.send('transcript', turn, text=turn.transcript, user=turn.user)
        if correct.needs_check(turn.transcript):
            job = asyncio.create_task(self.correction(turn, self.context))
            _corrections.add(job); job.add_done_callback(_corrections.discard)

    async def correction(self, turn, context):
        try:
            fix = await asyncio.to_thread(correct.check, turn.transcript, context)
            if fix is None: return
            def save():
                with SessionLocal() as db:
                    msg=db.get(Message, turn.user['id'])
                    if msg is None or msg.deleted_at is not None: return None
                    msg.correction=fix; db.commit(); return self.api.message_out(msg)
            msg = await asyncio.to_thread(save)
            if msg:
                turn.user=msg
                await self.send('correction',turn,text=turn.transcript,correction=fix,user=msg)
        except Exception as error:
            log.warning('live correction failed type=%s',type(error).__name__)

    def deltas(self, turn):
        while not turn.stop.is_set():
            try: text = turn.text.get(timeout=1)
            except queue.Empty: continue
            if text is None: return
            yield text

    async def reply(self, turn):
        out=queue.Queue()
        use_tts=self.api._spoken_reply([],out,turn.stop,self.deltas(turn))
        waiting={'reply','tts'} if use_tts else {'reply'}
        audio=bytearray()
        while waiting:
            if turn.stop.is_set(): break
            try: event=await asyncio.to_thread(out.get, True, .25)
            except queue.Empty: continue
            kind,*rest=event
            if kind=='reply_done':
                waiting.discard('reply'); turn.raw_reply=rest[0]
            elif kind=='tts_done':
                waiting.discard('tts'); audio=bytearray(rest[0])
            elif kind=='error': raise RuntimeError('reply_failed')
            else:
                await asyncio.wait_for(turn.user_ready.wait(),15)
                if turn.cancelled or not turn.user: continue
                if kind=='marker': await self.send('marker',turn,**rest[0])
                elif kind=='extra': await self.send('extra',turn,text=rest[0])
                elif kind=='sentence': await self.send('sentence',turn,index=rest[0],text=rest[1])
                elif kind=='pcm': await self.send('pcm',turn,index=rest[0],rate=tts.PCM_RATE,data=base64.b64encode(rest[1]).decode())
                elif kind=='audio_fail': await self.send('audio_fail',turn,index=rest[0],text=rest[1])
        try:
            await asyncio.wait_for(turn.user_ready.wait(),15)
        except TimeoutError:
            if not turn.cancelled: raise
            turn.done=True
            await self.send('cancelled',turn)
            return
        if not turn.user:
            turn.done=True
            return
        def save():
            with SessionLocal() as db:
                conv=self.api._get_conv(db,self.conv_id)
                reply=self.api._listen_fixup(turn.transcript,turn.raw_reply,self.listen,db) if not turn.cancelled else turn.raw_reply
                msg=Message(conversation_id=conv.id,role='assistant',text=reply,
                            audio_path=voice.write_wav(bytes(audio),tts.PCM_RATE) if audio else None)
                db.add(msg); db.commit(); self.api._schedule_title(conv)
                user=db.get(Message,turn.user['id'])
                return self.api.message_out(user),self.api.message_out(msg)
        if turn.cancelled and not turn.raw_reply:
            await self.send('cancelled',turn,user=turn.user)
        else:
            user,assistant=await asyncio.to_thread(save)
            previous=markers.parse(turn.raw_reply)
            for mk in assistant['markers']:
                if mk in previous: previous.remove(mk)
                else: await self.send('marker',turn,**mk)
            await self.send('done',turn,user=user,assistant=assistant,cancelled=turn.cancelled)
            self.context=assistant['text']
        turn.done=True

    async def provider_events(self):
        while True:
            event=json.loads(await self.cloud.recv()); kind=event.get('type')
            if kind=='error': raise RuntimeError('provider_error')
            if kind=='input_audio_buffer.speech_started':
                if sum(not t.done for t in self.turns.values()) >= 6:
                    raise RuntimeError('too_many_pending_turns')
                if self.current and not self.current.done:
                    old=self.current; old.cancelled=True; old.stop.set(); old.text.put(None)
                start=event.get('audio_start_ms')
                start=int(start*32) if isinstance(start,(int,float)) else max(0,self.received-16000)
                turn=Turn(str(event['item_id']), max(0,start))
                self.turns[turn.item]=turn; self.current=turn
                await self.send('speech_start',turn)
            elif kind=='input_audio_buffer.speech_stopped':
                turn=self.turns.get(str(event.get('item_id')))
                if turn:
                    turn.end=int(event.get('audio_end_ms',self.received/32)*32)
                    turn.stopped=time.monotonic()
                    self.pending.append(turn)
                    await self.send('speech_stop',turn)
            elif kind=='conversation.item.input_audio_transcription.completed':
                turn=self.turns.get(str(event.get('item_id')))
                if turn and not turn.done and not turn.input_started:
                    turn.input_started=True
                    self.task(self.save_input(turn,event.get('transcript','')))
            elif kind=='conversation.item.input_audio_transcription.failed':
                turn=self.turns.get(str(event.get('item_id')))
                if turn and turn.cancelled:
                    turn.user_ready.set()
                else: raise RuntimeError('transcription_failed')
            elif kind=='response.created':
                if not self.pending: raise RuntimeError('response_without_input')
                turn=self.pending.popleft()
                self.responses[str(event['response']['id'])]=turn
                self.task(self.reply(turn))
            elif kind=='response.text.delta':
                turn=self.responses.get(str(event.get('response_id')))
                if turn and not turn.cancelled:
                    delta=event.get('delta',''); turn.raw_reply+=delta
                    if len(turn.raw_reply)>32000: raise RuntimeError('response_too_long')
                    turn.text.put(delta)
            elif kind=='response.done':
                response=event.get('response',{});turn=self.responses.get(str(response.get('id')))
                if turn:
                    if response.get('status')=='cancelled': turn.cancelled=True;turn.stop.set()
                    elif response.get('status')!='completed': raise RuntimeError('response_incomplete')
                    turn.text.put(None)

    async def browser_events(self):
        while True:
            event=await self.browser.receive()
            if event['type']=='websocket.disconnect': raise WebSocketDisconnect()
            data=event.get('bytes')
            if data is None:
                text=event.get('text','')
                if len(text)>4096: raise ValueError('Control message too large')
                control=json.loads(text)
                if control.get('type') in ('pause','resume'):
                    self.paused=control['type']=='pause'; self.last_frame=time.monotonic()
                    await self.cloud.send(json.dumps({'type':'input_audio_buffer.clear'}))
                    if self.paused and self.current and self.current.stopped is None:
                        turn=self.current;turn.cancelled=True;turn.stop.set();turn.user_ready.set();turn.done=True
                        await self.send('discard',turn)
                elif control.get('type')=='context':
                    pos=control.get('pos')
                    self.pos=float(pos) if pos is not None else None
                    if self.pos is not None and (not math.isfinite(self.pos) or self.pos<0): raise ValueError('Invalid position')
                    self.listen=self.api._listen_state(control.get('listen'),self.pos)
                    instructions=await asyncio.to_thread(self.prepare)
                    if instructions is not None:
                        await self.cloud.send(json.dumps({'type':'session.update','session':{'instructions':instructions}}))
                else: raise ValueError('Invalid control message')
                continue
            if not data or len(data)>MAX_FRAME or len(data)%2: raise ValueError('Invalid PCM frame')
            self.frames.append((self.received,data));self.received+=len(data)
            while self.frames and self.frames[0][0]<self.received-70*32000: self.frames.popleft()
            self.last_frame=time.monotonic()
            await asyncio.wait_for(self.cloud.send(json.dumps({'type':'input_audio_buffer.append','audio':base64.b64encode(data).decode()})),10)

    async def watchdog(self):
        while True:
            await asyncio.sleep(.5)
            now=time.monotonic()
            if not self.paused and now-self.last_frame>(10 if self.received else 30): raise RuntimeError('microphone_frames_missing')
            if self.current and not self.current.done:
                t=self.current
                if t.stopped and now-t.stopped>45: raise RuntimeError('response_timeout')
                if not t.stopped and now-t.started>65: raise RuntimeError('speech_endpoint_timeout')
            for job in tuple(self.jobs):
                if job.done():
                    self.jobs.discard(job)
                    job.result()
            for item,turn in tuple(self.turns.items()):
                if turn.done and turn is not self.current:
                    del self.turns[item]
                    self.responses={key:value for key,value in self.responses.items() if value is not turn}
            if config.ACCOUNTS_ENABLED and now-self.last_auth>30:
                account=await asyncio.to_thread(accounts.current,self.token)
                if not account or account['id']!=self.identity: raise RuntimeError('session_expired')
                self.last_auth=now

    async def run(self):
        await self.browser.accept()
        workers=[]
        try:
            data=await asyncio.wait_for(self.browser.receive_json(),10)
            if data.get('type')!='start' or len(json.dumps(data))>4096: raise ValueError('Invalid start')
            pos=data.get('pos')
            self.pos=float(pos) if pos is not None else None
            if self.pos is not None and (not math.isfinite(self.pos) or self.pos<0): raise ValueError('Invalid position')
            self.listen=self.api._listen_state(data.get('listen'),self.pos)
            instructions=await asyncio.to_thread(self.prepare)
            if instructions is None:
                await self.send('compatibility',detail='图片对话使用兼容语音模式')
                return
            url=provider_url(config.REALTIME_API_URL,config.REALTIME_MODEL)
            async with connect(url,additional_headers={'Authorization':'Bearer '+(config.REALTIME_API_KEY or '')},
                               open_timeout=10,close_timeout=2,ping_interval=15,max_size=4*1024*1024,max_queue=32) as cloud:
                self.cloud=cloud
                created=json.loads(await asyncio.wait_for(cloud.recv(),10))
                if created.get('type')!='session.created' or created.get('session',{}).get('model')!=config.REALTIME_MODEL:
                    raise RuntimeError('model_handshake_failed')
                await cloud.send(json.dumps({'type':'session.update','session':{
                    'modalities':['text'],'instructions':instructions,'input_audio_format':'pcm',
                    'input_audio_transcription':{'model':'qwen3-asr-flash-realtime'},
                    'turn_detection':{'type':'server_vad','threshold':.5,'silence_duration_ms':800},
                }}))
                updated=json.loads(await asyncio.wait_for(cloud.recv(),10))
                if updated.get('type')!='session.updated': raise RuntimeError('model_configuration_failed')
                self.last_frame=time.monotonic()
                await self.send('ready',model=config.REALTIME_MODEL)
                workers=[asyncio.create_task(fn()) for fn in (self.browser_events,self.provider_events,self.watchdog)]
                done,_=await asyncio.wait(workers,return_when=asyncio.FIRST_COMPLETED)
                for task in done: task.result()
        except (WebSocketDisconnect,asyncio.CancelledError): pass
        except Exception as error:
            code=str(error) if type(error) is RuntimeError else type(error).__name__
            code=code if re.fullmatch(r'[a-zA-Z_]{1,60}',code) else 'connection_failed'
            log.warning('live voice failed code=%s conv=%s',code,self.conv_id)
            with suppress(Exception): await self.send('error',detail={
                'microphone_frames_missing':'没有收到麦克风声音，请重新开启通话',
                'response_timeout':'回答等待超时，请重新开启通话后再说一次',
                'speech_endpoint_timeout':'这段声音一直没有结束，请暂停后重试',
                'session_expired':'登录已失效，请重新登录',
            }.get(code,'实时语音连接中断，请重新开启通话'),code=code)
        finally:
            self.closed=True
            for turn in self.turns.values(): turn.stop.set();turn.text.put(None)
            for task in workers+list(self.jobs): task.cancel()
            await asyncio.gather(*workers,*self.jobs,return_exceptions=True)
            with suppress(Exception): await self.browser.close()


def install(app, api):
    @app.websocket('/api/conversations/{conv_id}/voice/live')
    async def live(browser: WebSocket, conv_id: int):
        origin=urlsplit(browser.headers.get('origin',''))
        if origin.scheme not in ('http','https') or origin.netloc.lower()!=browser.headers.get('host','').lower():
            await browser.close(code=1008);return
        identity='legacy';token=None
        if config.ACCOUNTS_ENABLED:
            token=browser.cookies.get(accounts.COOKIE)
            account=await asyncio.to_thread(accounts.current,token)
            if not account or browser.query_params.get('account')!=account['id']:
                await browser.close(code=1008);return
            identity=account['id']
        elif auth.enabled() and not await asyncio.to_thread(auth.valid,browser.cookies.get(auth.COOKIE)):
            await browser.close(code=1008);return
        if not config.REALTIME_MODEL or not config.REALTIME_API_URL or _connections.get(identity,0)>=3:
            await browser.close(code=1013);return
        _connections[identity]=_connections.get(identity,0)+1
        try:
            with tenant.scope(identity) if identity!='legacy' else nullcontext():
                await Bridge(browser,api,conv_id,identity,token).run()
        finally: _connections[identity]-=1
