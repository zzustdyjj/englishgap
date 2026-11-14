import asyncio
import json
import time

import httpx
import pytest


def test_inkstone_uses_tuned_prompt_and_kev_keeps_original():
    from app.tutor.jev_choice import DirectChoiceJudge, QUESTION
    from app.tutor.inkstone_prompt import QUESTION as TUNED
    async def run():
        def handler(request):
            body=json.loads(request.content)
            assert str(request.url)=='https://discovery-api.intern-ai.org.cn/v1/systemone'
            assert body['model']=='intern-decision-4b'
            assert body['questions']['turn']==TUNED
            return httpx.Response(200,json={'model':'intern-decision-4b','answers':{'turn':{
                'type':'choice','choice':'reply','probabilities':{'reply':.9,'wait':.1}}}})
        async with DirectChoiceJudge('fixture',provider='inkstone',transport=httpx.MockTransport(handler)) as judge:
            assert (await judge.judge([],['完整求助'],False)).action=='reply'
        async with DirectChoiceJudge('fixture',provider='siliconflow') as judge:
            assert judge.question==QUESTION and judge.question!=TUNED
    asyncio.run(run())


def test_kev_provider_uses_own_key_endpoint_and_model(monkeypatch):
    from app.tutor.jev_choice import DirectChoiceJudge,provider_settings
    from app.voice_intent_rollout import enabled
    from app import config
    monkeypatch.setenv('VOICE_INTENT_PROVIDER','siliconflow')
    monkeypatch.setenv('VOICE_INTENT_MODE','on')
    monkeypatch.delenv('TYPESAFE_API_KEY',raising=False)
    monkeypatch.setenv('SILICONFLOW_API_KEY','kev-fixture')
    monkeypatch.setattr(config,'ACCOUNTS_ENABLED',True)
    assert provider_settings()==('siliconflow','kev-fixture')
    assert enabled({'username':'mma'}) and not enabled({'username':'normal'})
    async def run():
        def handler(request):
            assert str(request.url)=='https://api.siliconflow.cn/v1/systemone'
            assert request.headers['authorization']=='Bearer kev-fixture'
            assert json.loads(request.content)['model']=='Kev-4b'
            return httpx.Response(200,json={'model':'Kev-4b','answers':{'turn':{
                'type':'choice','choice':'wait','probabilities':{'reply':.1,'wait':.9}}}})
        async with DirectChoiceJudge('kev-fixture',provider='siliconflow',transport=httpx.MockTransport(handler)) as judge:
            assert (await judge.judge([],['I was going to'],False)).action=='wait'
    asyncio.run(run())
    monkeypatch.delenv('SILICONFLOW_API_KEY')
    assert not enabled({'username':'mma'})
    monkeypatch.setenv('VOICE_INTENT_PROVIDER','unknown')
    assert not enabled({'username':'mma'})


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
