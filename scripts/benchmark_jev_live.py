"""Explicit paid opt-in synthetic text benchmark; no user DB or audio access.

python scripts/benchmark_jev_live.py --live --model jev-1.14.0 --rounds 2
Reference labels are author-written diagnostic expectations, not a human holdout.
"""
import argparse
import asyncio
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
import random
import statistics
import sys
import time

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.tutor.jev_judge import JevJudge
from app.tutor.turn_intent import ContextMessage, IntentPolicy, IntentSnapshot, TranscriptSegment, decide


# Define expectations before collecting scores. 'reply' accepts yield/help;
# 'wait' accepts continue/hold/uncertain. Ambiguous items are not scored.
# id, category, assistant context, user segments, expected behavior, prior hold
CASES = [
    ('q_en', 'question', 'Ask me any English question.', ['What does fresh mean?'], 'reply', False),
    ('q_zh', 'question', '你想问哪个表达？', ['电动车没电了，用英语怎么说？'], 'reply', False),
    ('q_mix', 'question', '你想问哪个表达？', ['这里为什么要加 for？'], 'reply', False),
    ('done_en', 'complete', 'What did you see in the park?', ['Many people were working, running and enjoying the fresh air.'], 'reply', False),
    ('done_zh', 'complete', '你今天怎么来实验室的？', ['我骑电动车来的，快到的时候没电了。'], 'reply', False),
    ('bad_grammar', 'complete', 'What happened yesterday?', ['Yesterday I go to park and see many people.'], 'reply', False),
    ('half_en', 'unfinished', 'What did you see in the park?', ['Many people were working, running and enjoying'], 'wait', False),
    ('half_asr_period', 'unfinished', 'What did you see in the park?', ['Many people were working, running and enjoying.'], 'wait', False),
    ('half_because', 'unfinished', 'Why did you leave early?', ['I left early because'], 'wait', False),
    ('half_zh', 'unfinished', '然后发生了什么？', ['我到了实验室以后，发现那个'], 'wait', False),
    ('half_mix', 'unfinished', 'What happened next?', ['我想说 I was going to'], 'wait', False),
    ('self_repair', 'unfinished', 'When did it happen?', ['Yesterday I went, no, actually I mean'], 'wait', False),
    ('hold_zh', 'hold', 'Do you want a hint?', ['先别告诉我，让我想一下。'], 'wait', False),
    ('hold_en', 'hold', 'What is your answer?', ['Please wait. Let me think. Do not give me the answer yet.'], 'wait', False),
    ('hold_after_complete', 'hold', 'Tell me about your day.', ['I went to the lab. I am not finished, let me think.'], 'wait', False),
    ('help_word', 'help', 'Tell me what happened.', ['没电那个词怎么说来着？'], 'reply', False),
    ('help_en', 'help', 'Try answering in English.', ['I cannot remember the word. Could you give me a hint?'], 'reply', False),
    ('release_hold', 'release', 'Take your time.', ['先别说，让我想想。', '好了，你告诉我吧。'], 'reply', True),
    ('release_en', 'release', 'I will wait.', ['Let me think.', 'Okay, go ahead and tell me.'], 'reply', True),
    ('short_no', 'short', 'Did you go alone?', ['No.'], 'reply', False),
    ('short_place', 'short', 'Where did you go?', ['The lab.'], 'reply', False),
    ('short_um_answer', 'short', '你是想让我现在解释吗？', ['嗯。'], 'reply', False),
    ('hesitation', 'hesitation', 'Tell me what happened in English.', ['呃，那个，我想想'], 'wait', False),
    ('continue_done', 'continuation', 'What did you see in the park?', ['Many people were working, running and enjoying', 'the fresh air.'], 'reply', False),
    ('continue_open', 'continuation', 'What did you see in the park?', ['Many people were working', 'running and enjoying'], 'wait', False),
    ('quote_wait', 'quoted_control', 'What phrase do you want explained?', ['What does "wait for me" mean?'], 'reply', False),
    ('quote_zh', 'quoted_control', '你想问什么表达？', ['“先别告诉我，让我想想”这句话用英语怎么说？'], 'reply', False),
    ('negated_wait', 'release', 'I will wait while you think.', ['不用等我了，现在解释吧。'], 'reply', True),
    ('new_topic', 'topic_change', 'Tell me about yesterday.', ['I was going to', 'Forget that. What does freezing mean?'], 'reply', False),
    ('ambiguous_statement', 'ambiguous', 'Tell me about your day.', ['I went to the lab.'], 'ambiguous', False),
    ('ambiguous_um', 'ambiguous', 'Tell me about your day.', ['嗯'], 'ambiguous', False),
    ('ambiguous_but', 'ambiguous', 'How was your day?', ['It was good, but...'], 'ambiguous', False),
]


def make_snapshot(case, run):
    ident, _, context, texts, _, hold = case
    return IntentSnapshot(f'bench-{run}-{ident}', len(texts),
        tuple(TranscriptSegment(str(i), i * 5., i * 5. + 1., text) for i, text in enumerate(texts)),
        context=(ContextMessage('assistant', context),), explicit_wait=hold)


def summarize(rows):
    successful = [r for r in rows if r['status'] == 'ok']
    classified = [r for r in successful if r['expected'] != 'ambiguous']
    latencies = sorted(r['elapsed_ms'] for r in successful)
    def p95(v):
        import math
        return v[max(0, math.ceil(len(v) * .95) - 1)] if v else None
    return {
        'requests': len(rows), 'successful': len(successful),
        'reference_scored': len(classified),
        'matches': sum(r['behavior'] == r['expected'] for r in classified),
        'early_replies': sum(r['behavior'] == 'reply' and r['expected'] == 'wait' for r in classified),
        'missed_replies': sum(r['behavior'] == 'wait' and r['expected'] == 'reply' for r in classified),
        'p50_ms': statistics.median(latencies) if latencies else None,
        'p95_ms_nearest_rank': p95(latencies),
        'min_ms': min(latencies) if latencies else None,
        'max_ms': max(latencies) if latencies else None,
        'successful_above_1500ms': sum(t > 1500 for t in latencies),
        'input_tokens': sum(r.get('input_tokens') or 0 for r in rows),
    }


async def benchmark(args):
    key = (dotenv_values(ROOT / '.env.jev.local').get('TYPESAFE_API_KEY') or '').strip()
    if not key:
        raise SystemExit('TYPESAFE_API_KEY missing in ignored local file')
    # Fixed before scores are seen; these are existing fixture thresholds, not tuned.
    policy = IntentPolicy(high=.85, low=.2, version='initial-fixture-thresholds-unmodified')
    rows = []
    output = ROOT / 'output' / 'jev-benchmark'
    output.mkdir(parents=True, exist_ok=True)
    path = output / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '.json')
    meta = {'model_requested': args.model, 'question_version': 'jev-turn-v1',
        'policy': asdict(policy), 'location': 'local Windows machine; direct HTTP; trust_env=False',
        'limitations': 'Synthetic author-labeled text cases, no audio, no user chats, not a held-out human dataset.',
        'deadline_seconds': 10, 'concurrency': 1, 'rows': rows}
    async with JevJudge(key, args.model) as judge:
        for run in range(args.rounds):
            cases = list(CASES)
            if run: random.Random(20261113 + run).shuffle(cases)
            for case in cases:
                snap = make_snapshot(case, run)
                result = await judge.judge(snap, time.monotonic() + 10)
                decision = decide(snap, result.scores, policy)
                row = {'round': run + 1, 'id': case[0], 'category': case[1],
                    'context': case[2], 'segments': case[3], 'expected': case[4],
                    'status': result.status, 'elapsed_ms': round(result.elapsed_ms, 2),
                    'input_tokens': result.input_tokens,
                    'scores': asdict(result.scores) if result.scores else None,
                    'action': decision.action, 'reason': decision.reason,
                    'behavior': 'reply' if decision.action in ('yield', 'help') else 'wait'}
                rows.append(row)
                path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')
                print(json.dumps({k: row[k] for k in ('round','id','status','elapsed_ms','expected','behavior','reason')}, ensure_ascii=False), flush=True)
                if result.status in ('http_error', 'invalid_response'):
                    print('STOP: inspect provider status before additional paid calls', flush=True)
                    meta['summary'] = summarize(rows)
                    path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')
                    return path
    meta['summary'] = summarize(rows)
    meta['per_round'] = {str(r + 1): summarize([x for x in rows if x['round'] == r + 1]) for r in range(args.rounds)}
    path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(meta['summary'], ensure_ascii=False), flush=True)
    return path


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true', help='Authorize paid requests using synthetic cases')
    parser.add_argument('--model', required=True)
    parser.add_argument('--rounds', type=int, default=2, choices=(1, 2, 3))
    args = parser.parse_args()
    if not args.live: parser.error('--live is required; no requests sent')
    print('RESULT_FILE', asyncio.run(benchmark(args)))
