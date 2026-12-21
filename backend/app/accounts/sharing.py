"""Whose libraries a user may see."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import LibraryShare, User


async def visible_owner_ids(db: AsyncSession, user: User) -> list[int]:
    """This user's own id plus every owner who has shared their library with them."""
    result = await db.execute(
        select(LibraryShare.owner_id)
        .join(User, User.id == LibraryShare.owner_id)
        .where(LibraryShare.grantee_id == user.id, User.is_active.is_(True))
    )
    shared_owner_ids = [row[0] for row in result.all()]
    return [user.id, *shared_owner_ids]
