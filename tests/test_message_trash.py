from datetime import datetime, timedelta

from test_flow import client, new_conv, ask
from app import config, extract, memory, tenant
from app.db import SessionLocal, init_db
from app.models import Conversation, Message


def test_single_message_trash_and_restore_original_position():
    cid = new_conv()
    pair = ask(cid, '这是一条误输入').json()
    uid, aid = pair['user']['id'], pair['assistant']['id']
    with SessionLocal() as db:
        conv = db.get(Conversation, cid)
        conv.summary, conv.summary_upto = '含误输入的摘要', aid
        db.commit()
    response = client.post(f'/api/messages/{uid}/trash')
    assert response.status_code == 200
    assert [m['id'] for m in client.get(f'/api/conversations/{cid}').json()['messages']] == [aid]
    entries = client.get('/api/trash').json()['messages']
    saved = next(m for m in entries if m['id'] == uid)
    assert datetime.fromisoformat(saved['expires_at']) - datetime.fromisoformat(saved['deleted_at']) == timedelta(days=7)
    assert client.post(f'/api/messages/{uid}/trash').json()['deleted_at'] == saved['deleted_at']
    with SessionLocal() as db:
        conv = db.get(Conversation, cid)
        assert conv.summary is None
        assert uid not in [m.id for m in memory.visible_messages(conv)]
        assert uid not in [m.id for m in extract._unrecorded(conv)]
    assert client.post(f'/api/trash/{uid}/restore').status_code == 200
    assert client.post(f'/api/trash/{uid}/restore').status_code == 404
    assert [m['id'] for m in client.get(f'/api/conversations/{cid}').json()['messages']] == [uid, aid]


def test_expiry_boundary_and_shared_attachments():
    from app import trash
    now = datetime.now()
    cid = new_conv()
    config.UPLOAD_DIR.joinpath('trash-only.wav').write_bytes(b'private')
    config.UPLOAD_DIR.joinpath('trash-shared.wav').write_bytes(b'shared')
    with SessionLocal() as db:
        a = Message(conversation_id=cid, role='user', text='expired', audio_path='trash-only.wav', deleted_at=now-timedelta(days=7))
        b = Message(conversation_id=cid, role='user', text='still restorable', deleted_at=now-timedelta(days=7)+timedelta(seconds=1))
        c = Message(conversation_id=cid, role='assistant', text='shared old', audio_path='trash-shared.wav', deleted_at=now-timedelta(days=8))
        d = Message(conversation_id=cid, role='assistant', text='shared live', audio_path='trash-shared.wav')
        db.add_all([a,b,c,d]); db.commit()
        ids = [m.id for m in [a,b,c,d]]
        assert trash.purge_expired(db, now) == 2
    with SessionLocal() as db:
        assert db.get(Message, ids[0]) is None and db.get(Message, ids[2]) is None
        assert db.get(Message, ids[1]) is not None
    assert not config.UPLOAD_DIR.joinpath('trash-only.wav').exists()
    assert config.UPLOAD_DIR.joinpath('trash-shared.wav').exists()
    assert client.post(f'/api/trash/{ids[0]}/restore').status_code == 404


def test_all_trashed_conversation_survives_empty_cleanup():
    from app import manage
    cid = new_conv()
    pair = ask(cid, '保留恢复位置').json()
    for m in pair.values():
        if isinstance(m, dict) and m.get('role') in ('user', 'assistant'):
            assert client.post(f"/api/messages/{m['id']}/trash").status_code == 200
    with SessionLocal() as db:
        db.get(Conversation, cid).created_at = datetime.now()-timedelta(days=3)
        db.commit(); manage.remove_empty_conversations(db)
        assert db.get(Conversation, cid) is not None


def test_trash_is_account_scoped():
    for identity, text in [('a'*32, 'only-a'), ('b'*32, 'only-b')]:
        with tenant.scope(identity):
            init_db()
            cid = new_conv()
            uid = ask(cid, text).json()['user']['id']
            if identity.startswith('a'):
                assert client.post(f'/api/messages/{uid}/trash').status_code == 200
            else:
                assert client.get('/api/trash').json()['messages'] == []
                assert client.post(f'/api/trash/{uid}/restore').status_code == 404


def test_existing_schema_upgrade_keeps_messages(tmp_path):
    import sqlite3
    from app import db as database
    original = config.STORAGE_ROOT
    config.STORAGE_ROOT = tmp_path
    try:
        connection = sqlite3.connect(tmp_path/'app.db')
        connection.execute('CREATE TABLE messages (id INTEGER PRIMARY KEY, text TEXT)')
        connection.execute("INSERT INTO messages VALUES (1, 'keep-me')")
        connection.commit(); connection.close()
        init_db()
        with database.get_engine().connect() as conn:
            row = conn.exec_driver_sql('SELECT text, deleted_at FROM messages WHERE id=1').one()
            assert tuple(row) == ('keep-me', None)
    finally:
        config.STORAGE_ROOT = original


def test_manual_record_blocks_trash_until_finished(monkeypatch):
    from app import llm
    cid = new_conv()
    uid = ask(cid, 'Normal University 的 normal 什么意思').json()['user']['id']
    complete = llm.complete
    statuses = []
    def while_recording(*args, **kwargs):
        statuses.append(client.post(f'/api/messages/{uid}/trash').status_code)
        return complete(*args, **kwargs)
    monkeypatch.setattr(llm, 'complete', while_recording)
    assert client.post(f'/api/conversations/{cid}/record').status_code == 200
    assert statuses and all(code == 409 for code in statuses)
    assert client.post(f'/api/messages/{uid}/trash').status_code == 200
