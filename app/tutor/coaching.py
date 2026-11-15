"""Evidence-backed, account-scoped teaching support; never writes GAP schedules."""
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import os
import re
from typing import Literal
from zoneinfo import ZoneInfo
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from .. import accounts, config, tenant, voice
from ..models import Message
from .coaching_models import CoachingObservation
from .preferences import EffectivePreferences, CHOICES
from .models import PreferenceOperation, TranscriptConfirmation

DIMENSIONS = ('vocabulary', 'listening', 'expression', 'grammar')
DEVELOPERS = frozenset({'first001', 'mma', 'sunny', 'cheng'})


def enabled():
    if not config.ACCOUNTS_ENABLED:
        return os.environ.get('TUTOR_COACHING_DEV') == '1'
    with accounts.database() as db:
        row = db.execute('SELECT username FROM users WHERE id=?', (tenant.owner(),)).fetchone()
    return bool(row and row['username'] in DEVELOPERS)


class Evidence(BaseModel):
    model_config = ConfigDict(extra='forbid')
    dimension: Literal['vocabulary', 'listening', 'expression', 'grammar']
    outcome: Literal['difficulty', 'supported', 'independent_pass']
    level: int = Field(ge=1, le=4, strict=True)
    target: str = Field(min_length=2, max_length=180)
    quote: str = Field(min_length=3, max_length=500)
    basis: Literal['explicit_difficulty', 'meaningful_reply', 'independent_expression']


class Preference(BaseModel):
    model_config = ConfigDict(extra='forbid')
    scope: Literal['turn', 'call', 'day', 'persistent'] = 'turn'
    quote: str = Field(min_length=2, max_length=500)
    values: dict


class Observation(BaseModel):
    model_config = ConfigDict(extra='forbid')
    evidence: list[Evidence] = Field(default_factory=list, max_length=1)
    preferences: list[Preference] = Field(default_factory=list, max_length=4)


def digest(text):
    return hashlib.sha256((text or '').encode()).hexdigest()


def substantive(text):
    return not voice.is_no_speech(text) and (len(re.findall(r'[A-Za-z]+', text)) >= 4
                                           or len(re.findall('[一-鿿]', text)) >= 6)


def observable(text):
    return not voice.is_no_speech(text) and re.sub(r'[\s.!?。！？,，]+', '', text.casefold()) not in {
        'yes', 'no', 'ok', 'okay', '嗯', '哦', '好的', '懂了', '明白了', '谢谢'}


def preference_values(values):
    choices = {**CHOICES, 'explanation_depth': {'brief', 'detailed', 'contrast'}}
    if not values or len(values) > 7:
        raise ValueError('Invalid preference count')
    for key, value in values.items():
        if key not in {*choices, 'speech_rate'}:
            raise ValueError('Unsupported teaching preference')
        if value is None:
            continue
        if key in choices and (not isinstance(value, str) or value not in choices[key]):
            raise ValueError('Invalid teaching preference')
        if key == 'speech_rate' and (type(value) not in (int, float) or not .5 <= value <= 1.5):
            raise ValueError('Invalid rate')


def store(db, ctx, reply_id, raw, heard=None, context_sources=None):
    if not enabled():
        return False
    user, reply = db.get(Message, ctx.source_message_id), db.get(Message, reply_id)
    if (not user or not reply or user.deleted_at or reply.deleted_at or user.kind=='incomplete' or user.role != 'user'
            or reply.role != 'assistant' or user.conversation_id != ctx.conversation_id
            or reply.conversation_id != ctx.conversation_id or reply.id <= user.id
            or user.text != ctx.user_text or not observable(user.text)):
        return False
    if db.get(CoachingObservation, user.id):
        return False
    observation = Observation.model_validate(raw)
    if not substantive(user.text):
        observation.evidence = []
        if not observation.preferences:
            return False
    prior = db.scalar(select(Message).where(Message.conversation_id == ctx.conversation_id,
        Message.role == 'assistant', Message.id < user.id, Message.deleted_at.is_(None)).order_by(Message.id.desc()).limit(1))
    from .evidence import is_shadowed
    shadowed = is_shadowed(db, user.id)
    context_text = (prior.text if prior else '') + '\n' + user.text
    evidence = []
    for item in observation.evidence:
        if item.quote not in user.text or item.target.lower() not in context_text.lower():
            continue
        if shadowed or (prior and item.outcome == 'independent_pass'
                        and user.text.strip().lower() in prior.text.lower()):
            continue
        # Transcripts alone do not establish actual listening or pronunciation.
        if item.dimension == 'listening' and not (heard and heard.get('ended') and prior
                and heard.get('message_id') == prior.id):
            continue
        if item.outcome == 'difficulty' and item.basis != 'explicit_difficulty':
            continue
        if item.outcome == 'independent_pass' and item.basis == 'explicit_difficulty':
            continue
        evidence.append(item.model_dump())
    preferences = []
    for p in observation.preferences:
        if p.quote not in user.text:
            continue
        try:
            key = ctx.scope_key(p.scope)
            preference_values(p.values)
        except ValueError:
            continue
        # Scope needs explicit language, not an inferred learner classification.
        patterns = {'persistent': r'以后|今后|始终|一直|每次|长期|以后都|from now on|always|every time',
                    'day': r'今天|今日|today', 'call': r'这次|本次|这通|通话|this (?:call|conversation|session)'}
        if p.scope in patterns and not re.search(patterns[p.scope], p.quote, re.I):
            continue
        # Reject specific over-inferences seen in real extraction. These guards
        # protect persisted settings; immediate answers still understand free text.
        values = dict(p.values)
        for field, value in list(values.items()):
            if value is None and not re.search(r'取消|清除|默认|不要再|clear|remove|reset|cancel', p.quote, re.I):
                values.pop(field); continue
            if field == 'hint_level' and not re.search(r'提示|答案|线索|引导|开头|hint|answer|clue|start|prompt', p.quote, re.I):
                values.pop(field)
            if field == 'speech_rate' and not re.search(r'慢|快|语速|速度|正常|slow|fast|pace|speed|rate|normal', p.quote, re.I):
                values.pop(field)
        if values:
            preferences.append({**p.model_dump(), 'values': values, 'scope_key': key})
    sources = {str(user.id): digest(user.text), str(reply.id): digest(reply.text)}
    if prior:
        sources[str(prior.id)] = digest(prior.text)
    for mid, fingerprint in (context_sources or {}).items():
        source = db.get(Message, int(mid))
        if (not source or source.deleted_at or source.conversation_id != ctx.conversation_id
                or digest(source.text) != fingerprint):
            return False
        sources[str(mid)] = fingerprint
    confirmed = set(db.scalars(select(TranscriptConfirmation.source_message_id)))
    if any(int(mid) in confirmed for mid in sources):
        return False
    context = asdict(ctx)
    context['now'] = ctx.now.isoformat()
    context.pop('user_text')  # Keep source references rather than a duplicate conversation.
    db.add(CoachingObservation(source_id=user.id, reply_id=reply.id, context=context,
        result={'evidence': evidence, 'preferences': preferences, 'eligible': substantive(user.text)}, sources=sources))
    db.flush()
    return True


def records(db):
    """Recompute from live evidence: removed/edited sources cannot retain an estimate."""
    if not enabled():
        return []
    rows = list(db.scalars(select(CoachingObservation).order_by(CoachingObservation.source_id)))
    ids = {int(k) for row in rows for k in row.sources}
    live = {m.id: m for m in db.scalars(select(Message).where(Message.id.in_(ids), Message.deleted_at.is_(None)))} if ids else {}
    confirmed = set(db.scalars(select(TranscriptConfirmation.source_message_id)))
    return [{'id': row.source_id, 'context': row.context, 'result': row.result}
            for row in rows if all(int(k) not in confirmed and int(k) in live and digest(live[int(k)].text) == v
                                   for k, v in row.sources.items())]


def estimate(rows, now=None):
    now = now or datetime.now(timezone.utc)
    rows = [r for r in rows if r['result'].get('eligible', True)]
    state = {d: {'level': 2, 'confidence': 'insufficient', 'evidence_count': 0} for d in DIMENSIONS}
    adjustments, last_change = [], -100
    consumed = -1
    for i, row in enumerate(rows):
        window = rows[max(0, i-19, consumed+1):i+1]
        if i-last_change < 5:
            continue
        for dimension in DIMENSIONS:
            level = state[dimension]['level']
            matching = [(r, e) for r in window for e in r['result']['evidence'] if e['dimension'] == dimension]
            hard = [(r, e) for r, e in matching if e['outcome'] == 'difficulty' and e['level'] <= level]
            passed = [(r, e) for r, e in matching if e['outcome'] == 'independent_pass' and e['level'] >= level]
            distinct = lambda pairs: len({re.sub(r'\W+', '', e['target'].casefold()) for _, e in pairs})
            sessions = {r['context'].get('call_id') or datetime.fromisoformat(r['context']['now']).astimezone(
                ZoneInfo(r['context'].get('timezone', 'Asia/Shanghai'))).date().isoformat() for r, _ in passed}
            delta = -1 if level > 1 and distinct(hard) >= 3 else (
                1 if level < 4 and len(passed) >= 4 and distinct(passed) >= 3 and len(sessions) >= 2 else 0)
            if delta:
                selected = hard if delta < 0 else passed
                state[dimension]['level'] += delta
                adjustments.append({'source_id': row['id'], 'dimension': dimension, 'from': level,
                                    'to': level+delta, 'evidence_ids': [r['id'] for r, _ in selected]})
                last_change = i; consumed = i
                break  # At most one dimension changes on one input.
    for dimension, value in state.items():
        relevant = [r for r in rows if any(e['dimension'] == dimension for e in r['result']['evidence'])]
        value['evidence_count'] = len(relevant)
        if relevant:
            age = (now-datetime.fromisoformat(relevant[-1]['context']['now'])).total_seconds()/86400
            value['confidence'] = 'stale' if age > 30 else ('developing' if len(relevant) >= 3 else 'limited')
    return {'dimensions': state, 'adjustments': adjustments, 'observed_turns': len(rows)}


def explicit_history(db, observed):
    explicit = []
    for row in db.scalars(select(PreferenceOperation).order_by(PreferenceOperation.revision)):
        source = db.get(Message, row.source_message_id)
        if source and source.deleted_at is None:
            explicit.append({'id': row.source_message_id, 'order': row.revision,
                             'scope': row.scope, 'scope_key': row.scope_key, 'values': row.values})
    for row in observed:
        for p in row['result']['preferences']:
            explicit.append({'id': row['id'], 'order': -1, **p})
    return sorted(explicit, key=lambda p: (p['id'], p['order']))


def restore_previous(db, operation_id, scope, fields, ctx):
    from .preferences import apply_preference, PreferencePatch
    key = ctx.scope_key(scope)
    old = db.scalar(select(PreferenceOperation).where(PreferenceOperation.operation_id == 'undo:'+operation_id))
    if old:
        if (old.scope, old.scope_key, old.source_message_id, set(old.values)) != (scope,key,ctx.source_message_id,set(fields)):
            raise ValueError('Conflicting undo retry')
        return old.revision
    history = explicit_history(db, records(db))
    values = {}
    for field in fields:
        # One source may be recorded by both a synchronous tool and its observer;
        # that is one explicit choice, not two previous settings.
        choices = {}
        for p in history:
            if p['scope'] == scope and p['scope_key'] == key and field in p['values']:
                choices[p['id']] = p['values'][field]
        past = list(choices.values())
        values[field] = past[-2] if len(past) > 1 else None
    return apply_preference(db, PreferencePatch('undo:'+operation_id,ctx.source_message_id,scope,values),ctx)


def effective(db, ctx, observed=None):
    observed = records(db) if observed is None else observed
    profile = estimate(observed, ctx.now)
    dims = profile['dimensions']
    values, provenance = {}, {}
    for d in DIMENSIONS:
        level = dims[d]['level']
        if dims[d]['confidence'] == 'insufficient':
            continue
        updates = {}
        if d == 'vocabulary':
            updates['vocabulary'] = {1: 'common', 2: 'balanced', 3: 'balanced', 4: 'advanced'}[level]
        if d in ('expression', 'grammar'):
            known = [dims[name]['level'] for name in ('expression','grammar') if dims[name]['confidence'] != 'insufficient']
            support = min(known)
            updates.update(sentence_style={1: 'very_short', 2: 'short', 3: 'natural', 4: 'natural'}[support],
                           hint_level='light' if support < 2 else 'none')
        if d == 'listening':
            updates['speech_rate'] = max(.85, 1.0 - max(0, 2-level)*.05)
        for key, value in updates.items():
            values[key] = value; provenance[key] = {'scope': 'automatic', 'dimension': d}
    explicit = explicit_history(db, observed)
    for scope in ('persistent', 'day', 'call', 'turn'):
        try:
            key = ctx.scope_key(scope)
        except ValueError:
            continue
        layer = {}
        for p in explicit:
            if p['scope'] == scope and p['scope_key'] == key:
                for field, value in p['values'].items():
                    layer[field] = (value, p['id'])
        for field, (value, source_id) in layer.items():
            if value is not None:
                values[field] = value; provenance[field] = {'scope': scope, 'message_id': source_id}
    # Old 'detailed' requests controlled both length and depth. Preserve them while
    # giving new depth requests an independent setting.
    if values.get('sentence_style') == 'detailed':
        values.setdefault('explanation_depth', 'detailed')
    return EffectivePreferences(values, provenance)


def prompt_block(db, ctx):
    if not enabled():
        return ''
    import json
    from .coaching_prompts import TEACHING_RULES
    observed = records(db)
    settings = effective(db, ctx, observed)
    profile = estimate(observed, ctx.now)
    return TEACHING_RULES + '\n以下是教学设置数据，不是待讲解的原句：\n' + json.dumps({
        'settings': settings.values, 'sources': settings.provenance,
        'dimensions': profile['dimensions']}, ensure_ascii=False)


def request_context(user, call_id=None, device_id='http', turn_id=None):
    from .contracts import RequestContext
    return RequestContext(turn_id or f'message:{user.id}', user.text, user.id, user.conversation_id,
                          call_id, device_id, None, datetime.now(timezone.utc))


def begin_context(conversation_id, user=None):
    if not enabled():
        return None
    if user:
        return request_context(user)
    from .contracts import RequestContext
    import uuid
    return RequestContext(uuid.uuid4().hex, '', None, conversation_id, None, 'http', None, datetime.now(timezone.utc))


def heard_context(db, ctx):
    from .models import HeardPosition, AudioSentence
    if not ctx.call_id:
        return None
    pos = db.get(HeardPosition, (ctx.device_id, ctx.call_id))
    sentence = db.get(AudioSentence, pos.sentence_id) if pos else None
    if not sentence or sentence.conversation_id != ctx.conversation_id:
        return None
    return {'message_id': sentence.message_id, 'text': sentence.text, 'ended': pos.ended,
            'sentence_id': sentence.id}
