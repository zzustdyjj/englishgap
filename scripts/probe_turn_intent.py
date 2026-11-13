"""Offline semantic-turn event replay. Synthetic judgments; NOT a Jev benchmark.

Run: python scripts/probe_turn_intent.py
Does not read credentials, connect to providers, load the app, or touch a DB.
"""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.tutor.turn_controller import TurnController
from app.tutor.turn_intent import IntentPolicy, JudgeScores, decide


def run():
    policy = IntentPolicy(high=.85, low=.2, version='synthetic-replay-not-calibrated')
    results = []
    for pause in (.5, 2, 4, 8, 90):
        c = TurnController(f'fixture-{pause}')
        c.on_speech_start('a', 0)
        c.on_speech_stop('a', 1)
        first = c.on_transcript('a', 'Many people were working, running and enjoying')[-1].snapshot
        waiting = c.on_decision(decide(first, JudgeScores(.1, .1, .01, .01, model='fixture'), policy))
        c.on_speech_start('b', 1 + pause)
        c.on_speech_stop('b', 2 + pause)
        final = c.on_transcript('b', 'the fresh air.')[-1].snapshot
        preparing = c.on_decision(decide(final, JudgeScores(.99, .99, .01, .01, model='fixture',
            relation='continuation', relation_probabilities=(.99, .005, .005)), policy))
        committed = c.try_commit(final.key)
        passed = (waiting[0].kind == 'wait' and preparing[0].kind == 'prepare'
                  and len(committed) == 1 and c.try_commit(final.key) == ()
                  and final.text.endswith('enjoying the fresh air.') and c.try_commit(first.key) == ())
        results.append({'pause_seconds': pause, 'passed': passed, 'segments': len(final.segments)})
    return {'mode': 'offline_synthetic_judgments', 'provider_calls': 0,
            'model_accuracy_measured': False, 'cases': results,
            'passed': all(r['passed'] for r in results)}


if __name__ == '__main__':
    result = run()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result['passed'] else 1)
