"""Compare endpoint modes with synthetic/consented fixtures and labelled ends; no production DB."""
import argparse
import asyncio
import base64
import json
from pathlib import Path
import sys
import time
import wave
from dotenv import dotenv_values
from websockets.asyncio.client import connect
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.realtime_probe import endpoint
from app.tutor.endpointing import summarize_trials


async def trial(case,mode,key,url,root):
    result={'case':case['name'],'mode':mode,'expects_speech':case['expects_speech'],
            'speech_end_truth_ms':case.get('speech_end_truth_ms'),'responses':0,'response_start_ms':None}
    try:
        with wave.open(str(root/case['file'])) as f:
            if (f.getframerate(),f.getnchannels(),f.getsampwidth())!=(16000,1,2):raise ValueError('Need 16k mono PCM')
            pcm=f.readframes(f.getnframes())
        async with connect(url,additional_headers={'Authorization':'Bearer '+key},open_timeout=10,close_timeout=2) as ws:
            async def recv():return json.loads(await asyncio.wait_for(ws.recv(),15))
            await recv()
            await ws.send(json.dumps({'type':'session.update','session':{'modalities':['text'],'instructions':'Reply briefly in English.',
                'input_audio_format':'pcm','input_audio_transcription':{'model':'qwen3-asr-flash-realtime'},
                'turn_detection':{'type':mode,'threshold':.5,'silence_duration_ms':800}}}))
            event=await recv()
            if event['type']!='session.updated':raise RuntimeError('mode_rejected')
            start=time.monotonic();result['transcripts']=[]
            async def collect():
                while True:
                    ev=await recv();kind=ev['type']
                    if kind=='error':raise RuntimeError('provider_error')
                    if kind=='response.created':
                        result['responses']+=1
                        if result['response_start_ms'] is None:result['response_start_ms']=round((time.monotonic()-start)*1000)
                    if kind=='conversation.item.input_audio_transcription.completed':result['transcripts'].append(ev.get('transcript',''))
            reader=asyncio.create_task(collect())
            try:
                data=pcm+bytes(32000*3)
                frame=6400 if case.get('background_frames') else 3200
                for off in range(0,len(data),frame):
                    if reader.done():reader.result()
                    await ws.send(json.dumps({'type':'input_audio_buffer.append','audio':base64.b64encode(data[off:off+frame]).decode()}))
                    await asyncio.sleep(max(0,start+(off+min(frame,len(data)-off))/32000-time.monotonic()))
                await asyncio.sleep(.5)
                if reader.done():reader.result()
            finally:
                reader.cancel();await asyncio.gather(reader,return_exceptions=True)
    except Exception as exc:result['error_type']=type(exc).__name__
    return result


async def main(args):
    cases=json.loads(Path(args.manifest).read_text(encoding='utf-8-sig'))
    env=dotenv_values(args.env_file);key=env.get('REALTIME_API_KEY') or env.get('LLM_API_KEY')
    if not key:raise ValueError('Credential unavailable')
    gate=asyncio.Semaphore(3);results=[]
    async def run(case,mode,n):
        async with gate:
            row=await trial(case,mode,key,endpoint(workspace=args.workspace,model=args.model),Path(args.manifest).parent)
            row['round']=n;results.append(row)
            print(json.dumps({'completed':len(results),'case':case['name'],'mode':mode,'error':row.get('error_type')},ensure_ascii=False),flush=True)
    await asyncio.gather(*(run(c,m,n) for c in cases for m in ('server_vad','semantic_vad') for n in range(1,args.repeats+1)))
    report={'synthetic_only':True,'model':args.model,'trials':results,
            'summary':{m:summarize_trials([r for r in results if r['mode']==m]) for m in ('server_vad','semantic_vad')}}
    Path(args.output).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report['summary'],ensure_ascii=False),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--manifest',required=True);p.add_argument('--env-file',required=True)
    p.add_argument('--workspace',required=True);p.add_argument('--output',required=True)
    p.add_argument('--model',default='qwen3.8-omni-flash-realtime');p.add_argument('--repeats',type=int,default=3)
    asyncio.run(main(p.parse_args()))
