"""How far tagging is with posts that were saved with tagAfterwards.

Included into posts.router.
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ...accounts import get_current_user, require_ai
from ...ai import tag_again, tagging_states
from ...core import get_db
from ...models import User

router = APIRouter(prefix="/posts/tagging")

_MOST_POSTS = 1000


class TagAgainRequest(BaseModel):
    postIds: list[int] = Field(max_length=_MOST_POSTS)


@router.get("")
async def get_tagging(
    ids: str = Query(description="Post ids, separated by commas"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """``{posts: {<id>: {state, message}}}``, with nothing for posts that are not yours to change or never waited."""
    try:
        post_ids = [int(post_id) for post_id in ids.split(",") if post_id.strip()]
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="ids are numbers separated by commas") from exc
    return {"posts": await tagging_states(db, current_user, post_ids[:_MOST_POSTS])}


@router.post("/retry")
async def retry_tagging(
    request: TagAgainRequest, current_user: User = Depends(require_ai), db: AsyncSession = Depends(get_db)
):
    """Try those of these posts again whose tagging failed."""
    return {"posts": await tag_again(db, current_user, request.postIds)}
