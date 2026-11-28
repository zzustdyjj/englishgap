"""Upload behavior from 9682e8e, retained for accounts outside the rollout.

These intentionally preserve the old validation/cleanup behavior until a full
release is authorized. Never call them to bypass authenticated cohort selection.
"""
import uuid
from fastapi import HTTPException
from . import config

TYPES = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif"}
MAX_BYTES = 10 * 1024 * 1024


def save_image(image, prefix=''):
    ext = TYPES.get(image.content_type or '')
    if ext is None:
        raise HTTPException(400, '只支持 PNG / JPEG / WebP / GIF 图片')
    data = image.file.read()
    from .uploads import decodable
    if not decodable(data):
        raise HTTPException(400, '这张图片打不开（可能是 HEIC 等格式），请换成截图或 JPG 再发')
    name = f'{prefix}{uuid.uuid4().hex}{ext}'
    (config.UPLOAD_DIR / name).write_bytes(data)
    return name


def save_images(images, limit, prefix=''):
    if not prefix:
        files = [i for i in images if i is not None and i.filename]
        if len(files) > limit:
            raise HTTPException(400, f'一次最多 {limit} 张截图')
        return [save_image(image) for image in files]
    # Image-material validation already checks the number at the route boundary.
    paths = []
    for img in images:
        ext = TYPES.get(img.content_type or '')
        data = img.file.read(MAX_BYTES + 1)
        from .uploads import decodable
        if ext is None or len(data) > MAX_BYTES or not decodable(data):
            for name in paths:
                (config.UPLOAD_DIR / name).unlink(missing_ok=True)
            raise HTTPException(400, '只支持 10MB 以内的 PNG / JPEG / WebP / GIF 图片')
        name = f'{prefix}{uuid.uuid4().hex}{ext}'
        (config.UPLOAD_DIR / name).write_bytes(data)
        paths.append(name)
    return paths


def save_audio_chunks(chunks, max_bytes):
    paths = []
    for chunk in chunks:
        data = chunk.file.read(max_bytes + 1)
        if not data.startswith(b'RIFF') or len(data) > max_bytes:
            raise HTTPException(400, '音频分段格式不对')
        name = f'mat-{uuid.uuid4().hex}.wav'
        (config.UPLOAD_DIR / name).write_bytes(data)
        paths.append(name)
    return paths
