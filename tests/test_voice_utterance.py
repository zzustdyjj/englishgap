import asyncio
import time
from test_voice_resilience import bridge,dispatch


def test_pause_resume_is_one_input_and_never_corrects_or_answers_a_fragment():
    async def scenario():
        b=bridge();saved=[]
        async def save(turn,text):
            saved.append(text);turn.transcript=text;turn.user={'id':1};turn.user_ready.set()
        b.save_input=save
        await dispatch(b,[{'type':'input_audio_buffer.speech_started','item_id':'a','audio_start_ms':0},
            {'type':'input_audio_buffer.speech_stopped','item_id':'a','audio_end_ms':2000},
            {'type':'conversation.item.input_audio_transcription.completed','item_id':'a','transcript':'Many people were walking, running and enjoying.'}])
        first=b.current
        assert not saved and not any(e['type']=='response.create' for e in b.cloud.sent)
        await dispatch(b,[{'type':'input_audio_buffer.speech_started','item_id':'b','audio_start_ms':4000},
            {'type':'input_audio_buffer.speech_stopped','item_id':'b','audio_end_ms':5000},
            {'type':'conversation.item.input_audio_transcription.completed','item_id':'b','transcript':'The fresh air.'}])
        assert b.current is first and not first.cancelled
        first.utterance.parts[-1].stopped=time.monotonic()-4
        await b.finalize_utterance(first)
        assert len(saved)==1 and 'enjoying the fresh air' in saved[0]
        assert len([e for e in b.cloud.sent if e['type']=='response.create'])==1
        for job in b.jobs:job.cancel()
        await asyncio.gather(*b.jobs,return_exceptions=True)
    asyncio.run(scenario())


def test_fragment_order_and_waiting_for_late_asr():
    from app.voice_utterance import Utterance
    u=Utterance();a=u.start('a',0);a.stopped=time.monotonic()-1
    b=u.start('b',100);b.stopped=time.monotonic()-4;b.text='The fresh air.'
    assert not u.ready
    a.text='Many people were enjoying.'
    assert u.ready and u.text=='Many people were enjoying the fresh air.'
    assert u.grace==2.4
    v=Utterance();p=v.start('short',0);p.text='Yes.';p.stopped=time.monotonic()
    assert v.grace==.4
    sentences=Utterance();sentences.start('a',0).text='Today is Saturday.'
    sentences.start('b',10).text='The weather is warm.'
    assert sentences.text=='Today is Saturday. The weather is warm.'


def test_new_single_turn_clears_old_combined_provider_instructions():
    from test_voice_response_ownership import ready
    from app.voice_utterance import Utterance
    import json
    async def scenario():
        b=bridge();b.instructions='Tutor base'
        a=ready(b,'a');a.utterance=Utterance()
        a.utterance.start('1',0).text='Old beginning.';a.utterance.start('2',100).text='Old end.'
        await b.request_response()
        assert 'Old beginning' in next(e['session']['instructions'] for e in b.cloud.sent if e['type']=='session.update')
        b.response_owner=None
        ready(b,'b');await b.request_response()
        updates=[e['session']['instructions'] for e in b.cloud.sent if e['type']=='session.update']
        assert updates[-1]=='Tutor base'
    asyncio.run(scenario())


def test_hangup_keeps_recognized_unsealed_input_without_correction():
    async def scenario():
        b=bridge();saved=[]
        async def save(turn,text):saved.append((text,turn.input_incomplete))
        b.save_input=save
        await dispatch(b,[{'type':'input_audio_buffer.speech_started','item_id':'a'},
                         {'type':'input_audio_buffer.speech_stopped','item_id':'a'},
                         {'type':'conversation.item.input_audio_transcription.completed','item_id':'a','transcript':'My unfinished thought.'}])
        await b.flush_pending_inputs();await b.flush_pending_inputs()
        assert saved==[('My unfinished thought.',True)]
        for job in b.jobs:job.cancel()
        await asyncio.gather(*b.jobs,return_exceptions=True)
    asyncio.run(scenario())


def test_two_segments_persist_one_message_and_correct_full_expression_once(monkeypatch):
    from test_flow import client,new_conv
    from app import main,realtime_voice
    from test_voice_resilience import Browser,Cloud
    cid=new_conv();checked=[]
    monkeypatch.setattr(realtime_voice.correct,'needs_check',lambda _,spoken=False:True)
    monkeypatch.setattr(realtime_voice.correct,'check',lambda text,context,spoken=False:checked.append(text))
    async def scenario():
        b=realtime_voice.Bridge(Browser(),main,cid,'legacy',None);b.cloud=Cloud();b.context=''
        b.frames.append((0,b'\0\x10'*80000));b.received=160000
        await dispatch(b,[{'type':'input_audio_buffer.speech_started','item_id':'a','audio_start_ms':0},
            {'type':'input_audio_buffer.speech_stopped','item_id':'a','audio_end_ms':2000},
            {'type':'conversation.item.input_audio_transcription.completed','item_id':'a','transcript':'Many people were enjoying.'},
            {'type':'input_audio_buffer.speech_started','item_id':'b','audio_start_ms':3500},
            {'type':'input_audio_buffer.speech_stopped','item_id':'b','audio_end_ms':5000},
            {'type':'conversation.item.input_audio_transcription.completed','item_id':'b','transcript':'The fresh air.'}])
        assert not checked and not client.get(f'/api/conversations/{cid}').json()['messages']
        previous_corrections=set(realtime_voice._corrections)
        b.current.utterance.parts[-1].stopped=time.monotonic()-4
        await b.finalize_utterance(b.current)
        await asyncio.wait_for(asyncio.gather(*(realtime_voice._corrections-previous_corrections)),3)
        for job in b.jobs:job.cancel()
        await asyncio.gather(*b.jobs,return_exceptions=True)
    asyncio.run(scenario())
    messages=client.get(f'/api/conversations/{cid}').json()['messages']
    assert len(messages)==1 and messages[0]['audio_url']
    assert checked==['Many people were enjoying the fresh air.']==[messages[0]['text']]
