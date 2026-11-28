"""重做后的对话上下文：只有人设 + 关于我（我写的）+ 这个对话的全部原话，按时间一条条放。"""
import base64
import json

from test_flow import client, new_conv
from app import chat_context, memory, omni_output as omni
from app.db import SessionLocal
from app.models import Conversation, Message


def _conv_with(rows, summary_upto=None):
    cid = new_conv()
    with SessionLocal() as db:
        for role, text in rows:
            db.add(Message(conversation_id=cid, role=role, text=text))
        db.flush()
        conv = db.get(Conversation, cid)
        if summary_upto is not None:
            conv.summary, conv.summary_upto = "旧摘要不应再出现", conv.messages[summary_upto].id
        db.commit()
    return cid


def test_instructions_hold_only_rules_persona_and_user_written_profile():
    with SessionLocal() as db:
        memory.save(db, "profile_user", "目标是明年出国交流")
        memory.save(db, "profile_ai", "最近在学 intrinsic", source="ai")
        db.commit()
        text = chat_context.system_prompt(db)
        assert "目标是明年出国交流" in text and "intrinsic" not in text
        assert "默认短答" in text and "考考我" not in text and "确认结束" not in text
        assert "这是一通语音通话" in chat_context.system_prompt(db, call=True)
        memory.save(db, "profile_user", ""); memory.save(db, "profile_ai", "", source="ai"); db.commit()


def test_saved_copy_of_old_default_persona_reads_as_new_default():
    with SessionLocal() as db:
        memory.save(db, "agent", (memory.Path(memory.__file__).with_name("agent_default_v1.md")).read_text(encoding="utf-8"))
        db.commit()
        assert memory.get(db, "agent") == memory.DEFAULT_AGENT
        memory.save(db, "agent", "我自己写的人设"); db.commit()
        assert memory.get(db, "agent") == "我自己写的人设"
        memory.save(db, "agent", memory.DEFAULT_AGENT); db.commit()


def test_all_messages_in_order_no_summary_even_after_old_compaction():
    cid = _conv_with([("user", "serendipity 是什么意思"), ("assistant", "意外发现美好事物的运气。"),
                      ("user", "quaint 呢"), ("assistant", "古雅别致。"), ("user", "举个例子")], summary_upto=1)
    with SessionLocal() as db:
        ctx = chat_context.for_message(db, db.get(Conversation, cid))
        assert [i["text"] for i in ctx.items] == ["serendipity 是什么意思", "意外发现美好事物的运气。", "quaint 呢", "古雅别致。"]
        assert ctx.latest == "举个例子" and "旧摘要" not in ctx.instructions and "以下 JSON 是此前的对话记录" not in ctx.instructions
        call = chat_context.for_call(db, db.get(Conversation, cid))
        assert len(call.items) == 5 and call.items[-1]["text"] == "举个例子"
        ids = [i["id"] for i in call.items]
        later = chat_context.items_after(db.get(Conversation, cid), ids[1], skip={ids[3]})
        assert [i["text"] for i in later] == ["quaint 呢", "举个例子"]


def test_history_goes_to_realtime_as_message_items(monkeypatch):
    monkeypatch.setattr(omni.config, 'REALTIME_API_URL', 'wss://test.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime')
    monkeypatch.setattr(omni.config, 'REALTIME_MODEL', 'test')
    sent = []
    class Socket:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def send(self, data): sent.append(json.loads(data))
        def recv(self, **kwargs): return json.dumps(next(events))
    events = iter([{'type': 'session.created'}, {'type': 'session.updated'},
                   {'type': 'response.audio_transcript.delta', 'delta': 'Hi.'},
                   {'type': 'response.audio.delta', 'delta': base64.b64encode(bytes(100)).decode()},
                   {'type': 'response.done', 'response': {'status': 'completed'}}])
    monkeypatch.setattr(omni, 'connect', lambda *a, **kw: Socket())
    ctx = chat_context.Context("规则", [{"role": "user", "text": "早先的问题"}, {"role": "assistant", "text": "早先的回答"}], "现在的问题")
    assert [k for k, _ in omni.stream_context(ctx)] == ['text', 'pcm', 'complete']
    assert sent[0]['session']['instructions'] == "规则"
    items = [(e['item']['role'], e['item']['content'][0]['type'], e['item']['content'][0]['text']) for e in sent if e['type'] == 'conversation.item.create']
    assert items == [("user", "input_text", "早先的问题"), ("assistant", "text", "早先的回答"), ("user", "input_text", "现在的问题")]


def test_realtime_failure_falls_back_to_text_answer(monkeypatch):
    monkeypatch.setenv('VOICE_UNIFIED_OUTPUT', 'on')
    def broken(ctx):
        raise omni.OutputError('native_output_failed')
        yield
    monkeypatch.setattr(omni, 'stream_context', broken)
    cid = new_conv()
    response = client.post(f'/api/conversations/{cid}/messages/stream', data={'text': 'cold 什么意思', 'voice': 'true'})
    assert response.status_code == 200 and '"type": "error"' not in response.text
    with SessionLocal() as db:
        answer = db.query(Message).filter_by(conversation_id=cid, role='assistant').one()
        assert answer.text and answer.audio_path is None


def test_typing_outside_a_call_uses_the_text_model(monkeypatch):
    monkeypatch.setenv('VOICE_UNIFIED_OUTPUT', 'on')
    def must_not_run(ctx):
        raise AssertionError('不在通话时打字不应调用实时模型')
        yield
    monkeypatch.setattr(omni, 'stream_context', must_not_run)
    cid = new_conv()
    response = client.post(f'/api/conversations/{cid}/messages/stream', data={'text': 'quaint 什么意思'})
    assert response.status_code == 200 and 'native_audio' not in response.text and '"type": "error"' not in response.text
    with SessionLocal() as db:
        answer = db.query(Message).filter_by(conversation_id=cid, role='assistant').one()
        assert answer.text and answer.audio_path is None
