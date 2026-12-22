from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core import get_db
from ...accounts import get_current_user
from ...models import Comment, Post, User
from .access import require_own_post, require_visible_post

router = APIRouter(prefix="/api", tags=["comments"])


class CreateCommentRequest(BaseModel):
    text: str


class UpdateCommentRequest(BaseModel):
    text: Optional[str] = None


async def _own_comment(db: AsyncSession, user: User, comment_id: int) -> Comment:
    result = await db.execute(
        select(Comment).join(Post, Post.id == Comment.post_id).where(Comment.id == comment_id, Post.owner_id == user.id)
    )
    comment = result.scalars().first()
    if not comment:
        raise HTTPException(status_code=404, detail="Comment not found")
    return comment


@router.get("/posts/{post_id}/comments")
async def list_comments(
    post_id: int, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """List all comments on a post."""
    await require_visible_post(db, current_user, post_id, include_deleted=True)

    result = await db.execute(
        select(Comment).where(Comment.post_id == post_id).order_by(Comment.created_at.asc())
    )
    comments = list(result.scalars().all())
    return [c.to_dict() for c in comments]


@router.post("/posts/{post_id}/comments")
async def create_comment(
    post_id: int,
    request: CreateCommentRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a comment on a post."""
    # Commenting requires owning the post - a shared-library viewer can read
    # but not annotate (sharing is read-only).
    await require_own_post(db, current_user, post_id, include_deleted=True)

    if not request.text.strip():
        raise HTTPException(status_code=400, detail="Comment text cannot be empty")

    comment = Comment(post_id=post_id, text=request.text.strip())
    db.add(comment)
    await db.commit()
    await db.refresh(comment)
    return comment.to_dict()


@router.put("/comments/{comment_id}")
async def update_comment(
    comment_id: int,
    request: UpdateCommentRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update a comment."""
    comment = await _own_comment(db, current_user, comment_id)

    if request.text is not None:
        if not request.text.strip():
            raise HTTPException(status_code=400, detail="Comment text cannot be empty")
        comment.text = request.text.strip()

    await db.commit()
    await db.refresh(comment)
    return comment.to_dict()


@router.delete("/comments/{comment_id}")
async def delete_comment(
    comment_id: int, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """Delete a comment."""
    comment = await _own_comment(db, current_user, comment_id)

    await db.delete(comment)
    await db.commit()
    return {"success": True}
