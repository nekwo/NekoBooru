"""The files an admin does not want on this server, in any library."""
from __future__ import annotations

from sqlalchemy import ColumnElement, or_, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts import Refusal, record_admin_action
from ..models import BlockedFile, Post, User


async def refuse_blocked_file(db: AsyncSession, *hashes: str | None) -> None:
    """Raise Refusal if a file with one of these hashes, as it was sent or as it is stored, is blocked."""
    known = [sha256 for sha256 in hashes if sha256]
    if await db.scalar(
        select(BlockedFile.sha256).where(or_(BlockedFile.sha256.in_(known), BlockedFile.original_sha256.in_(known)))
    ):
        raise Refusal(403, "file_blocked", "An admin of this server blocked this file.")


def not_blocked() -> ColumnElement[bool]:
    """The rule of refuse_blocked_file() as a condition on posts: a copy in another library may be there still."""
    # One SELECT each, so that every hash is found through its own index.
    return Post.id.not_in(union_all(*(
        select(Post.id).correlate(None).where(of_post.in_(select(blocked).where(blocked.is_not(None))))
        for of_post in (Post.sha256, Post.original_sha256)
        for blocked in (BlockedFile.sha256, BlockedFile.original_sha256)
    )))


async def block_file(
    db: AsyncSession, admin: User, sha256: str, original_sha256: str | None, reason: str | None
) -> None:
    """The caller commits."""
    await db.merge(
        BlockedFile(sha256=sha256, original_sha256=original_sha256, reason=reason, blocked_by=admin.username)
    )
    record_admin_action(db, admin, "file_blocked", sha256)
    await db.flush()


async def blocked_files(db: AsyncSession) -> list[dict]:
    found = await db.scalars(select(BlockedFile).order_by(BlockedFile.at.desc(), BlockedFile.sha256))
    return [file.to_dict() for file in found]


async def unblock_file(db: AsyncSession, admin: User, sha256: str) -> bool:
    file = await db.get(BlockedFile, sha256)
    if file is None:
        return False
    await db.delete(file)
    record_admin_action(db, admin, "file_unblocked", sha256)
    await db.commit()
    return True
