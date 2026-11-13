"""Ordered speech actions recovered during consolidation; developer cohort only."""
import queue
import threading
from . import config, llm, markers, tts, voice

def _spoken_reply(history: list[dict], out: queue.Queue, stop: threading.Event | None = None, deltas=None, on_sentence=None) -> bool:
    """生成回复并按句切开、逐句流式合成。往 out 里放 sentence / pcm / audio_fail / reply_done / tts_done / error。
    stop 被设置后不再生成、不再合成（比如发现用户其实没说话）。返回是否在服务器上合成语音（否则前端用设备自带的朗读）。"""
    from .main import _pool, _tts_pool
    stop = stop or threading.Event()
    use_tts = tts.enabled()
    to_speak: queue.Queue = queue.Queue()  # 待合成的句子

    def run_reply():
        parts, buf, count, extra = [], "", 0, False

        def emit_text(s):
            nonlocal count, extra
            s = s.strip()
            if not extra and (m := markers.EXTRA.search(s)):
                head, s, extra = s[:m.start()].strip(), s[m.start():].strip(), True
                if head:
                    out.put(("sentence", count, head))
                    to_speak.put((count, head))
                    count += 1
            if not s:
                return
            if extra:
                out.put(("extra", s))
                return
            out.put(("sentence", count, s))
            to_speak.put((count, s))
            count += 1

        def emit(found):
            for s in found:
                start = 0
                for match in markers.PATTERN.finditer(s):
                    emit_text(s[start:match.start()])
                    mk = markers.parse(match.group())[0]
                    # 播放动作排进合成流水线，前端才能按“引导语 → 原声 → 后续说明”播放。
                    # 界面标记仍立即发出；无服务端 TTS 时 sentence 和 marker 本来就在同一条队列。
                    if use_tts and mk["kind"] in ("play", "clip", "resume", "close_listen"):
                        to_speak.put({**mk, "ordered": True})
                    else:
                        out.put(("marker", mk))
                    start = match.end()
                emit_text(s[start:])

        try:
            for delta in (deltas if deltas is not None else llm.stream(history, config.VOICE_MODEL)):
                if stop.is_set():
                    break
                parts.append(delta)
                found, buf = voice.split_sentences(buf + delta)
                emit(found)
            emit(voice.split_sentences(buf, final=True)[0])
            out.put(("reply_done", "".join(parts).strip()))
        except llm.LLMError as e:
            out.put(("error", str(e)))
        finally:
            to_speak.put(None)

    def run_tts():
        pcm = bytearray()
        failed = False
        while (item := to_speak.get()) is not None:
            if stop.is_set():
                continue
            if isinstance(item, dict):
                out.put(("marker", item))
                continue
            index, sentence = item
            sentence_pcm = bytearray()
            try:
                received = False
                for chunk in tts.stream_pcm(sentence):
                    received = received or bool(chunk)
                    if stop.is_set():
                        break
                    pcm.extend(chunk)
                    sentence_pcm.extend(chunk)
                    out.put(("pcm", index, chunk))
                if not received and not stop.is_set() and tts.speakable(sentence):
                    raise tts.TTSError("语音合成没有返回声音")
            except Exception as exc:
                # 只记索引和异常类别，不把用户句子或供应商响应中的秘密写进日志。
                import logging
                logging.getLogger(__name__).warning("TTS sentence failed: index=%d type=%s", index, type(exc).__name__)
                failed = True
                out.put(("audio_fail", index, sentence))
                continue
            if on_sentence and sentence_pcm and not stop.is_set():
                try:
                    on_sentence(index, sentence, bytes(sentence_pcm))
                except Exception:
                    # Persisting source/audio evidence is part of committing this
                    # sentence. Do not continue speaking after that commit fails.
                    failed = True
                    stop.set()
                    out.put(("error", "语音保存失败，请重试"))
        # 残缺音频不能保存成“完整回复”，否则之后点重播还是缺句。
        out.put(("tts_done", b"" if failed else bytes(pcm)))

    _pool.submit(run_reply)
    if use_tts:
        _tts_pool.submit(run_tts)
    return use_tts
