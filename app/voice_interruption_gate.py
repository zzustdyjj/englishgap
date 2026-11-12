"""Fixed semantic detector screens audio only during actual assistant playback.

The primary connection stays acoustic so short answers remain valid. This second
connection cannot generate responses, transcribe, call tools or write messages.
"""
import asyncio
import base64
from collections import deque
import json


class InterruptionGate:
    def __init__(self, detector, forward, interrupt):
        self.detector,self.forward,self.interrupt=detector,forward,interrupt
        self.playing=False;self.paused=False;self.accepting=False;self.latched=False
        self.lock=asyncio.Lock();self.cleared=asyncio.Event()
        self.onset=deque();self.size=0

    async def set_playing(self, playing):
        async with self.lock:
            if playing==self.playing:return
            self.accepting=False
            self.playing=playing
            if not playing:
                # Never promote unconfirmed playback audio merely because it is
                # loud. New audio after playback goes directly to the primary.
                self.onset.clear();self.size=0;self.latched=False
                return
            self.latched=False;self.onset.clear();self.size=0
            if self.paused:return
            await self.reset_detector()

    async def reset_detector(self):
        self.cleared.clear()
        await asyncio.wait_for(self.detector.send(json.dumps({'type':'input_audio_buffer.clear'})),3)
        await asyncio.wait_for(self.cleared.wait(),3)
        self.accepting=True

    async def set_paused(self, paused):
        async with self.lock:
            self.paused=paused;self.accepting=False;self.latched=False
            self.onset.clear();self.size=0
            if not paused and self.playing:await self.reset_detector()

    async def feed(self, data):
        async with self.lock:
            if self.paused:return
            if not self.playing or self.latched:
                await self.forward(data)
                return
            self.onset.append(data);self.size+=len(data)
            # Keep up to two seconds including the syllables before semantic onset.
            while len(self.onset)>1 and self.size>64000:self.size-=len(self.onset.popleft())
            await asyncio.wait_for(self.detector.send(json.dumps({'type':'input_audio_buffer.append',
                'audio':base64.b64encode(data).decode()})),10)

    async def confirm(self):
        # Check before the lock too: events preceding clear acknowledgment belong
        # to the previous playback epoch and must not wait then become valid.
        if self.paused or not self.playing or not self.accepting or self.latched:return
        async with self.lock:
            if self.paused or not self.playing or not self.accepting or self.latched:return
            self.latched=True
            await self.interrupt()
            for data in self.onset:await self.forward(data)
            self.onset.clear();self.size=0

    async def events(self):
        while True:
            event=json.loads(await self.detector.recv())
            if event.get('type')=='input_audio_buffer.cleared':self.cleared.set()
            elif event.get('type')=='input_audio_buffer.speech_started':await self.confirm()
            elif event.get('type')=='error':raise RuntimeError('provider_error')
