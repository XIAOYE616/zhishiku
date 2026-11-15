"""Bound upload memory before decoding, persisting or calling a paid provider."""
from pathlib import PurePosixPath

from fastapi import HTTPException, UploadFile


def upload_basename(value: str | None) -> str:
    name = PurePosixPath((value or "").replace("\\", "/")).name
    if name in {"", ".", ".."} or len(name) > 255 or any(ord(c) < 32 for c in name):
        raise HTTPException(400, "文件名为空、过长或包含无效字符")
    return name


async def read_upload(file: UploadFile, limit: int, *, detail: str = "文件超过大小限制") -> bytes:
    try:
        # Read at most limit + 1; UploadFile may be backed by a much larger temp file.
        content = await file.read(limit + 1)
    finally:
        await file.close()
    if len(content) > limit:
        raise HTTPException(413, detail)
    if not content:
        raise HTTPException(400, "文件不能为空")
    return content
