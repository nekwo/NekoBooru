"""What went wrong in the background lately, for the admin's diagnostics page."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core import recorded_failures
from ..models import AutoTagJob, UploadJob
from . import ytdlp_updates

_DAYS = 7


async def background_failures(db: AsyncSession) -> list[dict]:
    """Each kind of work that failed, the latest first: ``{what, message, at, count}``.

    Of the accounts' own jobs only the number: what they were about is nobody else's business.
    """
    failures = recorded_failures()
    update = ytdlp_updates.failed_update()
    if update:
        failures.append(update)
    since = datetime.utcnow() - timedelta(days=_DAYS)
    for what, job, ended in (
        ("Tagging jobs", AutoTagJob, func.coalesce(AutoTagJob.finished_at, AutoTagJob.created_at)),
        ("Uploads", UploadJob, UploadJob.updated_at),
    ):
        count, latest = (
            await db.execute(select(func.count(), func.max(ended)).where(job.status == "failed", ended >= since))
        ).one()
        if count:
            message = f"{count} failed in the last {_DAYS} days."
            failures.append({"what": what, "message": message, "at": _iso(latest), "count": count})
    return sorted(failures, key=lambda failure: failure["at"] or "", reverse=True)


def _iso(value) -> str | None:
    return value.isoformat() if isinstance(value, datetime) else value
