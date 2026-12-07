"""Reads an uploaded picture: its size and its real type, from its first bytes."""

from fastapi import UploadFile

from exc import AttachmentTooLargeError, InvalidAttachmentError

AVATAR_LIMIT = 3 * 1024 * 1024


def image_type(content: bytes) -> str:
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return "image/webp"
    raise InvalidAttachmentError


async def read_avatar(file: UploadFile) -> tuple[str, bytes]:
    """Type and bytes; 413 past 3 MB, 415 for anything but JPEG, PNG or WebP."""
    content = await file.read(AVATAR_LIMIT + 1)
    if len(content) > AVATAR_LIMIT:
        raise AttachmentTooLargeError
    return image_type(content), content
