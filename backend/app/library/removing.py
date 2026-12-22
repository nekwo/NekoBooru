"""Taking a post out of a library for good."""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Post
from ..tags import replace_tags_for_post


async def erase_post(db: AsyncSession, post: Post) -> None:
    """Delete the post with everything on it. The caller commits, and then looks after the file."""
    await replace_tags_for_post(db, post, [])  # so that the tags' counts stay right
    db.expire(post, ["tags"])
    await db.delete(post)
    await db.flush()
