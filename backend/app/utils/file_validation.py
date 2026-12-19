import hashlib
import re
from pathlib import Path

from fastapi import HTTPException, UploadFile, status

from app.core.config import get_settings
from app.core.constants import ALLOWED_UPLOAD_TYPES

settings = get_settings()

# Magic bytes checks prevent disguised executables renamed to .png or .pdf
_MAGIC_BYTES: dict[str, list[bytes]] = {
    "image/jpeg": [b"\xff\xd8\xff"],
    "image/png": [b"\x89PNG\r\n\x1a\n"],
    "image/webp": [b"RIFF"],
    "application/pdf": [b"%PDF-"],
}


def sanitize_display_filename(original_name: str, expected_ext: str) -> str:
    stem = Path(original_name or "attachment").stem
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "_", stem).strip("._-")[:60]
    if not cleaned:
        cleaned = "attachment"
    return f"{cleaned}{expected_ext}"


async def validate_and_read_upload(upload: UploadFile) -> tuple[bytes, str, str, str]:
    """
    Validates MIME type, extension, magic bytes, and size limit.
    Returns (content_bytes, content_type, safe_display_name, sha256_hex).
    """
    content_type = (upload.content_type or "").lower().split(";")[0].strip()
    if content_type not in ALLOWED_UPLOAD_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file type. Allowed formats: JPEG, PNG, WebP images and PDF documents.",
        )

    expected_ext = ALLOWED_UPLOAD_TYPES[content_type]
    data = await upload.read(settings.max_upload_bytes + 1)
    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds the maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB} MB.",
        )

    # Magic bytes validation
    signatures = _MAGIC_BYTES.get(content_type, [])
    if signatures and not any(data.startswith(sig) for sig in signatures):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File content does not match the declared file type.",
        )
    if content_type == "image/webp" and (len(data) < 12 or data[8:12] != b"WEBP"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid WebP image file.",
        )

    sha256_hex = hashlib.sha256(data).hexdigest()
    # Notice: safe_display_name strips paths and unsafe characters, and storage key is a pure UUID.
    safe_name = sanitize_display_filename(upload.filename or "evidence", expected_ext)
    return data, content_type, safe_name, sha256_hex
