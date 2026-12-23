"""What another booru calls a tag."""
from __future__ import annotations

from collections.abc import Awaitable, Callable

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from ..boorus import SourceThrottled
from ..models import Tag, User
from .aliases import tag_spelling


async def name_on_site(
    db: AsyncSession, user: User, tag: Tag, site: str, lookup: Callable[[str], Awaitable[str | None]]
) -> tuple[str, bool]:
    """The name to search ``site`` for, and whether the site is known to use it.

    A found name is stored on the tag, so each tag is looked up at most once;
    when nothing better is found, the lookup fails, or the account may not use
    boorus, the tag's own booru spelling is returned and nothing is stored.
    """
    column = f"{site}_name"
    if getattr(tag, column):
        return getattr(tag, column), True

    spelling = tag_spelling(tag)
    if not user.can_browse_boorus:
        return spelling, False
    try:
        found = await lookup(spelling)
    except (SourceThrottled, httpx.HTTPError, ValueError):
        found = None
    if not found:
        return spelling, False
    # Only the owner's library is written; a shared viewer just gets the answer.
    if tag.owner_id == user.id:
        setattr(tag, column, found)
        await db.commit()
    return found, True
