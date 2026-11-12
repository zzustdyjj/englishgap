import asyncio,json
from app.voice_interruption_gate import InterruptionGate


class Detector:
    def __init__(self):self.sent=[];self.gate=None
    async def send(self,raw):
        packet=json.loads(raw);self.sent.append(packet)
        if packet['type']=='input_audio_buffer.clear':self.gate.cleared.set()


def test_filler_does_not_cancel_and_confirmed_speech_replays_onset_once():
    async def scenario():
        detector=Detector();forwarded=[];interrupts=[]
        async def forward(data):forwarded.append(data)
        async def interrupt():interrupts.append(True)
        gate=InterruptionGate(detector,forward,interrupt);detector.gate=gate
        await gate.feed(b'initial')
        assert forwarded==[b'initial']
        await gate.set_playing(True)
        await gate.feed(b'\0\0'*1600);await gate.feed(b'\x00\x10'*1600)
        assert forwarded==[b'initial'] and not interrupts
        await gate.confirm()
        assert len(interrupts)==1 and b''.join(forwarded[1:])==b'\0\0'*1600+b'\x00\x10'*1600
        await gate.confirm();assert len(interrupts)==1
        await gate.feed(b'next');assert forwarded[-1]==b'next'
        await gate.set_playing(False)
        await gate.confirm();assert len(interrupts)==1
        await gate.feed(b'Yes');assert forwarded[-1]==b'Yes'
        assert not any('turn_detection' in x.get('session',{}) for x in detector.sent)
    asyncio.run(scenario())


def test_late_detector_event_during_clear_cannot_interrupt_new_playback():
    async def scenario():
        detector=Detector();interrupts=[]
        async def noop(*args):pass
        async def interrupt():interrupts.append(True)
        gate=InterruptionGate(detector,noop,interrupt)
        async def delayed_clear(raw):
            await gate.confirm()
            gate.cleared.set()
        detector.send=delayed_clear
        await gate.set_playing(True)
        assert not interrupts
    asyncio.run(scenario())


def test_pause_discards_pending_onset_and_blocks_late_detection_and_boundary_flush():
    async def scenario():
        detector=Detector();forwarded=[];interrupts=[]
        async def forward(data):forwarded.append(data)
        async def interrupt():interrupts.append(True)
        gate=InterruptionGate(detector,forward,interrupt);detector.gate=gate
        await gate.set_playing(True)
        await gate.feed(b'\x00\x20'*1600)
        await gate.set_paused(True)
        await gate.confirm();await gate.feed(b'\x00\x20'*1600)
        await gate.set_playing(False)
        assert not forwarded and not interrupts and not gate.onset
        await gate.set_playing(True)
        await gate.confirm();assert not interrupts
        await gate.set_paused(False)
        await gate.feed(b'\x00\x10'*1600);await gate.confirm()
        assert len(interrupts)==1 and forwarded==[b'\x00\x10'*1600]
    asyncio.run(scenario())


def test_playback_end_never_promotes_unconfirmed_loud_filler():
    async def scenario():
        detector=Detector();forwarded=[]
        async def forward(data):forwarded.append(data)
        async def interrupt():raise AssertionError('Unexpected interruption')
        gate=InterruptionGate(detector,forward,interrupt);detector.gate=gate
        await gate.set_playing(True)
        await gate.feed(b'\x00\x20'*1600)
        await gate.set_playing(False)
        await gate.confirm()
        assert not forwarded
        await gate.feed(b'\x00\x10'*1600)
        assert forwarded==[b'\x00\x10'*1600]
    asyncio.run(scenario())
