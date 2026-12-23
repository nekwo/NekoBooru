"""Reports of posts somebody shares, which go to the admins of this server."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from ..accounts import record_admin_action
from ..media import EXTENSIONS_BY_TYPE, StoredFile, original
from ..models import Post, PostReport, User


class AlreadyReported(Exception):
    """This person has reported the post before."""


async def report_post(db: AsyncSession, user: User, post_id: int, reason: str) -> None:
    db.add(PostReport(post_id=post_id, reported_by_id=user.id, reason=reason))
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise AlreadyReported("You have reported this post already.") from exc


def _open_reports(*columns):
    """An owner who deletes a reported post ends the matter, unless they restore it."""
    return (
        select(*columns)
        .select_from(PostReport)
        .join(Post, Post.id == PostReport.post_id)
        .where(PostReport.dismissed_at.is_(None), Post.deleted_at.is_(None))
    )


async def open_reports(db: AsyncSession) -> list[dict]:
    """For the admins, who may see this one picture and nothing else of the library it is in."""
    owner, reporter = aliased(User), aliased(User)
    rows = await db.execute(
        _open_reports(PostReport, Post, owner.username, reporter.username)
        .join(owner, owner.id == Post.owner_id)
        .outerjoin(reporter, reporter.id == PostReport.reported_by_id)
        .order_by(PostReport.id)
    )
    return [
        {
            "id": report.id,
            "post": {
                "id": post.id,
                "extension": post.extension,
                "isVideo": post.extension.lower() in EXTENSIONS_BY_TYPE["video"],
                "width": post.width,
                "height": post.height,
                "duration": post.duration,
                "fileSize": post.file_size,
                "safety": post.safety,
            },
            "owner": owner_name,
            "reportedBy": reporter_name,
            "reason": report.reason,
            "at": report.at.isoformat(),
        }
        for report, post, owner_name, reporter_name in rows
    ]


async def count_open_reports(db: AsyncSession) -> int:
    return await db.scalar(_open_reports(func.count()))


async def reported_file(db: AsyncSession, report_id: int) -> StoredFile | None:
    """The file of an open report's post."""
    post = await db.scalar(_open_reports(Post).where(PostReport.id == report_id))
    return original(post.sha256, post.extension) if post else None


async def report_reasons(db: AsyncSession, post_id: int) -> list[str]:
    """Why a post is reported, also when its owner deleted it since; empty when nobody has, or all of it was dismissed."""
    reasons = select(PostReport.reason).where(PostReport.post_id == post_id, PostReport.dismissed_at.is_(None))
    return list(await db.scalars(reasons.order_by(PostReport.id)))


async def dismiss_report(db: AsyncSession, admin: User, report_id: int) -> bool:
    report = await db.scalar(_open_reports(PostReport).where(PostReport.id == report_id))
    if report is None:
        return False
    report.dismissed_at = datetime.utcnow()
    record_admin_action(db, admin, "report_dismissed", f"post #{report.post_id}")
    await db.commit()
    return True
