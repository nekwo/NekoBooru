"""What admins did, for the other admins. Nothing in the app changes or removes an entry."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from ..models import AdminAction, User

_PAGE = 50


def record_admin_action(db: AsyncSession | Session, admin: User, action: str, about: str = "") -> None:
    """Add it to the transaction of the change itself, so that neither is saved without the other."""
    db.add(AdminAction(admin_id=admin.id, admin_name=admin.username, action=action, about=about[:255]))


async def read_admin_log(db: AsyncSession, before: int | None = None) -> dict:
    """The latest entries, or those before one: ``{entries, more}``."""
    query = select(AdminAction).order_by(AdminAction.id.desc()).limit(_PAGE + 1)
    if before is not None:
        query = query.where(AdminAction.id < before)
    entries = (await db.execute(query)).scalars().all()
    return {"entries": [entry.to_dict() for entry in entries[:_PAGE]], "more": len(entries) > _PAGE}
