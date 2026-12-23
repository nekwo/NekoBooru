from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from ...core import get_db
from ...accounts import for_signed_in_user, get_current_user, rights_of
from ...models import Comment, Post, User
from ..written import with_authors
from .access import check_visible_post, require_changeable_post

router = APIRouter(prefix="/api", tags=["comments"])


class CreateCommentRequest(BaseModel):
    text: str


class UpdateCommentRequest(BaseModel):
    text: Optional[str] = None


async def _changeable_comment(db: AsyncSession, user: User, comment_id: int) -> Comment:
    may_change = (await rights_of(db, user)).posts
    result = await db.execute(
        select(Comment).join(Post, Post.id == Comment.post_id).where(Comment.id == comment_id, may_change)
    )
    comment = result.scalars().first()
    if not comment:
        raise HTTPException(status_code=404, detail="Comment not found")
    return comment


async def _as_seen_by(db: AsyncSession, user: User, comment: Comment) -> dict:
    return (await db.run_sync(with_authors, user, comment.post_id, [comment]))[0]


@router.get("/posts/{post_id}/comments")
async def list_comments(post_id: int, request: Request):
    """List all comments on a post."""

    def read(db: Session, user: User) -> list[dict]:
        check_visible_post(db, user, post_id)
        comments = db.scalars(select(Comment).where(Comment.post_id == post_id).order_by(Comment.created_at.asc()))
        return with_authors(db, user, post_id, comments.all())

    return await for_signed_in_user(request, read)


@router.post("/posts/{post_id}/comments")
async def create_comment(
    post_id: int,
    request: CreateCommentRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a comment on a post."""
    # A shared-library viewer can read but not annotate (sharing is read-only).
    await require_changeable_post(db, current_user, post_id)

    if not request.text.strip():
        raise HTTPException(status_code=400, detail="Comment text cannot be empty")

    comment = Comment(post_id=post_id, author_id=current_user.id, text=request.text.strip())
    db.add(comment)
    await db.commit()
    await db.refresh(comment)
    return await _as_seen_by(db, current_user, comment)


@router.put("/comments/{comment_id}")
async def update_comment(
    comment_id: int,
    request: UpdateCommentRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update a comment."""
    comment = await _changeable_comment(db, current_user, comment_id)

    if request.text is not None:
        if not request.text.strip():
            raise HTTPException(status_code=400, detail="Comment text cannot be empty")
        comment.text = request.text.strip()

    await db.commit()
    await db.refresh(comment)
    return await _as_seen_by(db, current_user, comment)


@router.delete("/comments/{comment_id}")
async def delete_comment(
    comment_id: int, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """Delete a comment."""
    comment = await _changeable_comment(db, current_user, comment_id)

    await db.delete(comment)
    await db.commit()
    return {"success": True}
