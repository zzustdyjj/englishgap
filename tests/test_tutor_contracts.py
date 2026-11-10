from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from test_flow import client  # initialize isolated app storage
from app.db import Base
from app.models import Conversation


def test_flags_default_off_and_tenant_isolated():
    from app.tutor.features import feature_enabled, set_feature
    engines = [create_engine('sqlite://') for _ in range(2)]
    for engine in engines:
        Base.metadata.create_all(engine)
    with Session(engines[0]) as a, Session(engines[1]) as b:
        conv = Conversation(title='keep me')
        a.add(conv)
        a.commit()
        assert not feature_enabled(a, 'teaching_policy')
        set_feature(a, 'teaching_policy', True)
        a.commit()
        assert feature_enabled(a, 'teaching_policy')
        assert not feature_enabled(b, 'teaching_policy')
        assert a.get(Conversation, conv.id).title == 'keep me'
        with pytest.raises(ValueError):
            set_feature(a, 'graph', True)


def test_context_rejects_invalid_scope():
    from app.tutor.contracts import RequestContext
    ctx = RequestContext(turn_id='turn', user_text='今天简单点', source_message_id=None,
                         conversation_id=1, call_id=None, device_id='phone',
                         study_id=None, now=datetime.now(timezone.utc), timezone='Asia/Shanghai')
    with pytest.raises(ValueError):
        ctx.scope_key('call')
    assert ctx.scope_key('turn') == 'turn'
    with pytest.raises(ValueError):
        ctx.scope_key('arbitrary')
