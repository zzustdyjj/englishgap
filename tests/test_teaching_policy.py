import pytest
from test_flow import new_conv
from app.db import SessionLocal
from app.models import Conversation


@pytest.mark.parametrize('mode,waiting,pronunciation,want_weave,want_pronunciation', [
    ('casual', False, False, True, False),
    ('question', False, False, False, False),
    ('audio_control', False, False, False, False),
    ('casual', True, False, False, False),
    ('pronunciation', False, True, False, True),
    ('unknown', False, False, False, False),
])
def test_teaching_request_gates(mode, waiting, pronunciation, want_weave, want_pronunciation):
    from app.tutor.policy import TurnIntent, teaching_policy
    p = teaching_policy(None, TurnIntent(mode=mode, explicit_pronunciation=pronunciation), waiting)
    assert p.allow_weave is want_weave
    assert p.allow_pronunciation is want_pronunciation
    assert p.correction_scope == 'grammar_and_usage'


def test_question_has_no_weave_candidates_in_actual_history(monkeypatch):
    from app import main, weave
    from app.tutor.features import set_feature
    from app.tutor.policy import TurnIntent
    cid = new_conv()
    monkeypatch.setattr(weave, 'rules', lambda targets: 'SHOULD_NOT_INSERT')
    with SessionLocal() as db:
        set_feature(db, 'teaching_policy', True)
        history = main._chat_history(db.get(Conversation, cid), tutor_intent=TurnIntent(mode='question'))
        assert 'SHOULD_NOT_INSERT' not in history[0]['content']
        set_feature(db, 'teaching_policy', False)
        db.commit()


def test_unclassified_realtime_context_keeps_conditional_review_candidates(monkeypatch):
    from app import main,weave
    from app.tutor.features import set_feature
    cid=new_conv()
    monkeypatch.setattr(weave,'rules',lambda targets:'CONDITIONAL_CANDIDATES')
    with SessionLocal() as db:
        set_feature(db,'teaching_policy',True)
        text=main._chat_history(db.get(Conversation,cid),live=True)[0]['content']
        assert 'CONDITIONAL_CANDIDATES' in text
        assert '仅在用户自然闲聊' in text
        set_feature(db,'teaching_policy',False);db.commit()
