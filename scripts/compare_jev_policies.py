"""Bounded, explicit paid synthetic comparison. No application data is read.

python scripts/compare_jev_policies.py --live --dataset dev --variants v2
python scripts/compare_jev_policies.py --live --dataset validation --variants v1 v2
"""
import argparse
import asyncio
from contextlib import AsyncExitStack
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import time

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.tutor.jev_judge import JevJudge
from app.tutor.turn_intent import IntentPolicy, decide
from app.tutor.turn_intent_v2 import decide_v2, POLICY_VERSION, QUESTION_VERSION
from scripts.benchmark_jev_live import CASES, make_snapshot, summarize
from scripts.jev_validation_cases import VALIDATION_CASES


def metrics(rows):
    result = summarize(rows)
    ok = [r for r in rows if r['status'] == 'ok']
    result.update(
        failures=len(rows) - len(ok),
        reply_total=sum(r['expected'] == 'reply' for r in rows),
        wait_total=sum(r['expected'] == 'wait' for r in rows),
        reply_successful=sum(r['expected'] == 'reply' for r in ok),
        wait_successful=sum(r['expected'] == 'wait' for r in ok),
        reply_without_valid_response=sum(r['expected'] == 'reply' and
            (r['status'] != 'ok' or r['behavior'] != 'reply') for r in rows),
        ambiguous_total=sum(r['expected'] == 'ambiguous' for r in rows),
        ambiguous_replies=sum(r['expected'] == 'ambiguous' and r['behavior'] == 'reply' for r in ok),
    )
    return result


def paired(rows):
    groups = {}
    for row in rows:
        key = f"{row['dataset']}/{row['round']}/{row['id']}"
        group = groups.setdefault(key, {})
        if row['variant'] in group:
            raise ValueError('Duplicate comparison observation')
        group[row['variant']] = row
    result = dict(successful_pairs=0, failed_pairs=0, unpaired=0, ambiguous_pairs=0,
                  improved=[], regressed=[])
    for key, group in groups.items():
        if set(group) != {'v1', 'v2'}:
            result['unpaired'] += 1
            continue
        a, b = group['v1'], group['v2']
        if a['expected'] != b['expected']:
            raise ValueError('Inconsistent pair labels')
        if a['status'] != 'ok' or b['status'] != 'ok':
            result['failed_pairs'] += 1
            continue
        if a['expected'] == 'ambiguous':
            result['ambiguous_pairs'] += 1
            continue
        result['successful_pairs'] += 1
        good_a, good_b = a['behavior'] == a['expected'], b['behavior'] == b['expected']
        if good_b and not good_a: result['improved'].append(key)
        if good_a and not good_b: result['regressed'].append(key)
    return result


def validate_run(cases, variants, rounds, max_requests):
    count = len(cases) * len(variants) * rounds
    if not variants or len(set(variants)) != len(variants) or set(variants) - {'v1', 'v2'}:
        raise ValueError('Invalid variants')
    if type(rounds) is not int or rounds not in (1, 2) or not 1 <= count <= max_requests <= 160:
        raise ValueError('Invalid or exceeded request budget')
    return count


async def compare(args):
    cases = CASES if args.dataset == 'dev' else VALIDATION_CASES
    count = validate_run(cases, args.variants, args.rounds, args.max_requests)
    if not 0 < args.deadline <= 10:
        raise ValueError('Deadline must be positive and at most 10 seconds')
    key = (dotenv_values(ROOT / '.env.jev.local').get('TYPESAFE_API_KEY') or '').strip()
    if not key: raise SystemExit('Missing local TYPESAFE_API_KEY')
    policies = {v: IntentPolicy(.85, .2, POLICY_VERSION if v == 'v2' else
                'initial-fixture-thresholds-unmodified') for v in args.variants}
    versions = {v: QUESTION_VERSION if v == 'v2' else 'jev-turn-v1' for v in args.variants}
    output = ROOT / 'output' / 'jev-comparison'
    output.mkdir(parents=True, exist_ok=True)
    path = output / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.json')
    rows = []
    meta = dict(dataset=args.dataset, cases=cases,
        dataset_sha256=hashlib.sha256(json.dumps(cases, ensure_ascii=False).encode()).hexdigest(),
        git_head=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
        source_sha256={name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in (
            'app/tutor/turn_intent.py', 'app/tutor/turn_intent_v2.py', 'app/tutor/jev_judge.py')},
        model_requested=args.model, question_versions=versions,
        policies={v: asdict(p) for v, p in policies.items()}, planned_requests=count,
        deadline_seconds=args.deadline, location='Windows direct HTTP, not server or audio end-to-end',
        limitations='Author-labeled synthetic text; validation is novel but not blind human evaluation.', rows=rows)

    def save():
        meta['summary'] = {v: metrics([r for r in rows if r['variant'] == v]) for v in args.variants}
        meta['paired'] = paired(rows)
        path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')

    save()
    async with AsyncExitStack() as stack:
        judges = {v: await stack.enter_async_context(JevJudge(key, args.model,
                  question_version=versions[v])) for v in args.variants}
        for run in range(args.rounds):
            ordered = list(cases)
            random.Random(20261113 + run).shuffle(ordered)
            for index, case in enumerate(ordered):
                # Alternate which variant goes first, keep both on identical input.
                order = args.variants if (index + run) % 2 == 0 else list(reversed(args.variants))
                for v in order:
                    snapshot = make_snapshot(case, run)
                    outcome = await judges[v].judge(snapshot, time.monotonic() + args.deadline)
                    decision = (decide_v2 if v == 'v2' else decide)(snapshot, outcome.scores, policies[v])
                    row = dict(dataset=args.dataset, round=run + 1, id=case[0], category=case[1],
                        variant=v, expected=case[4], status=outcome.status,
                        elapsed_ms=round(outcome.elapsed_ms, 2), input_tokens=outcome.input_tokens,
                        scores=asdict(outcome.scores) if outcome.scores else None,
                        action=decision.action, reason=decision.reason,
                        behavior='reply' if decision.action in ('yield', 'help') else 'wait')
                    rows.append(row)
                    save()
                    print(json.dumps({k: row[k] for k in ('id', 'variant', 'status', 'expected', 'behavior', 'reason')}, ensure_ascii=False), flush=True)
                    if outcome.status in ('http_error', 'invalid_response', 'network_error'):
                        print('STOP: provider error; no automatic retry', flush=True)
                        return path
    print(json.dumps(meta['summary'], ensure_ascii=False), flush=True)
    return path


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--model', default='jev-1.14.0')
    parser.add_argument('--dataset', required=True, choices=('dev', 'validation'))
    parser.add_argument('--variants', nargs='+', choices=('v1', 'v2'), default=['v1', 'v2'])
    parser.add_argument('--rounds', type=int, choices=(1, 2), default=1)
    parser.add_argument('--max-requests', type=int, default=160)
    parser.add_argument('--deadline', type=float, default=1.5)
    args = parser.parse_args()
    if not args.live: parser.error('--live required; no paid requests sent')
    print('RESULT_FILE', asyncio.run(compare(args)))
