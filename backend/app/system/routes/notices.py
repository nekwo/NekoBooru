"""What waits for an admin, for the strip on every admin page."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ...accounts import get_current_admin
from ...core import disk_status, get_db
from ...library import count_open_reports
from ...publishing import count_applications

router = APIRouter(prefix="/api/admin/notices", tags=["admin"], dependencies=[Depends(get_current_admin)])


@router.get("")
async def get_notices(db: AsyncSession = Depends(get_db)):
    return {
        "openReports": await count_open_reports(db),
        "waitingBoorus": await count_applications(db),
        "disk": disk_status(),
    }
