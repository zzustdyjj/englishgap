"""Endpoint choices are measurable configuration, never evidence of proficiency."""
from dataclasses import dataclass
import math
import re
from statistics import median


@dataclass(frozen=True)
class EndpointPolicy:
    mode: str = 'current'
    base_silence_ms: int = 800
    max_wait_ms: int = 65000
    prompt_on_stall: bool = False

    def __post_init__(self):
        if self.mode not in {'current','semantic_candidate'} or not 300<=self.base_silence_ms<=3000 or not 10000<=self.max_wait_ms<=65000:
            raise ValueError('Invalid endpoint bounds')

    def provider_config(self):
        return {'type':'semantic_vad' if self.mode=='semantic_candidate' else 'server_vad',
                'threshold':.5,'silence_duration_ms':self.base_silence_ms}


def choose_endpoint_policy(profile,capabilities):
    # Deliberately no inferred level, persistent preference, automatic hint or GAP.
    candidate=capabilities.get('semantic_vad') and capabilities.get('semantic_validated')
    return EndpointPolicy(mode='semantic_candidate' if candidate else 'current')


def continuation_wait_ms(transcript):
    """A small grace period, not a grammar checker or a semantic end detector.

    Measured from provider speech_stopped; ASR/model latency consumes the budget.
    Only obvious trailing hesitation gets extra time. Never delay every short or
    grammatically imperfect learner utterance, and never infer a GAP from this.
    """
    text = transcript.strip().lower()
    if not text or text.endswith(('?', '？')):
        return 0
    text = re.sub(r'[\s.,，。!！…;；:：]+$', '', text)
    if re.search(r'(?:\b(?:um|uh|erm)|[嗯呃]+|我想说的是|我想说|就是说|因为|然后)$', text):
        return 1400
    if len(text.split()) >= 3 and re.search(r'\b(?:to|and|because|if|the|a|an)\s*$', text):
        return 1400
    return 0


def summarize_trials(trials):
    latencies=[];out={'trials':len(trials),'early':0,'missed':0,'false_trigger':0,'duplicate':0,'errors':0}
    for row in trials:
        count=row.get('responses',0);start=row.get('response_start_ms');end=row.get('speech_end_truth_ms')
        out['errors']+=bool(row.get('error_type'))
        out['missed']+=bool(row.get('expects_speech') and not count)
        out['false_trigger']+=bool(not row.get('expects_speech') and count)
        out['duplicate']+=count>1
        if row.get('expects_speech') and start is not None and end is not None:
            out['early']+=start<end
            if start>=end and count==1:latencies.append(start-end)
    latencies.sort()
    out['latency_p50_ms']=median(latencies) if latencies else None
    out['latency_p95_ms']=latencies[max(0,math.ceil(len(latencies)*.95)-1)] if latencies else None
    return out
