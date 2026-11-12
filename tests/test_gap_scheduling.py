import importlib.util
from datetime import datetime, timedelta
from sqlalchemy import select
from test_gap_recording import db, source, item, apply
from app.models import Gap, Message


def result(db,gap,u,a,outcome='independent',day=0,scene='commute',episode=None):
    assert importlib.util.find_spec('app.gap_learning.scheduling'), 'learning scheduler missing'
    from app.gap_learning.contracts import LearningResult
    from app.gap_learning.evidence import validate_evidence
    u.created_at=datetime(2026,11,1,12)+timedelta(days=day)
    raw=item(a,u)['learning'];raw.update(outcome=outcome,context_signature=scene)
    ev=validate_evidence(db,raw)
    assert ev is not None
    return LearningResult(evidence=ev,gap_id=gap.id,episode=episode or str(u.id))


def test_shadowing_does_not_prove_mastery(db):
    a,u=source(db);u.created_at=datetime(2026,11,1,12);g=db.get(Gap,apply(db,a,u)[0]['gap_id'])
    from app.gap_learning import scheduling
    before=g.stability
    a2,u2=source(db,'My battery died.',prior='My battery died.',cid=u.conversation_id)
    ev=result(db,g,u2,a2)
    scheduling.apply_result(db,g,ev)
    assert g.stability==before and g.review_count==0


def test_same_episode_counts_once(db):
    a,u=source(db);u.created_at=datetime(2026,11,1,12);g=db.get(Gap,apply(db,a,u)[0]['gap_id'])
    from app.gap_learning import scheduling
    a2,u2=source(db,'My phone died while I was taking a picture.',prior='What happened to your phone?',cid=u.conversation_id)
    ev=result(db,g,u2,a2,day=2)
    assert scheduling.apply_result(db,g,ev)
    first=g.stability
    assert not scheduling.apply_result(db,g,ev)
    assert g.stability==first and g.review_count==1


def test_alternative_expression_is_not_failure(db):
    a,u=source(db);u.created_at=datetime(2026,11,1,12);g=db.get(Gap,apply(db,a,u)[0]['gap_id'])
    from app.gap_learning import scheduling
    a2,u2=source(db,'There was no charge left.',prior='What happened?',cid=u.conversation_id)
    before=g.stability
    ev=result(db,g,u2,a2,outcome='fail',day=2)
    scheduling.apply_result(db,g,ev)
    assert g.stability==before and g.lapses==0


def test_mastery_requires_three_days_two_contexts(db):
    a,u=source(db);u.created_at=datetime(2026,11,1,12);g=db.get(Gap,apply(db,a,u)[0]['gap_id'])
    from app.gap_learning import scheduling
    for day in [2,4,6]:
        a2,u2=source(db,'My phone died on the way to work.',prior='What happened on your commute?',cid=u.conversation_id)
        scheduling.apply_result(db,g,result(db,g,u2,a2,day=day,scene='commute'))
    assert g.status=='active'
    a2,u2=source(db,'My camera died while taking a picture.',prior='What happened on the holiday?',cid=u.conversation_id)
    scheduling.apply_result(db,g,result(db,g,u2,a2,day=8,scene='holiday'))
    assert g.status=='solved'


def test_corrected_source_preserves_later_success(db):
    a,u=source(db);u.created_at=datetime(2026,11,1,12);g=db.get(Gap,apply(db,a,u)[0]['gap_id'])
    from app.gap_learning import scheduling,evidence
    successes=[]
    for day in [2,4]:
        a2,u2=source(db,'My phone died on the way to work.',prior='What happened?',cid=u.conversation_id)
        scheduling.apply_result(db,g,result(db,g,u2,a2,day=day))
        successes.append(u2)
    old=g.stability
    successes[0].text='Corrected transcript';db.flush()
    evidence.invalidate_sources(db,[successes[0].id],'edited')
    assert 2 < g.stability < old
    assert g.review_count==1


def test_restore_and_purge_evidence(db):
    a,u=source(db);u.created_at=datetime(2026,11,1,12);g=db.get(Gap,apply(db,a,u)[0]['gap_id'])
    from app.gap_learning import scheduling,evidence
    a2,u2=source(db,'My phone died on the way to work.',prior='What happened?',cid=u.conversation_id)
    scheduling.apply_result(db,g,result(db,g,u2,a2,day=2))
    u2.deleted_at=datetime.now();db.flush()
    evidence.invalidate_sources(db,[u2.id],'deleted')
    assert g.review_count==0
    u2.deleted_at=None;db.flush()
    evidence.invalidate_sources(db,[u2.id],'restore')
    assert g.review_count==1
