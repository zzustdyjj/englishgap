"""Generate reference-dependent teaching only after resolving the actual heard sentence."""
from dataclasses import replace
import json
import re
from .. import llm


def ground_content(plan,ctx):
    if not plan.sentence_ids:return plan
    steps=[]
    for step in plan.draft.steps:
        if step.kind not in {'rephrase','explain'}:
            steps.append(step);continue
        instructions='''根据已核实的目标原句和用户要求，生成本次教学内容。只返回JSON {"text":"实际要说的话"}。
rephrase是更换表达；explain是解释原句。不要把上下文元信息读出；不要客套开头；不得自行换成其他句子。
用户要求只英文就只英文，要求不解释就不解释。只生成当前步骤，不预写学生后续回答。'''
        from . import coaching
        if coaching.enabled():
            from ..db import SessionLocal
            with SessionLocal() as db:
                instructions += coaching.prompt_block(db, ctx)
        raw=llm.parse_json(llm.complete([{'role':'system','content':instructions},{'role':'user','content':json.dumps({
                'target_sentence':plan.target_text,'request':ctx.user_text,'operation':step.kind,
                'constraints':plan.draft.constraints.model_dump()},ensure_ascii=False)}]))
        text=raw.get('text')
        if not isinstance(text,str) or not text.strip() or len(text)>3000:raise ValueError('Unusable grounded content')
        if plan.draft.constraints.no_chinese and re.search('[一-鿿]',text):raise ValueError('Grounded content violates language requirement')
        steps.append(step.model_copy(update={'text':text}))
    return replace(plan,draft=plan.draft.model_copy(update={'steps':steps}))
