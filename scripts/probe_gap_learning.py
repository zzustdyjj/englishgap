"""Synthetic-only semantic probe. Never reads or writes users' learning stores."""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

os.environ['DATA_DIR']=tempfile.mkdtemp(prefix='englishgap-semantic-probe-')
os.environ['ACCOUNTS_ENABLED']='0'
os.environ['GAP_LEARNING_DEV']='1'
from app import llm,config
from app.prompts import EXTRACT_SYSTEM

cases=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
rules=Path(sys.argv[2]).read_text(encoding='utf-8')
output=Path(sys.argv[3])


def run(case):
    start=time.monotonic()
    user='本次待整理用户消息ID为2；没有旧GAP。不要输出 reviews。\n'+json.dumps(case['messages'],ensure_ascii=False)
    try:
        # Existing model transport/credentials; synthetic messages only.
        for attempt in range(2):
            try:
                raw=llm.parse_json(llm.complete([{'role':'system','content':EXTRACT_SYSTEM+rules},
                    {'role':'user','content':user}],model=config.ORGANIZE_MODEL))
                from app.gap_learning.prompts import validate_payload
                validate_payload(raw)
                break
            except llm.LLMError:
                if attempt:raise
        items=[x for x in raw.get('items',[]) if isinstance(x,dict)]
        valid=[x for x in items if isinstance(x.get('learning'),dict)
               and x['learning'].get('source_id')==2
               and x['learning'].get('intent') not in {'exploration','control','unknown'}]
        # Exercise the actual source/intent validator in an isolated temporary DB.
        from app.db import SessionLocal
        from app.models import Message,Conversation
        from app.gap_learning.evidence import validate_evidence
        accepted=[]
        with SessionLocal() as db:
            conv=Conversation(title='Synthetic semantic probe');db.add(conv);db.flush()
            mapping={}
            for message in case['messages']:
                m=Message(conversation_id=conv.id,role=message['role'],text=message['text'])
                db.add(m);db.flush();mapping[message['id']]=m.id
            for record in valid:
                draft=dict(record['learning'])
                draft['source_id']=mapping.get(draft['source_id'],-999)
                draft['context_ids']=[mapping.get(i,-999) for i in draft.get('context_ids',[])]
                if validate_evidence(db,draft):accepted.append(record)
            db.rollback()
        return {'id':case['id'],'expected_enroll':case['expected_enroll'],
            'proposed_enroll':bool(valid),'accepted_enroll':bool(accepted),
            'items':items,'seconds':round(time.monotonic()-start,2)}
    except Exception as error:
        return {'id':case['id'],'error_type':type(error).__name__,'seconds':round(time.monotonic()-start,2)}


from app.db import init_db
init_db()
with ThreadPoolExecutor(max_workers=3) as pool:
    results=list(pool.map(run,cases))
output.write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
errors=[x['id'] for x in results if 'error_type' in x]
false_positive=[x['id'] for x in results if not x.get('expected_enroll',True) and x.get('proposed_enroll')]
misses=[x['id'] for x in results if x.get('expected_enroll') and not x.get('proposed_enroll')]
duplicate=[x['id'] for x in results if len(x.get('items',[]))>1]
print(json.dumps({'cases':len(results),'errors':errors,'model_false_positive':false_positive,
    'model_misses':misses,'accepted_false_positive':[x['id'] for x in results
        if not x.get('expected_enroll',True) and x.get('accepted_enroll')],
    'accepted_misses':[x['id'] for x in results if x.get('expected_enroll') and not x.get('accepted_enroll')],
    'multiple_proposals':duplicate},ensure_ascii=False),flush=True)
