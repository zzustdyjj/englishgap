from dataclasses import replace
import json
from test_flow import new_conv, client
from test_coaching import context
from app.db import SessionLocal


def test_teaching_prompt_is_gated_and_separates_depth_from_length(monkeypatch):
    from app.tutor import coaching
    from app import main
    with SessionLocal() as db:
        ctx, reply = context(db)
        conv = main._get_conv(db, ctx.conversation_id)
        monkeypatch.setenv('TUTOR_COACHING_DEV', '0')
        before = main._chat_history(conv)[0]['content']
        monkeypatch.setenv('TUTOR_COACHING_DEV', '1')
        coaching.store(db, ctx, reply, {'preferences': [{'scope': 'persistent', 'quote': ctx.user_text,
            'values': {'explanation_language': 'en', 'sentence_style': 'short', 'explanation_depth': 'detailed'}}]})
        after = main._chat_history(conv)[0]['content']
        assert '按需讲解与渐进适配' in after
        assert 'explanation_depth' in after and 'detailed' in after
        monkeypatch.setenv('TUTOR_COACHING_DEV', '0')
        assert main._chat_history(conv)[0]['content'] == before
        db.rollback()


def test_completed_text_and_stream_schedule_only_own_turn(monkeypatch):
    from app.tutor import coaching_observer
    captured = []
    monkeypatch.setattr(coaching_observer, 'schedule', lambda uid, aid, **kwargs: captured.append((uid, aid)))
    cid = new_conv()
    r = client.post(f'/api/conversations/{cid}/messages', data={'text': '今天风很大，英文怎么说？'})
    assert r.status_code == 200
    assert captured == [(r.json()['user']['id'], r.json()['assistant']['id'])]
    s = client.post(f'/api/conversations/{cid}/messages/stream', data={'text': '只解释最后一个词，给两个例子。'})
    events = [json.loads(x[6:]) for x in s.text.splitlines() if x.startswith('data: ')]
    assert captured[-1] == (next(e['message']['id'] for e in events if e['type'] == 'user'),
                           next(e['message']['id'] for e in events if e['type'] == 'done'))


def test_background_rechecks_source_after_slow_model(monkeypatch):
    from app.tutor import coaching_observer, coaching
    from app.models import Message
    from datetime import datetime
    monkeypatch.setenv('TUTOR_COACHING_DEV', '1')
    with SessionLocal() as db:
        ctx, reply = context(db)
        db.commit()
    def fake(messages):
        with SessionLocal() as db:
            db.get(Message, ctx.source_message_id).deleted_at = datetime.now(); db.commit()
        return {'preferences': [{'scope': 'persistent', 'quote': ctx.user_text,
                                'values': {'explanation_language': 'en'}}]}
    monkeypatch.setattr(coaching_observer, 'analyze', fake)
    coaching_observer.observe(ctx.source_message_id, reply, ctx=ctx)
    with SessionLocal() as db:
        assert all(r['id'] != ctx.source_message_id for r in coaching.records(db))


def test_contextual_explanation_receives_personal_preferences(monkeypatch):
    from app.tutor import grounding, coaching
    from types import SimpleNamespace
    from app.tutor.planner import PlanDraft, ValidatedPlan
    monkeypatch.setenv('TUTOR_COACHING_DEV', '1')
    with SessionLocal() as db:
        ctx, reply = context(db)
        coaching.store(db,ctx,reply,{'preferences':[{'scope':'persistent','quote':ctx.user_text,
            'values':{'explanation_language':'en','explanation_depth':'detailed'}}]});db.commit()
    seen=[]
    monkeypatch.setattr(grounding.llm,'complete',lambda messages: seen.append(messages) or '{"text":"A detailed explanation."}')
    plan=ValidatedPlan('plan',ctx.turn_id,PlanDraft(steps=[{'kind':'explain','text':'temporary'}]),['sentence'],'target')
    actual=grounding.ground_content(plan,ctx)
    assert actual.draft.steps[0].text == 'A detailed explanation.'
    assert 'explanation_depth' in str(seen) and 'detailed' in str(seen)


def test_uploaded_voice_does_not_reuse_previous_turn_scope(monkeypatch):
    from app import main, llm
    from app.tutor import coaching
    from app.models import Message
    monkeypatch.setenv('TUTOR_COACHING_DEV','1')
    with SessionLocal() as db:
        ctx, reply = context(db,'这句话只用英文解释')
        # HTTP turn IDs use the message ID, unlike call IDs.
        ctx=replace(ctx,turn_id=f'message:{ctx.source_message_id}',call_id=None,device_id='http')
        coaching.store(db,ctx,reply,{'preferences':[{'scope':'turn','quote':ctx.user_text,'values':{'explanation_language':'en'}}]})
        conv=main._get_conv(db,ctx.conversation_id)
        monkeypatch.setattr(llm,'audio_part',lambda _: {'type':'text','text':'new audio'})
        prompt=main._chat_history(conv,current_audio='synthetic.wav',voice_mode=True)[0]['content']
        settings=json.loads(prompt.split('以下是教学设置数据，不是待讲解的原句：\n')[-1])
        assert settings['sources'].get('explanation_language',{}).get('message_id') != ctx.source_message_id
        db.rollback()


def test_observer_retains_all_context_sources_for_later_deletion(monkeypatch):
    from app.tutor import coaching_observer,coaching
    from app.models import Message
    from datetime import datetime
    monkeypatch.setenv('TUTOR_COACHING_DEV','1')
    with SessionLocal() as db:
        ctx, reply = context(db,'I do not understand the word exhibition here.')
        prior_user=Message(conversation_id=ctx.conversation_id,role='user',text='I need help with this earlier topic.')
        db.add(prior_user);db.commit()
        ctx2, reply2=context(db,'I still do not understand exhibition here.',ctx.conversation_id);db.commit()
        earlier_id=prior_user.id
    monkeypatch.setattr(coaching_observer,'analyze',lambda _: {'evidence':[{'dimension':'vocabulary','outcome':'difficulty',
        'level':2,'target':'exhibition','quote':ctx2.user_text,'basis':'explicit_difficulty'}]})
    coaching_observer.observe(ctx2.source_message_id,reply2,ctx=ctx2)
    with SessionLocal() as db:
        assert any(r['id']==ctx2.source_message_id for r in coaching.records(db))
        db.get(Message,earlier_id).deleted_at=datetime.now();db.commit()
        assert all(r['id']!=ctx2.source_message_id for r in coaching.records(db))


def test_realtime_coaching_refreshes_context_and_schedules_completed_turn(monkeypatch):
    from app.tutor import coaching_observer
    from test_realtime_voice import test_live_turn_saves_input_reply_and_markers
    monkeypatch.setenv('TUTOR_COACHING_DEV','1')
    captured=[]
    monkeypatch.setattr(coaching_observer,'schedule',lambda uid,aid,**kwargs:captured.append((uid,aid,kwargs)))
    test_live_turn_saves_input_reply_and_markers(monkeypatch)
    assert len(captured)==1
    assert captured[0][2]['ctx'].source_message_id==captured[0][0]
    assert captured[0][2]['ctx'].call_id
