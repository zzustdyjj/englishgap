from test_flow import client
from test_intent_bridge import bridge,Judge
from app.realtime_voice import teaching_tools_enabled


def test_tools_off_keeps_intent_and_natural_response(monkeypatch):
    monkeypatch.setenv('VOICE_TEACHING_TOOLS','off')
    assert not teaching_tools_enabled()
    b=bridge(Judge('reply'))
    assert b.turn_tools()==[]
    prompt=b.prepare()
    assert '当前仅自然对话' in prompt
    assert '程序已判断本轮可回应' in prompt
    assert '## 可执行操作' not in prompt
