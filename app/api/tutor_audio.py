from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from fastapi.responses import Response
import io
import wave
from ..db import get_db
from .. import config
from ..tutor.audio import checked_sentence

router = APIRouter()


@router.get('/api/tutor/audio/{sentence_id}')
def sentence_audio(sentence_id: str, start_ms:int|None=None,end_ms:int|None=None, db=Depends(get_db)):
    try:
        row = checked_sentence(db, sentence_id)
    except ValueError:
        raise HTTPException(404, '录音不存在或已移入垃圾箱') from None
    path=config.UPLOAD_DIR/row.file_path
    if start_ms is not None or end_ms is not None:
        if start_ms is None or end_ms is None or not 0<=start_ms<end_ms<=row.duration_ms:
            raise HTTPException(400,'录音片段范围不正确')
        with wave.open(str(path)) as wav:
            rate=wav.getframerate();wav.setpos(int(start_ms*rate/1000))
            pcm=wav.readframes(int((end_ms-start_ms)*rate/1000))
        buf=io.BytesIO()
        with wave.open(buf,'wb') as wav:
            wav.setparams((1,2,rate,0,'NONE','not compressed'));wav.writeframes(pcm)
        return Response(buf.getvalue(),media_type='audio/wav',headers={'Cache-Control':'no-store'})
    return FileResponse(path, media_type='audio/wav', headers={'Cache-Control': 'no-store'})
