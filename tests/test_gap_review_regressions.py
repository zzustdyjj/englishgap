from datetime import datetime,timedelta
from sqlalchemy import select
from test_gap_recording import db,source,apply,item
from test_gap_scheduling import result
from app import main,manage
from app.models import Gap,ReviewAttempt
from app.gap_learning import scheduling,evidence
from app.gap_learning.models import GapEvidence,GapLearningState


def test_corrected_event_can_be_reorganized(db):
    a,u=source(db);u.created_at=datetime(2026,11,1,12);g=db.get(Gap,apply(db,a,u)[0]['gap_id'])
    a2,u2=source(db,'My phone died on the way to work.',prior='What happened?',cid=u.conversation_id)
    ev=result(db,g,u2,a2,day=2)
    scheduling.apply_result(db,g,ev)
    u2.text='My camera died on the way to work.';db.flush()
    evidence.invalidate_sources(db,[u2.id],'edited')
    updated=result(db,g,u2,a2,day=2)
    assert scheduling.apply_result(db,g,updated)
    assert g.review_count==1


def test_undone_event_can_be_reorganized(db):
    a,u=source(db);u.created_at=datetime(2026,11,1,12);g=db.get(Gap,apply(db,a,u)[0]['gap_id'])
    a2,u2=source(db,'My phone died on the way to work.',prior='What happened?',cid=u.conversation_id)
    ev=result(db,g,u2,a2,day=2);ev.batch_id=901
    scheduling.apply_result(db,g,ev)
    scheduling.invalidate_batch(db,901)
    ev.batch_id=902
    assert scheduling.apply_result(db,g,ev)
    assert g.review_count==1


def test_merge_transfers_events_without_orphans_or_progress_loss(db):
    a,u=source(db);g1=db.get(Gap,apply(db,a,u)[0]['gap_id'])
    a2,u2=source(db,'这个短语是什么意思？',prior='The battery ran out.')
    g2=db.get(Gap,apply(db,a2,u2,key='run out#电量耗尽')[0]['gap_id'])
    for g,day in [(g1,2),(g2,4)]:
        attempt=ReviewAttempt(gap_id=g.id,mode='text',answer_text='The battery stopped working.',
            verdict='pass',ai_verdict='pass',created_at=datetime(2026,11,1,12)+timedelta(days=day))
        main._finish_attempt(db,g,attempt)
    source_id=g2.id
    merged=manage.merge_gaps(db,g2,g1);before=merged.review_count
    scheduling.rebuild(db,merged.id)
    assert merged.review_count==before==2
    assert db.get(GapLearningState,source_id) is None
    assert not db.scalars(select(GapEvidence).where(GapEvidence.gap_id==source_id)).first()


def test_manual_status_survives_rebuild(db):
    a,u=source(db);u.created_at=datetime(2026,11,1,12);g=db.get(Gap,apply(db,a,u)[0]['gap_id'])
    main.update_gap(g.id,main.GapPatch(status='solved'),db)
    scheduling.rebuild(db,g.id)
    assert g.status=='solved'
    main.update_gap(g.id,main.GapPatch(status='active'),db)
    scheduling.rebuild(db,g.id)
    assert g.status=='active'


def test_first_independent_or_hinted_only_initializes(db):
    for outcome,expected,key in [('independent',4.,'die#停止工作'),('hinted',2.,'freeze#寒冷')]:
        a,u=source(db,'My phone died on the way to work.',prior='What happened on the commute?')
        out=apply(db,a,u,outcome=outcome,key=key)
        g=db.get(Gap,out[0]['gap_id'])
        assert g.stability==expected


def test_new_difficulty_reopens_solved_without_counting_failure(db):
    a,u=source(db);u.created_at=datetime(2026,11,1,12);g=db.get(Gap,apply(db,a,u)[0]['gap_id'])
    main.update_gap(g.id,main.GapPatch(status='solved'),db)
    a2,u2=source(db,'这里 died 什么意思，我又不懂了。',cid=u.conversation_id)
    u2.created_at=datetime.now()+timedelta(days=1)
    apply(db,a2,u2)
    assert g.status=='active' and g.lapses==0
