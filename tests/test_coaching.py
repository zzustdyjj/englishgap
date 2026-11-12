from datetime import datetime, timezone, timedelta
from dataclasses import replace
import pytest
from test_flow import new_conv
from app.db import SessionLocal
from app.models import Message
from app.tutor.contracts import RequestContext


@pytest.fixture(autouse=True)
def enable_local_coaching(monkeypatch):
    monkeypatch.setenv('TUTOR_COACHING_DEV', '1')


def sample(i, dimension='vocabulary', outcome='difficulty', target=None, level=2, call='one'):
    return {'id': i, 'context': {'call_id': call, 'now': '2026-11-12T10:00:00+00:00'},
            'result': {'evidence': [{'dimension': dimension, 'outcome': outcome,
              'target': target or f'concept number {i}', 'level': level}], 'preferences': []}}


def test_distinct_targets_cooldown_and_no_reuse():
    from app.tutor.coaching import estimate
    repeated = [sample(i, target='same word') for i in range(1, 8)]
    assert estimate(repeated)['dimensions']['vocabulary']['level'] == 2
    rows = [sample(i) for i in range(1, 4)]
    profile = estimate(rows)
    assert profile['dimensions']['vocabulary']['level'] == 1
    assert len(profile['adjustments']) == 1
    # Lower-difficulty successes cannot move a high-difficulty estimate upward.
    easy = [sample(i, outcome='independent_pass', level=1, call=str(i % 2)) for i in range(1, 8)]
    assert estimate(easy)['dimensions']['vocabulary']['level'] == 2
    # A second dimension may not change during the five-turn cooldown.
    assert estimate(rows + [sample(i, 'grammar') for i in range(4, 7)])['dimensions']['grammar']['level'] == 2


def test_promotion_needs_independence_different_contexts_and_two_calls():
    from app.tutor.coaching import estimate
    rows = [sample(i, outcome='independent_pass') for i in range(1, 5)]
    assert estimate(rows)['dimensions']['vocabulary']['level'] == 2
    rows[-1]['context']['call_id'] = 'another'
    assert estimate(rows)['dimensions']['vocabulary']['level'] == 3
    rows += [sample(i, outcome='independent_pass', level=2, call=str(i)) for i in range(5, 13)]
    assert estimate(rows)['dimensions']['vocabulary']['level'] == 3
    for r in rows: r['result']['evidence'][0]['outcome'] = 'supported'
    assert estimate(rows)['dimensions']['vocabulary']['level'] == 2


def context(db, text='以后请只用英文解释，句子短一点，但解释详细些。', cid=None):
    cid = cid or new_conv()
    prior = Message(conversation_id=cid, role='assistant', text='The exhibition was surprisingly crowded.')
    user = Message(conversation_id=cid, role='user', text=text)
    reply = Message(conversation_id=cid, role='assistant', text='Here is a short explanation.')
    db.add_all([prior, user, reply]); db.flush()
    ctx = RequestContext(f'test-{user.id}', text, user.id, cid, 'call-a', 'phone', None,
                         datetime.now(timezone.utc))
    return ctx, reply.id


def test_scoped_preferences_depth_and_language_override_auto():
    from app.tutor.coaching import store, effective
    with SessionLocal() as db:
        ctx, reply = context(db)
        store(db, ctx, reply, {'preferences': [{'scope': 'persistent', 'quote': ctx.user_text,
              'values': {'explanation_language': 'en', 'sentence_style': 'short', 'explanation_depth': 'detailed'}}]})
        prefs = effective(db, ctx)
        assert prefs.values['explanation_language'] == 'en'
        assert prefs.values['explanation_depth'] == 'detailed'
        assert prefs.values['sentence_style'] == 'short'
        assert prefs.provenance['explanation_language']['scope'] == 'persistent'
        # A single-turn override expires; a newer explicit operation wins even if
        # the background extractor finishes late.
        from app.tutor.preferences import apply_preference, PreferencePatch
        newer = Message(conversation_id=ctx.conversation_id, role='user', text='今天用中文')
        db.add(newer); db.flush()
        next_ctx = replace(ctx, source_message_id=newer.id, user_text=newer.text, turn_id='next')
        apply_preference(db, PreferencePatch('coaching-test-'+str(newer.id), newer.id, 'day',
                                            {'explanation_language': 'zh'}), next_ctx)
        assert effective(db, next_ctx).values['explanation_language'] == 'zh'
        tomorrow = replace(next_ctx, now=next_ctx.now+timedelta(days=1))
        assert effective(db, tomorrow).values['explanation_language'] == 'en'
        db.rollback()


def test_invalid_sources_and_deleted_evidence_do_not_affect_profile():
    from app.tutor.coaching import store, records
    with SessionLocal() as db:
        ctx, reply = context(db, 'I cannot understand the word exhibition in that sentence.')
        raw = {'evidence': [{'dimension': 'vocabulary', 'outcome': 'difficulty', 'level': 2,
                            'target': 'exhibition', 'quote': 'cannot understand the word exhibition',
                            'basis': 'explicit_difficulty'}]}
        store(db, ctx, reply, raw)
        assert any(r['id'] == ctx.source_message_id for r in records(db))
        db.get(Message, ctx.source_message_id).deleted_at = datetime.now()
        db.flush()
        assert all(r['id'] != ctx.source_message_id for r in records(db))
        db.rollback()
    with SessionLocal() as db:
        ctx, reply = context(db, 'Yes.')
        assert store(db, ctx, reply, {'evidence': [{'dimension': 'expression', 'outcome': 'independent_pass',
            'level': 4, 'target': 'Yes.', 'quote': 'Yes.', 'basis': 'independent_expression'}]}) is False
        db.rollback()


def test_listening_requires_actual_heard_audio_and_shadowing_never_proves_mastery():
    from app.tutor.coaching import store, records
    from app.tutor.evidence import LearningEvent, record_learning_event
    with SessionLocal() as db:
        ctx, reply = context(db, 'The exhibition was surprisingly crowded.')
        raw = {'evidence': [{'dimension': 'listening', 'outcome': 'independent_pass', 'level': 2,
               'target': 'exhibition', 'quote': ctx.user_text, 'basis': 'meaningful_reply'}]}
        store(db, ctx, reply, raw)
        row = next(r for r in records(db) if r['id'] == ctx.source_message_id)
        assert row['result']['evidence'] == []
        db.rollback()
    with SessionLocal() as db:
        ctx, reply = context(db, 'The exhibition was surprisingly crowded.')
        record_learning_event(db, LearningEvent('shadow-test-'+str(ctx.source_message_id), 'shadowed', ctx.source_message_id))
        raw['evidence'][0].update(dimension='expression', quote=ctx.user_text, basis='independent_expression')
        store(db, ctx, reply, raw)
        row = next(r for r in records(db) if r['id'] == ctx.source_message_id)
        assert row['result']['evidence'] == []
        db.rollback()


def test_fabricated_quotes_and_unstated_persistent_scope_rejected():
    from app.tutor.coaching import store, records
    with SessionLocal() as db:
        ctx, reply = context(db, '这句解释详细些，给我两个例子。')
        store(db, ctx, reply, {'preferences': [{'scope': 'persistent', 'quote': '以后都详细',
                                               'values': {'explanation_depth': 'detailed'}}]})
        assert next(r for r in records(db) if r['id'] == ctx.source_message_id)['result']['preferences'] == []
        db.rollback()


def test_brief_explicit_requests_are_preferences_not_ability(monkeypatch):
    from app.tutor.coaching import store, effective, records, estimate
    with SessionLocal() as db:
        ctx, reply = context(db, '以后慢点')
        assert store(db,ctx,reply,{'preferences':[{'scope':'persistent','quote':ctx.user_text,'values':{'speech_rate':.9}}]})
        assert effective(db,ctx).values['speech_rate'] == .9
        assert estimate(records(db))['dimensions']['listening']['confidence'] == 'insufficient'
        db.rollback()


def test_confirmed_asr_repair_invalidates_old_learning_evidence():
    from app.tutor.coaching import store, records
    from app.tutor.models import TranscriptConfirmation
    with SessionLocal() as db:
        ctx, reply = context(db,'I cannot understand the word exhibition.')
        store(db,ctx,reply,{'evidence':[{'dimension':'vocabulary','outcome':'difficulty','level':2,
            'target':'exhibition','quote':ctx.user_text,'basis':'explicit_difficulty'}]})
        db.add(TranscriptConfirmation(analysis_id='repair-'+str(ctx.source_message_id),source_message_id=ctx.source_message_id,
            confirmation_message_id=reply,original_transcript=ctx.user_text,resolved_transcript='I can understand the word exhibition.'))
        db.flush()
        assert all(r['id'] != ctx.source_message_id for r in records(db))
        db.rollback()


def test_restore_previous_can_use_background_explicit_preferences():
    from app.tutor.coaching import store, effective
    from app.tutor.preferences import restore_previous
    with SessionLocal() as db:
        ctx, reply = context(db,'以后请用英文解释')
        store(db,ctx,reply,{'preferences':[{'scope':'persistent','quote':ctx.user_text,'values':{'explanation_language':'en'}}]})
        ctx2, reply2 = context(db,'以后请用中文解释',ctx.conversation_id)
        store(db,ctx2,reply2,{'preferences':[{'scope':'persistent','quote':ctx2.user_text,'values':{'explanation_language':'zh'}}]})
        ctx3, _ = context(db,'恢复之前的长期解释语言',ctx.conversation_id)
        restore_previous(db,'restore-bg-'+str(ctx3.source_message_id),'persistent',['explanation_language'],ctx3)
        assert effective(db,ctx3).values['explanation_language'] == 'en'
        db.rollback()


def test_http_successes_need_two_local_dates_not_utc_midnight():
    from app.tutor.coaching import estimate
    rows=[sample(i,outcome='independent_pass',call=None) for i in range(1,5)]
    for i,row in enumerate(rows):
        row['context']['now']='2026-11-11T23:59:00+00:00' if i<2 else '2026-11-12T00:01:00+00:00'
        row['context']['timezone']='Asia/Shanghai'
    assert estimate(rows)['dimensions']['vocabulary']['level']==2


def test_purge_removes_observation_quotes_with_source():
    from app.tutor.coaching import store
    from app.tutor.coaching_models import CoachingObservation
    from app.tutor.audio import purge_message_audio
    with SessionLocal() as db:
        ctx,reply=context(db)
        store(db,ctx,reply,{'preferences':[{'scope':'persistent','quote':ctx.user_text,'values':{'explanation_language':'en'}}]})
        assert db.get(CoachingObservation,ctx.source_message_id)
        purge_message_audio(db,[ctx.source_message_id]);db.flush()
        assert db.get(CoachingObservation,ctx.source_message_id) is None
        db.rollback()


def test_replay_and_no_quiz_do_not_create_unrequested_preferences():
    from app.tutor.coaching import store,records
    with SessionLocal() as db:
        ctx,reply=context(db,'刚才有车鸣笛，没听清，再放一次。先别考我。')
        store(db,ctx,reply,{'preferences':[
            {'scope':'turn','quote':'再放一次','values':{'speech_rate':None}},
            {'scope':'turn','quote':'先别考我','values':{'hint_level':'light'}}]})
        assert next(r for r in records(db) if r['id']==ctx.source_message_id)['result']['preferences']==[]
        db.rollback()
