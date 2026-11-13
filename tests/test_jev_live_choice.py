import asyncio
import json
import time

import httpx
import pytest


def test_low_confidence_choice_is_used_without_extra_thresholds():
    from app.tutor.jev_choice import DirectChoiceJudge
    async def run():
        def handler(request):
            body=json.loads(request.content)
            assert list(body['questions'])==['turn']
            assert 'first001' not in json.dumps(body)
            return httpx.Response(200,json={'model':'jev-1.14.0','answers':{'turn':{
                'type':'choice','choice':'reply','confidence':.02,'probabilities':{'reply':.51,'wait':.49}}}})
        async with DirectChoiceJudge('fixture',transport=httpx.MockTransport(handler)) as judge:
            result=await judge.judge([],['A short answer.'],False)
            assert result.action=='reply' and result.status=='ok'
    asyncio.run(run())


def test_timeout_and_bad_response_fail_without_retry_or_secret_leak():
    from app.tutor.jev_choice import DirectChoiceJudge
    async def run():
        calls=[]
        async def slow(request):
            calls.append(1);await asyncio.sleep(.2)
        async with DirectChoiceJudge('fixture',transport=httpx.MockTransport(slow)) as judge:
            result=await judge.judge([],['hello'],False,timeout=.01)
            assert result.status=='timeout' and result.action is None and len(calls)==1
        async with DirectChoiceJudge('fixture',transport=httpx.MockTransport(
                lambda _:httpx.Response(200,json={'credential':'fixture'}))) as judge:
            result=await judge.judge([],['hello'],False)
            assert result.status=='invalid_response' and 'fixture' not in repr(result)
    asyncio.run(run())


def test_gate_requires_authenticated_allowlisted_account(monkeypatch):
    from app import config
    from app.voice_intent_rollout import enabled
    monkeypatch.setenv('VOICE_INTENT_MODE','on');monkeypatch.setenv('TYPESAFE_API_KEY','fixture')
    monkeypatch.setattr(config,'ACCOUNTS_ENABLED',True)
    for name in ('first001','mma','sunny'):assert enabled({'username':name})
    for account in (None,{'username':'yjj'},{'username':'new_user'},{'username':'other'}):assert not enabled(account)
    monkeypatch.setenv('VOICE_INTENT_MODE','off');assert not enabled({'username':'first001'})
    monkeypatch.setenv('VOICE_INTENT_MODE','on');monkeypatch.setattr(config,'ACCOUNTS_ENABLED',False)
    assert not enabled({'username':'first001'})
