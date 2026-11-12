import importlib.util
from datetime import datetime
import pytest
from sqlalchemy import select
from test_flow import new_conv
from app.db import SessionLocal, init_db
from app.models import Message, Conversation, RecordBatch, Gap


@pytest.fixture
def db(monkeypatch,tmp_path):
    from app import config
    monkeypatch.setattr(config,'STORAGE_ROOT',tmp_path)
    monkeypatch.setattr(config,'ACCOUNTS_ENABLED',False)
    monkeypatch.setenv('GAP_LEARNING_DEV', '1')
    init_db()
    with SessionLocal() as session:
        yield session
        session.rollback()


def source(db, text='这里 died 是什么意思？', prior='My battery died.', cid=None):
    if cid is None:
        conv=Conversation(title='Synthetic GAP test',source='chat')
        db.add(conv);db.flush();cid=conv.id
    a = Message(conversation_id=cid, role='assistant', text=prior)
    u = Message(conversation_id=cid, role='user', text=text)
    db.add_all([a, u]); db.flush()
    return a, u


def item(a, u, intent='difficulty', outcome='explained', key='die#停止工作'):
    return {'unit': {'type': 'word', 'key': key, 'display': 'die'},
            'category': '单词', 'label': '不懂', 'recall_question': '电池 died 指什么？',
            'answer': '停止工作、没电', 'evidence': {'strength': 'strong'},
            'learning': {'source_id': u.id, 'quote': u.text, 'context_ids': [a.id],
                         'target': key, 'intent': intent, 'outcome': outcome},
            'encounter': {'question': u.text, 'scene': '去实验室的路上'}}


def apply(db, a, u, **kwargs):
    assert importlib.util.find_spec('app.gap_learning.recording'), 'recording adapter missing'
    from app import extract
    batch = RecordBatch(conversation_id=u.conversation_id); db.add(batch); db.flush()
    return extract.apply_items(db, db.get(Conversation,u.conversation_id), batch,
                               [item(a, u, **kwargs)], [], {}, {})


def test_followup_extends_same_gap_without_failure(db):
    a,u=source(db)
    result=apply(db,a,u)
    gap=db.get(Gap,result[0]['gap_id'])
    assert gap.status=='active' and gap.lapses==0
    s=gap.stability
    a2,u2=source(db,'这里为什么也能用于手机？',cid=u.conversation_id)
    again=apply(db,a2,u2,intent='followup')
    assert again[0]['gap_id']==gap.id
    assert gap.lapses==0 and gap.stability==s
    assert len(gap.encounters)==1


def test_exploration_requires_explicit_enrollment(db):
    a,u=source(db,'懂了，还有别的说法吗？')
    assert apply(db,a,u,intent='exploration')==[]
    a2,u2=source(db,'刚才那个 die 我也想记住，以后带我练',cid=u.conversation_id)
    assert len(apply(db,a2,u2,intent='enroll'))==1


def test_preference_memory_is_not_gap(db):
    a,u=source(db,'记住我喜欢慢一点说')
    assert apply(db,a,u,intent='enroll')==[]


def test_related_senses_do_not_merge(db):
    a,u=source(db)
    g1=apply(db,a,u)[0]['gap_id']
    a2,u2=source(db,'人物的 die 是什么意思？',prior='The character died.',cid=u.conversation_id)
    g2=apply(db,a2,u2,key='die#生命结束')[0]['gap_id']
    assert g1!=g2


def test_ambiguous_reference_stays_unconfirmed(db):
    a,u=source(db,'这个是什么意思？',prior='dead, died, exhausted, flat')
    assert importlib.util.find_spec('app.gap_learning.recording')
    from app.gap_learning.evidence import validate_evidence
    raw=item(a,u)['learning']
    raw['intent']='unknown'
    assert validate_evidence(db,raw) is None
    raw['intent']='difficulty';raw['quote']='另一个人说的话'
    assert validate_evidence(db,raw) is None


def test_enroll_after_previous_batch(db):
    a,u=source(db,'还有别的表达吗？')
    assert apply(db,a,u,intent='exploration')==[]
    a2,u2=source(db,'刚才那个我想记住',prior='Earlier we discussed die for a battery.',cid=u.conversation_id)
    assert len(apply(db,a2,u2,intent='enroll'))==1


@pytest.mark.parametrize('text', ['为什么电池在天冷时掉电快？','这场展会明天几点开始？'])
def test_fact_question_not_inferred_as_translation_request(db,text):
    a,u=source(db,text)
    assert apply(db,a,u,intent='difficulty')==[]


def test_self_contained_expression_request_does_not_need_english_answer_in_source(db):
    from app.gap_learning.evidence import validate_evidence
    a,u=source(db,'昨天讲过，但我想不起来电动车没电怎么说了。')
    raw=item(a,u)['learning'];raw['context_ids']=[];raw['target']='run out of battery'
    assert validate_evidence(db,raw) is not None
