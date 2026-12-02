"""HTTP layer for comments."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.errors import responses
from app.core.pagination import Cursor, Limit, Page
from app.core.security import CurrentUser, OptionalUser
from app.modules.comments import service
from app.modules.comments.service import CommentIn, CommentOut

router = APIRouter(prefix="/api/v1", tags=["comments"])
Db = Annotated[AsyncSession, Depends(get_db)]


@router.get(
    "/videos/{video_id}/comments",
    summary="Top-level comments, newest first",
    description="404 if the caller cannot see the video (VIS-06). `replies_count` counts live "
    "replies; a deleted comment with replies is shown as «Комментарий удалён».",
    response_model=Page[CommentOut],
    responses=responses(404, 422),
)
async def list_comments(
    video_id: Annotated[uuid.UUID, Path()],
    user: OptionalUser,
    db: Db,
    cursor: Cursor = None,
    limit: Limit = 20,
) -> Page[CommentOut]:
    return await service.list_comments(db, user, video_id, cursor, limit)


@router.get(
    "/comments/{comment_id}/replies",
    summary="Replies to a comment, oldest first",
    response_model=Page[CommentOut],
    responses=responses(404, 422),
)
async def list_replies(
    comment_id: Annotated[uuid.UUID, Path()],
    user: OptionalUser,
    db: Db,
    cursor: Cursor = None,
    limit: Limit = 20,
) -> Page[CommentOut]:
    return await service.list_replies(db, user, comment_id, cursor, limit)


@router.post(
    "/videos/{video_id}/comments",
    status_code=status.HTTP_201_CREATED,
    summary="Post a comment or a reply",
    description="`parent_id` must be a live top-level comment of the same video (one level of "
    "replies). Plain text, 1–2000 characters.",
    response_model=CommentOut,
    responses=responses(401, 403, 404, 422),
)
async def add_comment(
    video_id: Annotated[uuid.UUID, Path()], data: CommentIn, user: CurrentUser, db: Db
) -> CommentOut:
    return await service.add_comment(db, user, video_id, data)


@router.delete(
    "/comments/{comment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a comment (author, video owner or moderator)",
    responses=responses(401, 403, 404),
)
async def delete_comment(
    comment_id: Annotated[uuid.UUID, Path()], user: CurrentUser, db: Db
) -> Response:
    await service.delete_comment(db, user, comment_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
