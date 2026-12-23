"""The stored files that may have to go, written down so that a crash or a storage that refuses forgets none.

Only these are ever cleared away. A file that is not written down and has no post stays: it may
be from after the copy of the database that somebody has just restored.
"""
from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta

from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core import async_session
from ..models import FileToRemove

# No upload takes this long from sending its file to saving its post.
_UPLOAD_OVER_AFTER = timedelta(days=1)


async def write_down(db: AsyncSession, files: Iterable[tuple[str, str]], *, after: timedelta = timedelta()) -> None:
    """These files, as (SHA-256, extension), go ``after`` this unless a post has them then. The caller commits."""
    at = datetime.utcnow() + after
    rows = [{"sha256": sha256, "extension": extension, "at": at} for sha256, extension in files]
    if rows:
        await db.execute(insert(FileToRemove).prefix_with("OR REPLACE"), rows)


async def write_down_upload(sha256: str, extension: str) -> None:
    """Commits: to be called before a file is stored whose post is not saved yet."""
    async with async_session() as db:
        await write_down(db, [(sha256, extension)], after=_UPLOAD_OVER_AFTER)
        await db.commit()


async def cross_off(db: AsyncSession, sha256: str, extension: str) -> None:
    """A post has the file, or it is gone. The caller commits."""
    await db.execute(
        delete(FileToRemove).where(FileToRemove.sha256 == sha256, FileToRemove.extension == extension)
    )


async def files_due() -> list[tuple[str, str]]:
    async with async_session() as db:
        due = select(FileToRemove.sha256, FileToRemove.extension).where(FileToRemove.at <= datetime.utcnow())
        return list((await db.execute(due.order_by(FileToRemove.at))).tuples())
