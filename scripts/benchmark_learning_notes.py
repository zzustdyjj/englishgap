"""Explicit live probe only. Synthetic data; never writes learning data."""
import argparse
import importlib.util
import json
import statistics
import sys
import time
from pathlib import Path

p=argparse.ArgumentParser()
p.add_argument('--code',required=True)
p.add_argument('--module',required=True)
p.add_argument('--output',required=True)
args=p.parse_args()
sys.path.insert(0,args.code)
spec=importlib.util.spec_from_file_location('app._notes_probe',args.module)
notes=importlib.util.module_from_spec(spec);spec.loader.exec_module(notes)
cases=[
 ('word','freezing 在这里什么意思？','It was freezing. 这里 freezing 是特别冷。',[], '单词'),
 ('expression','电动车快到实验室没电了，怎么说？','My electric bike ran out of battery just before I got to the lab.',[], '表达'),
 ('grammar','为什么是 wait for me，不能 wait me？','Wait 后面跟等待的人要加 for，例如 wait for me.',[], '语法'),
 ('chat','今天跑步挺开心的。','That sounds lovely! Where did you run?',[], None),
 ('repeat','刚才那句慢点再说一遍。','My electric bike ran out of battery.',[], None),
 ('reference','它在这里什么意思？','这里 run 表示经营一家店。',[{'role':'assistant','text':'I run a small shop. 你想问 run 吗？'}], '单词'),
]
rows=[]
for round_no in range(2):
 for name,user,reply,history,expected in cases:
  models=['qwen-flash','qwen3.5-flash']
  if round_no:models.reverse()
  for model in models:
   start=time.perf_counter()
   try:
    raw=notes.analyze({'user':user,'assistant':reply,'history':history},model)
    value=notes.normalize(raw)
    ok=(value or {}).get('type')==expected and (expected is None or value is not None)
    row={'model':model,'case':name,'round':round_no,'ms':round((time.perf_counter()-start)*1000),'valid_type':ok,'raw':raw}
   except Exception as e:row={'model':model,'case':name,'round':round_no,'error':type(e).__name__}
   rows.append(row)
   print(json.dumps(row,ensure_ascii=False),flush=True)
Path(args.output).write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
for model in ['qwen-flash','qwen3.5-flash']:
 r=[x for x in rows if x['model']==model];times=[x['ms'] for x in r if 'ms' in x]
 print(json.dumps({'model':model,'cases':len(r),'correct_type':sum(x.get('valid_type',False) for x in r),'median_ms':statistics.median(times) if times else None,'max_ms':max(times) if times else None}),flush=True)
