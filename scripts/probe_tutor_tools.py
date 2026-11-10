"""Synthetic realtime function-call probe; no app/database imports or user recordings."""
import argparse
import asyncio
import json
import time
import sys
from pathlib import Path
from dotenv import dotenv_values
from websockets.asyncio.client import connect
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.realtime_probe import endpoint

from app.tutor.planner import TOOL, CONTROL_RULES
from app.tutor.analysis_tool import TOOL as ANALYSIS_TOOL
from app.tutor.policy import RULES

CASES=['最后一句慢放两遍，不要解释，等我回答。','Today I went to the library.',
       '别急，刚才那句话再来一遍。','只读英文，读完等我，不要加中文。',
       '这次通话都用简单词和短句。','今天都慢一点，以后不用记住。','以后尽量用简单词，别讲太复杂。',
       '取消今天的语速要求，恢复平时的。','刚刚那句换一个更简单的说法。','重新示范 freezing 这个词，不是剪原声。',
       '我刚才那句的重音对吗，帮我听一下。','你刚才那句话为什么听起来连在一起？分析一下连读。',
       '刚刚我说的被识别错了，你听一下录音，不要替我改语法。','先把最后一句重复一遍，再等我跟读。',
       '读三遍，每遍之间停两秒，别解释。','我路过一家文创店，不知道用英语怎么说。',
       '电动车快到实验室时没电了，英语怎么说才自然？','I am tired today, but I finally finished my experiment.',
       'Wait me a minute. I need to find my notebook.','这句解释详细一点，下句还按平时的短句来。']


async def run(args):
    env=dotenv_values(args.env_file)
    key=env.get('REALTIME_API_KEY') or env.get('LLM_API_KEY')
    if not key: raise ValueError('No configured credential')
    url=endpoint(workspace=args.workspace,model=args.model)
    results=[]
    for prompt in args.prompt or (CASES if args.suite else CASES[:2]):
        start=time.perf_counter()
        async with connect(url,additional_headers={'Authorization':'Bearer '+key},open_timeout=10,close_timeout=2) as ws:
            async def recv():return json.loads(await asyncio.wait_for(ws.recv(),20))
            await recv()
            await ws.send(json.dumps({'type':'session.update','session':{'modalities':['text'],'turn_detection':None,
                'instructions':RULES+CONTROL_RULES+'\nLast heard sentence: It was freezing and really windy. The user prefers common vocabulary and short sentences. Ordinary chat: respond naturally, no automatic role-play.',
                'tools':[TOOL,ANALYSIS_TOOL]}}))
            event=await recv()
            if event['type']!='session.updated':
                results.append({'configuration':event['type'],'code':event.get('error',{}).get('code')});continue
            await ws.send(json.dumps({'type':'conversation.item.create','item':{'type':'message','role':'user','content':[{'type':'input_text','text':prompt}]}}))
            sent=time.perf_counter()
            await ws.send(json.dumps({'type':'response.create'}))
            text='';calls=[];first=None
            while True:
                event=await recv();kind=event['type']
                if kind=='error':
                    results.append({'error_code':event.get('error',{}).get('code')});break
                if kind=='response.text.delta':text+=event.get('delta','');first=first or time.perf_counter()
                if kind=='response.function_call_arguments.done':calls.append({'name':event.get('name'),'arguments':event.get('arguments')});first=first or time.perf_counter()
                if kind=='response.done':
                    results.append({'prompt':prompt,'text':text,'calls':calls,'first_output_ms':round(1000*((first or time.perf_counter())-sent)),
                                    'response_done_ms':round(1000*(time.perf_counter()-sent)),
                                    'elapsed_ms':round(1000*(time.perf_counter()-start))});break
    print(json.dumps(results,ensure_ascii=False,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--env-file',required=True);p.add_argument('--workspace',required=True)
    p.add_argument('--model',default='qwen3.8-omni-flash-realtime');p.add_argument('--suite',action='store_true');p.add_argument('--prompt',action='append');args=p.parse_args()
    try:asyncio.run(run(args))
    except Exception as exc:
        print(json.dumps({'error_type':type(exc).__name__}))
        raise SystemExit(1)
