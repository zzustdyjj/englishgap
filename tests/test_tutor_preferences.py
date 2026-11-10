from dataclasses import replace
from datetime import datetime, timezone, timedelta
import uuid
import pytest
from test_flow import new_conv
from app.db import SessionLocal
from app.models import Message
from app.tutor.contracts import RequestContext


def setup_context(db):
    cid = new_conv()
    msg = Message(conversation_id=cid, role='user', text='以后简单点，今天先讲详细些。')
    db.add(msg); db.flush()
    return RequestContext(uuid.uuid4().hex, msg.text, msg.id, cid, uuid.uuid4().hex, 'phone', None,
                          datetime(2026, 11, 10, 15, 59, tzinfo=timezone.utc))


def test_scopes_precedence_and_midnight_not_call_disconnect():
    from app.tutor.preferences import PreferencePatch, apply_preference, resolve_preferences
    with SessionLocal() as db:
        ctx = setup_context(db)
        for scope, style in [('persistent', 'short'), ('day', 'detailed'), ('call', 'natural'), ('turn', 'very_short')]:
            patch = PreferencePatch(uuid.uuid4().hex, ctx.source_message_id, scope, {'sentence_style': style})
            apply_preference(db, patch, ctx)
        assert resolve_preferences(db, ctx).values['sentence_style'] == 'very_short'
        other_turn = replace(ctx, turn_id='next')
        assert resolve_preferences(db, other_turn).values['sentence_style'] == 'natural'
        disconnected = replace(other_turn, call_id=None)
        assert resolve_preferences(db, disconnected).values['sentence_style'] == 'detailed'
        tomorrow = replace(disconnected, now=ctx.now + timedelta(minutes=2))
        assert resolve_preferences(db, tomorrow).values['sentence_style'] == 'short'
        other_device = replace(other_turn, device_id='tablet')
        assert resolve_preferences(db, other_device).values['sentence_style'] == 'detailed'


def test_idempotence_conflicting_retry_and_invalid_update_are_atomic():
    from app.tutor.preferences import PreferencePatch, apply_preference, resolve_preferences
    with SessionLocal() as db:
        ctx = setup_context(db)
        patch = PreferencePatch(uuid.uuid4().hex, ctx.source_message_id, 'persistent', {'vocabulary': 'common'})
        revision = apply_preference(db, patch, ctx)
        assert apply_preference(db, patch, ctx) == revision
        with pytest.raises(ValueError):
            apply_preference(db, replace(patch, values={'vocabulary': 'advanced'}), ctx)
        with pytest.raises(ValueError):
            apply_preference(db, replace(patch, operation_id=uuid.uuid4().hex, values={'vocabulary': 'advanced', 'speech_rate': -1}), ctx)
        assert resolve_preferences(db, ctx).values['vocabulary'] == 'common'


def test_missing_source_or_inferred_persistent_change_rejected():
    from app.tutor.preferences import PreferencePatch, apply_preference
    with SessionLocal() as db:
        ctx = setup_context(db)
        with pytest.raises(ValueError):
            apply_preference(db, PreferencePatch(uuid.uuid4().hex, -1, 'persistent', {'pronunciation_check': True}), ctx)
        with pytest.raises(ValueError):
            apply_preference(db, PreferencePatch(uuid.uuid4().hex, ctx.source_message_id, 'persistent', {'pronunciation_check': True}, explicit=False), ctx)


def test_restore_previous_explicit_value_is_idempotent():
    from app.tutor.preferences import PreferencePatch,apply_preference,resolve_preferences,restore_previous
    with SessionLocal() as db:
        ctx=setup_context(db)
        for rate in (0.8,1.2):
            apply_preference(db,PreferencePatch(uuid.uuid4().hex,ctx.source_message_id,'persistent',{'speech_rate':rate}),ctx)
        op=uuid.uuid4().hex
        revision=restore_previous(db,op,'persistent',['speech_rate'],ctx)
        assert resolve_preferences(db,ctx).values['speech_rate']==0.8
        assert restore_previous(db,op,'persistent',['speech_rate'],ctx)==revision
