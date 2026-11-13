"""前端资源版本：递归纳入模块文件，部署后后台 App 能发现更新。"""
import hashlib
from pathlib import Path


def frontend_build(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob('*')):
        if path.is_file() and path.suffix in {'.js', '.css', '.html'}:
            digest.update(path.relative_to(root).as_posix().encode())
            digest.update(b'\0')
            digest.update(path.read_bytes())
            digest.update(b'\0')
    return digest.hexdigest()[:12]
