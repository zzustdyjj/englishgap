"""重构中的用户行为回归；复用 mock 流程环境，不接触本机或服务器数据。"""
import json
from datetime import datetime, timedelta

import pytest

from test_flow import client, new_conv, ask, PNG, WAV
from app import config, llm, schedule, tts, voice
from app.db import SessionLocal
from app.models import Gap, ReviewAttempt


def test_invalid_second_image_leaves_no_orphans():
    cid = new_conv()
    before = set(config.UPLOAD_DIR.iterdir())
    response = client.post(f'/api/conversations/{cid}/messages/stream', data={'text':'问图'}, files=[
        ('images', ('ok.png', PNG, 'image/png')), ('images', ('bad.txt', b'bad', 'text/plain'))])
    assert response.status_code == 400
    assert set(config.UPLOAD_DIR.iterdir()) == before


def test_invalid_second_audio_chunk_leaves_no_orphans():
    before = set(config.UPLOAD_DIR.iterdir())
    response = client.post('/api/materials/audio', data={'title':'测试音频'}, files=[
        ('chunks', ('ok.wav', WAV, 'audio/wav')), ('chunks', ('bad.wav', b'bad', 'audio/wav'))])
    assert response.status_code == 400
    assert set(config.UPLOAD_DIR.iterdir()) == before


@pytest.mark.parametrize('content', [b'', b'x' * (10 * 1024 * 1024 + 1)], ids=['empty', 'oversized'])
def test_template_image_rejects_empty_or_oversized_content(content):
    before = set(config.UPLOAD_DIR.iterdir())
    response = client.post('/api/templates/import', files={'image':('sample.png', content, 'image/png')})
    assert response.status_code == 400
    assert set(config.UPLOAD_DIR.iterdir()) == before


def test_frontend_build_detects_nested_code_and_renames(tmp_path):
    from app.assets import frontend_build
    folder = tmp_path / 'core'
    folder.mkdir()
    asset = folder / 'transport.js'
    asset.write_text('original', encoding='utf-8')
    old = frontend_build(tmp_path)
    asset.write_text('changed', encoding='utf-8')
    changed = frontend_build(tmp_path)
    assert changed != old
    asset.rename(folder / 'renamed.js')
    assert frontend_build(tmp_path) != changed


@pytest.mark.parametrize('failed', [False, True])
def test_template_example_is_temporary_even_on_model_failure(monkeypatch, failed):
    if failed:
        def fail(*args, **kwargs):
            raise llm.LLMError('mock failure')
        monkeypatch.setattr(llm, 'complete', fail)
    before = set(config.UPLOAD_DIR.iterdir())
    response = client.post('/api/templates/import', files={'image':('sample.png', PNG, 'image/png')})
    assert response.status_code == (502 if failed else 200)
    assert set(config.UPLOAD_DIR.iterdir()) == before


def test_dispute_recalculates_from_original_review_time():
    cid = new_conv()
    ask(cid, 'Normal University 里的 normal 是什么意思？')
    gid = client.post(f'/api/conversations/{cid}/record').json()['gaps'][0]['gap_id']
    answer = client.post(f'/api/review/{gid}/answer', data={'text':'normal means ordinary'}).json()
    aid = answer['attempt']['id']
    original = datetime.now() - timedelta(days=3)
    with SessionLocal() as db:
        attempt = db.get(ReviewAttempt, aid)
        attempt.created_at = original
        db.commit()
    response = client.post(f'/api/review/attempts/{aid}/dispute', json={'verdict':'fail'})
    assert response.status_code == 200
    with SessionLocal() as db:
        gap = db.get(Gap, gid)
        assert gap.last_reviewed_at == original
        assert abs((gap.due_at - original).total_seconds() - gap.stability * 86400) < 1


def test_empty_tts_stream_is_failure_not_success(monkeypatch):
    monkeypatch.setattr(tts, 'enabled', lambda: True)
    monkeypatch.setattr(tts, 'stream_long', lambda text: iter(()))
    response = client.post('/api/tts/stream', json={'text':'empty stream regression'})
    events=[json.loads(line[6:]) for line in response.text.splitlines() if line.startswith('data: ')]
    assert [e['type'] for e in events] == ['error']


def test_wav_cache_is_only_replaced_after_complete_write(monkeypatch):
    path = config.UPLOAD_DIR / 'atomic-regression.wav'
    path.write_bytes(b'old-complete-cache')
    real_open = voice.wave.open
    def broken(file, mode):
        writer = real_open(file, mode)
        def fail(data):
            assert path.read_bytes() == b'old-complete-cache'
            raise OSError('simulated interrupted write')
        writer.writeframes = fail
        return writer
    before = set(config.UPLOAD_DIR.iterdir())
    monkeypatch.setattr(voice.wave, 'open', broken)
    with pytest.raises(OSError):
        voice.write_wav(b'\0\0', 24000, path.name)
    assert path.read_bytes() == b'old-complete-cache'
    assert set(config.UPLOAD_DIR.iterdir()) == before
    path.unlink()


def test_sentence_evidence_failure_stops_reply_instead_of_skipping_it(monkeypatch):
    import queue
    import threading
    from app import main
    monkeypatch.setattr(tts, 'enabled', lambda: True)
    monkeypatch.setattr(tts, 'stream_pcm', lambda text: iter([b'\x01\x00']))
    events = queue.Queue()
    stop = threading.Event()
    def fail_save(*args):
        raise OSError('simulated evidence write failure')
    main._spoken_reply([], events, stop, iter(['First sentence. Second sentence.']), fail_save)
    received = []
    while not received or received[-1][0] != 'tts_done':
        received.append(events.get(timeout=3))
    assert stop.is_set()
    assert any(e[0] == 'error' for e in received)
    assert not any(e[0] == 'pcm' and e[1] == 1 for e in received)
