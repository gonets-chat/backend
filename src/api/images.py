"""Reads an uploaded picture: its size and its real type, from its first bytes."""

from fastapi import UploadFile

from exc import AttachmentTooLargeError, InvalidAttachmentError, TooManyImagesError

AVATAR_LIMIT = 3 * 1024 * 1024
# A post's pictures, all together: nginx lets 11 MB through, the form takes a little.
POST_IMAGES_LIMIT = 10 * 1024 * 1024
POST_IMAGES_MAX = 10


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


async def read_post_images(files: list[UploadFile]) -> list[tuple[str, bytes]]:
    """Up to 10 pictures, 10 MB in all: 422 for more, 413 past it, 415 for others."""
    if len(files) > POST_IMAGES_MAX:
        raise TooManyImagesError
    images: list[tuple[str, bytes]] = []
    left = POST_IMAGES_LIMIT
    for file in files:
        content = await file.read(left + 1)
        if len(content) > left:
            raise AttachmentTooLargeError
        left -= len(content)
        images.append((image_type(content), content))
    return images
