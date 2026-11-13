import asyncio
import json
import time

import httpx
import pytest

from app.tutor.jev_judge import JevJudge, build_request
from app.tutor.turn_intent import IntentSnapshot, TranscriptSegment


def snap():
    return IntentSnapshot('t', 1, (TranscriptSegment('a', 0, 1, 'What does it mean?'),))


def payload():
    return {'model': 'jev-1.13.0', 'answers': {
        k: {'type': 'noul', 'noul': v}
        for k, v in [('complete', .95), ('yielding', .95), ('hold', .01), ('help', .01)]
    }, 'usage': {'input_tokens': 100, 'output_tokens': 20}}


def test_official_request_and_response_without_transcript_or_key_in_result(caplog):
    async def run():
        def handler(request):
            assert str(request.url) == 'https://api.typesafe.ai/v1/systemone'
            assert request.headers['Authorization'] == 'Bearer fixture-secret'
            body = json.loads(request.content)
            assert set(body) == {'model', 'state', 'questions'}
            assert len(body['questions']) == 4
            assert 't' not in body['state']  # Internal identity is not sent.
            return httpx.Response(200, json=payload())
        async with JevJudge('fixture-secret', 'jev-1.13.0', transport=httpx.MockTransport(handler)) as judge:
            result = await judge.judge(snap(), time.monotonic() + 1)
        assert result.status == 'ok' and result.input_tokens == 100
        assert result.scores.complete == .95
        assert 'fixture-secret' not in repr(result) + caplog.text
        assert 'What does it mean?' not in repr(result)
    asyncio.run(run())


def test_relation_question_uses_criteria_and_latest_segment():
    s = IntentSnapshot('t', 2, (TranscriptSegment('a', 0, 1, 'I went'),
                               TranscriptSegment('b', 4, 5, 'to school')))
    body = build_request(s, 'jev-1.13.0')
    assert set(body['questions']['relation']['criteria']) == {'continuation', 'revision', 'new_topic_or_control'}
    assert body['state']['segments'][-1]['text'] == 'to school'


@pytest.mark.parametrize('mutation', ['missing', 'nan', 'bool', 'string', 'wrong_type', 'wrong_model', 'extra'])
def test_malformed_outputs_fail_closed(mutation):
    async def run():
        body = payload()
        if mutation == 'missing': del body['answers']['hold']
        elif mutation == 'wrong_model': body['model'] = 'jev-other'
        elif mutation == 'extra': body['answers']['extra'] = {'type': 'noul', 'noul': .1}
        elif mutation == 'wrong_type': body['answers']['complete']['type'] = 'score'
        else: body['answers']['complete']['noul'] = {'nan': float('nan'), 'bool': True, 'string': '.99'}[mutation]
        async with JevJudge('test', 'jev-1.13.0', transport=httpx.MockTransport(
            lambda _: httpx.Response(200, content=json.dumps(body)))) as judge:
            result = await judge.judge(snap(), time.monotonic() + 1)
            assert result.status == 'invalid_response' and result.scores is None
    asyncio.run(run())


def test_deadline_no_retry_and_single_flight_limit():
    async def run():
        calls = []
        started = asyncio.Event()
        async def handler(request):
            calls.append(request)
            started.set()
            await asyncio.sleep(1)
            return httpx.Response(200, json=payload())
        async with JevJudge('test', 'jev-1.13.0', max_concurrent=1,
                            transport=httpx.MockTransport(handler)) as judge:
            task = asyncio.create_task(judge.judge(snap(), time.monotonic() + .03))
            await started.wait()
            assert (await judge.judge(snap(), time.monotonic() + 1)).status == 'busy'
            assert (await task).status == 'timeout'
            assert (await judge.judge(snap(), time.monotonic() - 1)).status == 'timeout'
        assert len(calls) == 1
    asyncio.run(run())


@pytest.mark.parametrize('status', [401, 429, 500, 302])
def test_http_errors_no_retry_or_body_leak(status):
    async def run():
        calls = []
        def handler(request):
            calls.append(request)
            return httpx.Response(status, text='fixture-secret echoed by vendor')
        async with JevJudge('fixture-secret', 'jev-1.13.0', transport=httpx.MockTransport(handler)) as judge:
            result = await judge.judge(snap(), time.monotonic() + 1)
        assert result.status == 'http_error' and len(calls) == 1
        assert 'fixture-secret' not in repr(result)
    asyncio.run(run())


def test_no_request_without_ready_snapshot_and_require_pinned_model():
    with pytest.raises(ValueError): JevJudge('test', 'jev-latest')
    async def run():
        async with JevJudge('test', 'jev-1.13.0', transport=httpx.MockTransport(
            lambda _: pytest.fail('must not call'))) as judge:
            s = IntentSnapshot('t', 1, (TranscriptSegment('a', 0, None, None),), receiving=True)
            assert (await judge.judge(s, time.monotonic() + 1)).status == 'not_ready'
    asyncio.run(run())


def test_choice_response_and_invalid_distribution():
    async def run():
        s = IntentSnapshot('t', 2, (TranscriptSegment('a', 0, 1, 'enjoying'),
                                   TranscriptSegment('b', 4, 5, 'the air')))
        body = payload()
        body['answers']['relation'] = {'type': 'choice', 'choice': 'continuation',
            'confidence': .9, 'probabilities': {'continuation': .9, 'revision': .05, 'new_topic_or_control': .05}}
        async with JevJudge('test', 'jev-1.13.0', transport=httpx.MockTransport(
            lambda _: httpx.Response(200, json=body))) as judge:
            assert (await judge.judge(s, time.monotonic() + 1)).scores.relation == 'continuation'
            body['answers']['relation']['probabilities']['revision'] = .9
            assert (await judge.judge(s, time.monotonic() + 1)).status == 'invalid_response'
    asyncio.run(run())


def test_cancellation_releases_capacity_and_does_not_become_a_decision():
    async def run():
        started = asyncio.Event()
        calls = []
        async def handler(request):
            calls.append(request)
            if len(calls) == 1:
                started.set()
                await asyncio.sleep(10)
            return httpx.Response(200, json=payload())
        async with JevJudge('test', 'jev-1.13.0', max_concurrent=1,
                            transport=httpx.MockTransport(handler)) as judge:
            task = asyncio.create_task(judge.judge(snap(), time.monotonic() + 20))
            await started.wait()
            task.cancel()
            with pytest.raises(asyncio.CancelledError): await task
            assert (await judge.judge(snap(), time.monotonic() + 1)).status == 'ok'
    asyncio.run(run())


def test_global_capacity_is_shared_across_distinct_turns():
    async def run():
        entered = asyncio.Event()
        release = asyncio.Event()
        async def handler(request):
            entered.set()
            await release.wait()
            return httpx.Response(200, json=payload())
        async with JevJudge('test', 'jev-1.13.0', max_concurrent=1,
                            transport=httpx.MockTransport(handler)) as judge:
            t = asyncio.create_task(judge.judge(snap(), time.monotonic() + 1))
            await entered.wait()
            other = IntentSnapshot('other', 1, snap().segments)
            assert (await judge.judge(other, time.monotonic() + 1)).status == 'busy'
            release.set()
            assert (await t).status == 'ok'
    asyncio.run(run())


def test_v2_protocol_preserves_version_and_rejects_missing_unfinished():
    async def run():
        body = payload()
        body['answers']['unfinished'] = {'type': 'noul', 'noul': .02}
        captured = []
        def handler(request):
            captured.append(json.loads(request.content))
            return httpx.Response(200, json=body)
        async with JevJudge('test', 'jev-1.13.0', question_version='jev-turn-v2.1',
                            transport=httpx.MockTransport(handler)) as judge:
            result = await judge.judge(snap(), time.monotonic() + 1)
            assert result.status == 'ok' and result.scores.question_version == 'jev-turn-v2.1'
            assert result.scores.unfinished == .02
            assert set(captured[0]['questions']) == {'complete', 'yielding', 'hold', 'help', 'unfinished'}
            del body['answers']['unfinished']
            assert (await judge.judge(snap(), time.monotonic() + 1)).status == 'invalid_response'
    asyncio.run(run())


def test_unknown_question_version_rejected_before_http():
    with pytest.raises(ValueError):
        build_request(snap(), 'jev-1.13.0', question_version='unknown')
