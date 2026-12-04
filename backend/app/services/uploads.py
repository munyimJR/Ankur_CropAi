"""Shared, defensive handling of user-supplied images."""
import io
from dataclasses import dataclass
from typing import Optional

from fastapi import HTTPException, status
from PIL import Image

from app.config import settings

# Guard against decompression bombs before Pillow decodes anything.
Image.MAX_IMAGE_PIXELS = settings.MAX_IMAGE_PIXELS

_FORMAT_EXT = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}


@dataclass(frozen=True)
class ValidatedImage:
    data: bytes
    ext: str
    format: str
    width: int
    height: int


def validate_image_bytes(data: bytes, content_type: Optional[str]) -> ValidatedImage:
    """Validate type, size and integrity. The saved extension comes from the decoded
    format, never from the client-supplied filename."""
    if content_type not in settings.ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported image type '{content_type}'. Must be JPEG, PNG, or WebP.",
        )
    if len(data) == 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty")
    if len(data) > settings.MAX_IMAGE_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {settings.MAX_IMAGE_SIZE_BYTES // (1024 * 1024)} MB",
        )
    try:
        with Image.open(io.BytesIO(data)) as probe:
            fmt = probe.format or ""
            probe.verify()
        with Image.open(io.BytesIO(data)) as img:
            width, height = img.size
            img.load()
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Corrupted, oversized or invalid image file",
        )
    if fmt not in _FORMAT_EXT:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Image content must be JPEG, PNG, or WebP.",
        )
    return ValidatedImage(data=data, ext=_FORMAT_EXT[fmt], format=fmt, width=width, height=height)
