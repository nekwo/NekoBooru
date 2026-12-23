"""How many uploads an account may have that are not over: jobs, and files that arrive in pieces."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core import settings
from ..models import PieceUpload, UploadJob

TERMINAL_STATES = {"completed", "failed", "cancelled", "interrupted"}


class TooManyUploads(Exception):
    def __init__(self):
        super().__init__(
            f"You already have {settings.max_unfinished_upload_jobs} unfinished uploads. "
            "Publish or remove some of them first."
        )


async def refuse_too_many(session: AsyncSession, owner_id: int, about_to_add: int = 0) -> None:
    """Raise when this account has more of them than it may."""
    jobs = await session.scalar(
        select(func.count(UploadJob.id)).where(UploadJob.owner_id == owner_id, UploadJob.status.not_in(TERMINAL_STATES))
    )
    pieces = await session.scalar(select(func.count(PieceUpload.id)).where(PieceUpload.owner_id == owner_id))
    if jobs + pieces + about_to_add > settings.max_unfinished_upload_jobs:
        raise TooManyUploads
