import uuid
import pytest
from test_flow import new_conv
from app.db import SessionLocal
from app.models import Message, Unit, Gap


def test_shadowing_does_not_advance_and_event_is_idempotent():
    from app.tutor.evidence import LearningEvent, record_learning_event
    cid = new_conv()
    with SessionLocal() as db:
        msg = Message(conversation_id=cid, role='user', text='I went home.')
        unit = Unit(unit_type='expression', key=uuid.uuid4().hex, display='I went home.')
        gap = Gap(unit=unit, gap_type='不会用', stability=3.0, review_count=2)
        db.add_all([msg, gap]); db.flush()
        e = LearningEvent(event_id=uuid.uuid4().hex, kind='shadowed', source_message_id=msg.id, gap_id=gap.id)
        assert record_learning_event(db, e) == record_learning_event(db, e)
        assert gap.stability == 3.0 and gap.review_count == 2
        with pytest.raises(ValueError):
            record_learning_event(db, LearningEvent(event_id=e.event_id, kind='independent_pass', source_message_id=msg.id, gap_id=gap.id))


def test_pronunciation_evidence_requires_live_owned_recording():
    from app.tutor.evidence import LearningEvent, record_learning_event
    cid = new_conv()
    with SessionLocal() as db:
        msg = Message(conversation_id=cid, role='user', text='test')
        db.add(msg); db.flush()
        with pytest.raises(ValueError):
            record_learning_event(db, LearningEvent(event_id=uuid.uuid4().hex, kind='explained', source_message_id=msg.id,
                origin='pronunciation', consent_scope='explicit', audio_ref=msg.id))


def test_repeat_only_and_unrequested_pronunciation_create_no_gap():
    from app import extract
    from app.models import Conversation, RecordBatch
    from app.tutor.features import set_feature
    cid = new_conv()
    with SessionLocal() as db:
        set_feature(db, 'teaching_policy', True)
        conv = db.get(Conversation, cid)
        batch = RecordBatch(conversation_id=cid)
        db.add(batch); db.flush()
        items = [
            {'unit': {'type': 'expression', 'key': 'repeat', 'display': 'repeat'}, 'category': '听力',
             'evidence': {'kind': 'playback_control'}, 'gap_type': '听不出'},
            {'unit': {'type': 'pronunciation', 'key': 't', 'display': 't'}, 'category': '发音'}]
        assert extract.apply_items(db, conv, batch, items, [], {}, {}) == []
        set_feature(db, 'teaching_policy', False)
        db.commit()
