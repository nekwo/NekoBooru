"""Accounts that go for good.

An account is shut out and marked in one step. What it owns is removed afterwards, in
portions, and the account itself last, so a restart in between only delays it. Files are
the library's to remove: library/leaving.py runs the whole of it.
"""
from __future__ import annotations

import asyncio
from datetime import datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..core import async_session
from ..models import ServerLibraryChoice, Tag, TagCategory, TagImplication, User
from .auth import sign_out_everywhere
from .refusals import Refusal
from .users import OWNER_COLUMNS

_PORTION = 500
# Between portions, for whoever else waits to write.
PAUSE_SECONDS = 0.02


async def start_leaving(db: AsyncSession, user: User) -> None:
    """Shut the account out at once and mark it to be removed. The caller commits."""
    # Changed before it is judged: from here on this is the only writer, so that the last
    # two admins cannot both go.
    await db.execute(update(User).where(User.id == user.id).values(leaving_at=datetime.utcnow(), is_active=False))
    if user.is_admin:
        others = select(func.count(User.id)).where(User.is_admin.is_(True), User.is_active.is_(True))
        if not await db.scalar(others):
            raise Refusal(409, "last_admin", "This is the only admin. Make somebody else an admin first.")
    if await db.scalar(select(ServerLibraryChoice.id).where(ServerLibraryChoice.owner_id == user.id)):
        raise Refusal(
            409,
            "is_server_library",
            f"The library of {user.username} is the server library, with what others added to it. "
            "An admin has to choose another one, or none, first.",
        )
    await sign_out_everywhere(db, user.id)


async def leaving_accounts() -> list[int]:
    """Those that are not removed yet."""
    async with async_session() as db:
        return list((await db.execute(select(User.id).where(User.leaving_at.is_not(None)))).scalars())


async def remove_account(user_id: int) -> None:
    """Remove the account and every row of its own. Its posts have to be gone, with their files."""
    own_tags = select(Tag.id).where(Tag.owner_id == user_id)
    await _change(delete(TagImplication).where(TagImplication.antecedent_id.in_(own_tags)))
    for column in OWNER_COLUMNS:
        if column.class_ is TagCategory:
            # Tags made without a category name the first one there ever was, whoever has it.
            own = select(TagCategory.id).where(column == user_id)
            await _change(update(Tag).where(Tag.category_id.in_(own)).values(category_id=None))
        key = column.class_.id
        portion = select(key).where(column == user_id).limit(_PORTION)
        while await _change(delete(column.class_).where(key.in_(portion))):
            await asyncio.sleep(PAUSE_SECONDS)
    await _change(delete(User).where(User.id == user_id))


async def _change(statement) -> int:
    async with async_session() as db:
        result = await db.execute(statement.execution_options(synchronize_session=False))
        await db.commit()
        return result.rowcount
