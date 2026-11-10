import uuid
import pytest
from test_flow import new_conv
from app.db import SessionLocal
from app.models import Message
from app.tutor.contracts import RequestContext
from datetime import datetime, timezone


def context(db):
    cid=new_conv();msg=Message(conversation_id=cid,role='user',text='以后简单点，这句慢两遍')
    db.add(msg);db.flush()
    return RequestContext(uuid.uuid4().hex,msg.text,msg.id,cid,'call','phone',None,datetime.now(timezone.utc))


def test_bad_plan_has_no_partial_preference_side_effects():
    from app.tutor.planner import validate_plan
    from app.tutor.preferences import resolve_preferences
    with SessionLocal() as db:
        ctx=context(db)
        raw={'steps':[{'kind':'update_preference','scope':'persistent','values':{'vocabulary':'common'}},
                      {'kind':'replay','rate':0.7}], 'target':{'sentence_id':'not-owned'}}
        with pytest.raises(ValueError):validate_plan(db,raw,ctx)
        assert resolve_preferences(db,ctx).values == {}


@pytest.mark.parametrize('step',[
    {'kind':'download','url':'https://example.com'},
    {'kind':'replay','repeat':500},
    {'kind':'pause','seconds':-1},
    {'kind':'wait','text':'answer in advance'},
    {'kind':'update_preference','scope':'forever','values':{'vocabulary':'common'}},
])
def test_invalid_action_rejected_before_execution(step):
    from app.tutor.planner import validate_plan
    with SessionLocal() as db:
        with pytest.raises(ValueError):validate_plan(db,{'steps':[step]},context(db))


def test_no_chinese_and_no_preface_constraints():
    from app.tutor.planner import validate_plan
    with SessionLocal() as db:
        ctx=context(db)
        with pytest.raises(ValueError):validate_plan(db,{'constraints':{'no_chinese':True},
                    'steps':[{'kind':'redemonstrate','text':'当然可以，Hello'}]},ctx)
        with pytest.raises(ValueError):validate_plan(db,{'constraints':{'no_explanation':True},
                    'steps':[{'kind':'explain','text':'An explanation.'}]},ctx)


def test_clear_preference_fields_compiles_to_scoped_removal():
    from app.tutor.planner import validate_plan
    with SessionLocal() as db:
        result=validate_plan(db,{'steps':[{'kind':'update_preference','scope':'day','clear_fields':['speech_rate']}]},context(db))
        assert result.draft.steps[0].values=={'speech_rate':None}


def test_provider_double_encoded_array_still_validates_every_action():
    import json
    from app.tutor.planner import validate_plan
    steps=[{'kind':'update_preference','scope':'persistent','restore_previous':True,'clear_fields':['speech_rate']}]
    encoded=json.dumps('\n'+json.dumps(steps)+'\n')[1:-1]
    with SessionLocal() as db:
        ctx=context(db)
        result=validate_plan(db,{'steps':encoded},ctx)
        assert result.draft.steps[0].restore_previous
        with pytest.raises(ValueError):validate_plan(db,{'steps':json.dumps([{'kind':'delete_everything'}])},ctx)
