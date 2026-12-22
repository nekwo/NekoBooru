"""Marking a post as a favorite.

Included into posts.router.
"""

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core import get_db
from ...accounts import get_current_user
from ...models import Favorite, User
from .access import require_visible_post

router = APIRouter()


@router.post("/posts/{post_id}/favorite")
async def toggle_favorite(
    post_id: int, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """Toggle favorite status on a post for the current user.

    A shared-library viewer may favorite a post they can see, independently
    of the post's owner - so this looks up *this user's* favorite row, not
    just whether the post has one at all.
    """
    await require_visible_post(db, current_user, post_id)
    result = await db.execute(
        select(Favorite).where(Favorite.post_id == post_id, Favorite.user_id == current_user.id)
    )
    existing = result.scalars().first()
    if existing:
        await db.delete(existing)
        is_favorited = False
    else:
        fav = Favorite(post_id=post_id, user_id=current_user.id)
        db.add(fav)
        is_favorited = True

    await db.commit()
    return {"isFavorited": is_favorited}
