"""Direct A_listener selection; bounded HTTP compatible with Python 3.10."""
import asyncio
from dataclasses import dataclass
import math
import os
import time
from weakref import WeakKeyDictionary
import httpx

MODEL='jev-1.14.0'
VERSION='intent-completion-20261114'
ENDPOINT='https://api.typesafe.ai/v1/systemone'
PROVIDERS={
    'inkstone':('https://discovery-api.intern-ai.org.cn/v1/systemone','intern-decision-4b','INKSTONE_API_KEY'),
    'typesafe':(ENDPOINT,MODEL,'TYPESAFE_API_KEY'),
    'siliconflow':('https://api.siliconflow.cn/v1/systemone','Kev-4b','SILICONFLOW_API_KEY'),
}

def provider_settings():
    provider=os.getenv('VOICE_INTENT_PROVIDER','typesafe')
    spec=PROVIDERS.get(provider)
    return provider,(os.getenv(spec[2],'') if spec else '')

QUESTION={'type': 'choice',
 'instructions': 'Read current_user_segments together as the latest user utterance. Use '
                 'previous_dialogue only as context. Can a listener meaningfully respond now? A '
                 'request for how to express an idea in English is complete even if the wording is '
                 'awkward. Fillers and grammar mistakes do not mean unfinished intent. Wait only '
                 'for an explicitly requested pause or clearly missing continuation. A dangling '
                 'verb or preposition still expecting its object is unfinished, for example: I was '
                 'looking for / They were enjoying. A question like How do I say this in English? '
                 'after a described event is a complete request. Judge the latest intent, not '
                 'whether the English is correct. silence_recheck=true means the speaker has '
                 'remained silent for several seconds after an initial wait; reconsider whether '
                 'the latest request is already answerable. Do not assume silence proves '
                 'completion. An explicit request to keep waiting must still be respected.',
 'criteria': {'reply': 'The latest utterance expresses an answerable request/question or a '
                       'complete statement. The listener can respond without guessing the missing '
                       'rest of the sentence. Awkward wording is allowed.',
              'wait': 'The speaker explicitly asks for more time, OR has not yet supplied the main '
                      'message, e.g. I was going to / I wanted to ask / Many people were enjoying. '
                      'Wait for the missing continuation.'}}
_active=WeakKeyDictionary()

@dataclass(frozen=True)
class ChoiceOutcome:
    action: str | None
    status: str
    elapsed_ms: int

class DirectChoiceJudge:
    def __init__(self,key,*,provider='typesafe',transport=None):
        if not key:raise ValueError('Missing intent service key')
        self.endpoint,self.model,_=PROVIDERS[provider]
        from .inkstone_prompt import QUESTION as INKSTONE_QUESTION
        self.question=INKSTONE_QUESTION if provider=='inkstone' else QUESTION
        self.client=httpx.AsyncClient(headers={'Authorization':'Bearer '+key},transport=transport,
                                      trust_env=False,follow_redirects=False)
        self.busy=False

    async def __aenter__(self):return self
    async def __aexit__(self,*args):await self.client.aclose()

    async def judge(self,context,segments,prior_wait,*,timeout=1.5,silence_recheck=False):
        start=time.monotonic();loop=asyncio.get_running_loop()
        def result(action,status):return ChoiceOutcome(action,status,round((time.monotonic()-start)*1000))
        if (not segments or len(segments)>24 or sum(len(x) for x in segments)>8000
                or len(context)>4 or sum(len(m['content']) for m in context)>3000):
            return result(None,'budget')
        if self.busy or _active.get(loop,0)>=4:return result(None,'busy')
        self.busy=True;_active[loop]=_active.get(loop,0)+1
        try:
            response=await asyncio.wait_for(self.client.post(self.endpoint,json={'model':self.model,
                'state':{'previous_dialogue':context,'current_user_segments':segments,'prior_request_to_wait':prior_wait,'silence_recheck':silence_recheck},
                'questions':{'turn':self.question}},timeout=timeout),timeout)
            if response.status_code!=200:return result(None,'http_error')
            if len(response.content)>131072:return result(None,'invalid_response')
            body=response.json()
            if body.get('model')!=self.model or set(body['answers'])!={'turn'}:raise ValueError('protocol')
            answer=body['answers']['turn'];p=answer['probabilities'];choice=answer['choice']
            if (answer['type']!='choice' or choice not in ('reply','wait') or set(p)!={'reply','wait'}
                    or any(type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=1 for v in p.values())
                    or not math.isclose(sum(p.values()),1,abs_tol=.001) or p[choice]<max(p.values())):
                raise ValueError('protocol')
            return result(choice,'ok')
        except (asyncio.TimeoutError,httpx.TimeoutException):return result(None,'timeout')
        except httpx.HTTPError:return result(None,'network_error')
        except (ValueError,TypeError,KeyError):return result(None,'invalid_response')
        finally:
            self.busy=False;_active[loop]-=1
