"""图片上传的校验与文件生命周期；始终使用当前账户的目录。"""
import uuid
from contextlib import contextmanager

from fastapi import HTTPException, UploadFile

from . import config, maintenance_rollout, legacy_uploads

ALLOWED_IMAGE_TYPES = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif"}
MAX_IMAGE_BYTES = 10 * 1024 * 1024


def save_image(image: UploadFile, prefix: str = '') -> str:
    ext = ALLOWED_IMAGE_TYPES.get(image.content_type or "")
    if ext is None:
        raise HTTPException(400, "只支持 PNG / JPEG / WebP / GIF 图片")
    data = image.file.read(MAX_IMAGE_BYTES + 1)
    if not data:
        raise HTTPException(400, "图片内容为空")
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(400, "图片太大，每张最多 10 MB")
    if not decodable(data):
        raise HTTPException(400, "这张图片打不开（可能是 HEIC 等格式），请换成截图或 JPG 再发")
    name = f"{prefix}{uuid.uuid4().hex}{ext}"
    path = config.UPLOAD_DIR / name
    try:
        path.write_bytes(data)
    except OSError:
        path.unlink(missing_ok=True)
        raise
    return name


def decodable(data: bytes) -> bool:
    import io
    from PIL import Image
    try:
        with Image.open(io.BytesIO(data)):  # 认得出格式就行（HEIC 等认不出的会在这里失败）
            pass
        return True
    except Exception:
        return False


def save_images(images: list[UploadFile | None], limit: int, prefix: str = '') -> list[str]:
    if not maintenance_rollout.enabled():
        return legacy_uploads.save_images(images, limit, prefix)
    files = [image for image in images if image is not None and image.filename]
    if len(files) > limit:
        raise HTTPException(400, f"一次最多 {limit} 张截图")
    paths = []
    try:
        for image in files:
            paths.append(save_image(image, prefix))
        return paths
    except Exception:
        # 批量请求要么全成功，要么一张都不留，避免后一个无效文件留下前面的孤儿。
        for name in paths:
            (config.UPLOAD_DIR / name).unlink(missing_ok=True)
        raise


def save_audio_chunks(chunks: list[UploadFile], max_bytes: int) -> list[str]:
    if not maintenance_rollout.enabled():
        return legacy_uploads.save_audio_chunks(chunks, max_bytes)
    paths = []
    try:
        for chunk in chunks:
            data = chunk.file.read(max_bytes + 1)
            if not data.startswith(b'RIFF') or len(data) > max_bytes:
                raise HTTPException(400, '音频分段格式不对')
            name = f'mat-{uuid.uuid4().hex}.wav'
            paths.append(name)
            (config.UPLOAD_DIR / name).write_bytes(data)
        return paths
    except Exception:
        for name in paths:
            (config.UPLOAD_DIR / name).unlink(missing_ok=True)
        raise


@contextmanager
def temporary_image(image: UploadFile | None):
    if not maintenance_rollout.enabled():
        name = legacy_uploads.save_image(image) if image is not None and image.filename else None
        yield config.UPLOAD_DIR / name if name else None
        return
    name = save_image(image) if image is not None and image.filename else None
    try:
        yield config.UPLOAD_DIR / name if name else None
    finally:
        if name:
            (config.UPLOAD_DIR / name).unlink(missing_ok=True)
