"""Explicit account preferences; event history provides provenance and idempotence."""
from dataclasses import dataclass
import math
from sqlalchemy import select
from ..models import Message
from .models import PreferenceOperation

CHOICES = {
    'vocabulary': {'common', 'balanced', 'advanced'},
    'sentence_style': {'very_short', 'short', 'natural', 'detailed'},
    'explanation_language': {'zh', 'en', 'bilingual'},
    'hint_level': {'none', 'light', 'guided'},
}


@dataclass(frozen=True)
class PreferencePatch:
    operation_id: str
    source_message_id: int
    scope: str
    values: dict
    explicit: bool = True


@dataclass(frozen=True)
class EffectivePreferences:
    values: dict
    provenance: dict


def validate_values(values):
    from . import coaching
    if isinstance(values,dict) and 'explanation_depth' in values and coaching.enabled():
        coaching.preference_values(values)
        return
    if not isinstance(values, dict) or not values or len(values) > 6:
        raise ValueError('Empty or invalid preferences')
    for key, value in values.items():
        if key not in {*CHOICES, 'speech_rate', 'pronunciation_check'}:
            raise ValueError('Unknown preference')
        if value is None:  # explicit removal at this scope
            continue
        if key in CHOICES and (not isinstance(value, str) or value not in CHOICES[key]):
            raise ValueError('Invalid preference value')
        if key == 'speech_rate' and (type(value) not in {float, int} or not math.isfinite(value) or not 0.5 <= value <= 1.5):
            raise ValueError('Speech rate must be between 0.5 and 1.5')
        if key == 'pronunciation_check' and type(value) is not bool:
            raise ValueError('Pronunciation preference must be explicit boolean')


def apply_preference(db, patch: PreferencePatch, ctx) -> int:
    validate_values(patch.values)
    key = ctx.scope_key(patch.scope)
    if not patch.explicit or not patch.operation_id or len(patch.operation_id) > 100:
        raise ValueError('Preference updates require an explicit request')
    msg = db.get(Message, patch.source_message_id)
    if (msg is None or msg.role != 'user' or msg.deleted_at is not None
            or msg.conversation_id != ctx.conversation_id or msg.id != ctx.source_message_id):
        raise ValueError('Preference source is not the current user message')
    old = db.scalar(select(PreferenceOperation).where(PreferenceOperation.operation_id == patch.operation_id))
    if old:
        if (old.scope, old.scope_key, old.source_message_id, old.values) != (patch.scope, key, msg.id, patch.values):
            raise ValueError('Conflicting preference retry')
        return old.revision
    row = PreferenceOperation(operation_id=patch.operation_id, scope=patch.scope, scope_key=key,
                              source_message_id=msg.id, values=dict(patch.values))
    db.add(row); db.flush()
    return row.revision


def resolve_preferences(db, ctx) -> EffectivePreferences:
    values, provenance = {}, {}
    for scope in ('persistent', 'day', 'call', 'turn'):
        try:
            key = ctx.scope_key(scope)
        except ValueError:
            continue
        layer, sources = {}, {}
        rows = db.scalars(select(PreferenceOperation).where(PreferenceOperation.scope == scope,
                PreferenceOperation.scope_key == key).order_by(PreferenceOperation.revision))
        for row in rows:
            for field, value in row.values.items():
                layer[field] = value
                sources[field] = {'scope': scope, 'message_id': row.source_message_id, 'revision': row.revision}
        for field, value in layer.items():
            if value is not None:
                values[field], provenance[field] = value, sources[field]
    return EffectivePreferences(values, provenance)


def restore_previous(db,operation_id,scope,fields,ctx):
    """An explicit undo is another operation, not mutation of the historical request."""
    validate_values({field:None for field in fields})
    from . import coaching
    if coaching.enabled():
        return coaching.restore_previous(db,operation_id,scope,fields,ctx)
    key=ctx.scope_key(scope)
    operation_id='undo:'+operation_id
    old=db.scalar(select(PreferenceOperation).where(PreferenceOperation.operation_id==operation_id))
    if old:
        if (old.scope,old.scope_key,old.source_message_id,set(old.values))!=(scope,key,ctx.source_message_id,set(fields)):
            raise ValueError('Conflicting undo retry')
        return old.revision
    rows=list(db.scalars(select(PreferenceOperation).where(PreferenceOperation.scope==scope,
                       PreferenceOperation.scope_key==key).order_by(PreferenceOperation.revision.desc())))
    values={}
    for field in fields:
        history=[row.values[field] for row in rows if field in row.values]
        values[field]=history[1] if len(history)>1 else None
    return apply_preference(db,PreferencePatch(operation_id,ctx.source_message_id,scope,values),ctx)
