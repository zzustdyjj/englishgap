import importlib.util
from datetime import datetime,timedelta
from test_gap_recording import db,source,apply
from app.models import Gap, Message
from app.gap_learning.contracts import ReviewContext


def setup(db):
    assert importlib.util.find_spec('app.gap_learning.opportunities'), 'opportunity controller missing'
    a,u=source(db)
    g=db.get(Gap,apply(db,a,u)[0]['gap_id'])
    g.due_at=datetime(2026,11,1)
    return g,u


def turn(db,cid,n):
    for _ in range(n):
        a,u=source(db,'I rode my bike to the laboratory this morning.',prior='How was the trip?',cid=cid)
    return u


def reserve(db,g,u,now=None,mode='redirect',blocked=False):
    from app.gap_learning.opportunities import reserve
    ctx=ReviewContext(conversation_id=u.conversation_id,source_id=u.id,call_id='call',
                      now=now or datetime(2026,11,12,12),blocked=blocked)
    return reserve(db,ctx,g.id,mode)


def emit(db,o,u):
    from app.gap_learning.opportunities import finalize
    a=Message(conversation_id=u.conversation_id,role='assistant',text=f'[复习:{o.gap_id}] Did you get there?')
    db.add(a);db.flush();finalize(db,o.id,a.id)


def test_unresolved_question_blocks_review(db):
    g,u=setup(db)
    assert reserve(db,g,u,blocked=True) is None
    _,u=source(db,'Why do we need this preposition?',cid=u.conversation_id)
    assert reserve(db,g,u) is None


def test_eight_turn_cooldown(db):
    g,u=setup(db);u=turn(db,u.conversation_id,1)
    o=reserve(db,g,u,mode='incidental');assert o
    emit(db,o,u)
    u=turn(db,u.conversation_id,7)
    assert reserve(db,g,u,mode='incidental') is None
    u=turn(db,u.conversation_id,1)
    # Same target is not asked twice today even when the general budget opens.
    assert reserve(db,g,u,mode='incidental') is None


def test_two_in_rolling_thirty_minutes(db):
    g,u=setup(db)
    for i in range(3):
        if i:
            # New target avoids the per-target daily cooldown.
            _,q=source(db,f'我想记住 expression {i}',cid=u.conversation_id)
            from test_gap_recording import apply as record
            g=db.get(Gap,record(db,db.get(Message,q.id-1),q,intent='enroll',key=f'expression{i}#表达')[0]['gap_id'])
            g.due_at=datetime(2026,11,1)
        u=turn(db,u.conversation_id,8)
        o=reserve(db,g,u,now=datetime(2026,11,12,12)+timedelta(minutes=i*11))
        if i<2:assert o;emit(db,o,u)
        else:assert o is None


def test_ten_minute_redirect_spacing(db):
    g,u=setup(db);u=turn(db,u.conversation_id,1)
    o=reserve(db,g,u);assert o;emit(db,o,u)
    u=turn(db,u.conversation_id,9)
    assert reserve(db,g,u,now=datetime(2026,11,12,12,9)) is None


def test_reconnect_and_two_devices_share_budget(db):
    g,u=setup(db);u=turn(db,u.conversation_id,1)
    o=reserve(db,g,u);assert o
    assert reserve(db,g,u) is None  # Existing reservation cannot be handed out twice.
    emit(db,o,u)
    u=turn(db,u.conversation_id,1)
    assert reserve(db,g,u) is None


def test_decline_and_day_pause(db):
    g,u=setup(db)
    _,u=source(db,'今天先别复习',cid=u.conversation_id)
    # Keep the control message on the simulated day, not the wall-clock day.
    u.created_at=datetime(2026,11,12,12)
    db.flush()
    assert reserve(db,g,u) is None
    u=turn(db,u.conversation_id,12)
    assert reserve(db,g,u,now=datetime(2026,11,12,13)) is None
    assert reserve(db,g,u,now=datetime(2026,11,13,12)) is not None


def test_cancelled_unspoken_opportunity_releases_budget(db):
    g,u=setup(db);u=turn(db,u.conversation_id,1)
    o=reserve(db,g,u);assert o
    from app.gap_learning.opportunities import finalize
    finalize(db,o.id,None)
    u=turn(db,u.conversation_id,1)
    assert reserve(db,g,u) is not None
