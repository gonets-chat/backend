# ruff: noqa: S101
"""Posts with pictures: limits on count, size and type; text or pictures at least."""

from datetime import UTC, datetime
from io import BytesIO
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import UploadFile

from api.images import POST_IMAGES_LIMIT, read_post_images
from exc import (
    AttachmentTooLargeError,
    EmptyPostError,
    InvalidAttachmentError,
    PostNotFoundError,
    TooManyImagesError,
)
from infrastructure.models import Post, User
from infrastructure.repositories.post import PostRepository
from infrastructure.repositories.user import UserRepository
from logic.services.feed import FeedService

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32
JPEG = b"\xff\xd8\xff" + b"0" * 32


def upload(data: bytes, name: str = "photo.png") -> UploadFile:
    return UploadFile(BytesIO(data), filename=name)


@pytest.mark.asyncio
async def test_pictures_keep_their_order_and_type() -> None:
    images = await read_post_images([upload(PNG), upload(JPEG, "b.jpg")])

    assert [kind for kind, _ in images] == ["image/png", "image/jpeg"]


@pytest.mark.asyncio
async def test_more_than_ten_is_refused() -> None:
    with pytest.raises(TooManyImagesError):
        await read_post_images([upload(PNG) for _ in range(11)])


@pytest.mark.asyncio
async def test_the_size_counts_for_all_pictures_together() -> None:
    half = PNG + b"0" * (POST_IMAGES_LIMIT // 2)
    with pytest.raises(AttachmentTooLargeError):
        await read_post_images([upload(half), upload(half)])


@pytest.mark.asyncio
async def test_only_pictures_are_taken() -> None:
    with pytest.raises(InvalidAttachmentError):
        await read_post_images([upload(b"%PDF-1.4 not a picture", "a.pdf")])


def feed_service() -> tuple[FeedService, AsyncMock, User]:
    viewer = User(
        id=uuid4(),
        username="writer",
        first_name="Анна",
        second_name="Тест",
        email="writer@example.com",
    )
    users = AsyncMock(spec=UserRepository)
    users.get_by_id.return_value = viewer
    posts = AsyncMock(spec=PostRepository)
    return FeedService(posts, users), posts, viewer


@pytest.mark.asyncio
async def test_a_post_needs_text_or_a_picture() -> None:
    service, posts, viewer = feed_service()

    with pytest.raises(EmptyPostError):
        await service.publish(viewer.id, "   ")
    posts.create.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_picture_alone_makes_a_post_with_its_links() -> None:
    service, posts, viewer = feed_service()
    post = Post(
        id=uuid4(), author_id=viewer.id, content="", created_at=datetime.now(UTC)
    )
    posts.create.return_value = post
    posts.images.return_value = {post.id: [f"/posts/{post.id}/media/1"]}

    created = await service.publish(viewer.id, "", images=[("image/png", PNG)])

    assert posts.create.await_args.kwargs["images"] == [("image/png", PNG)]
    assert created.images == [f"/posts/{post.id}/media/1"]


@pytest.mark.asyncio
async def test_a_hidden_or_wrong_picture_is_not_found() -> None:
    service, posts, _ = feed_service()
    posts.media_file.return_value = None

    with pytest.raises(PostNotFoundError):
        await service.media(uuid4(), uuid4())
