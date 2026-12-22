"""Reading the server's terms, and writing them."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ...core import get_db
from ...models import User
from ..admin_log import record_admin_action
from ..current_user import get_current_admin
from ..terms import terms, write_terms, written_terms

router = APIRouter(prefix="/api", tags=["terms"])


class TermsRequest(BaseModel):
    enabled: bool
    text: str = Field(max_length=100_000)


@router.get("/auth/terms")
async def read_terms():
    """For anyone: people read them before they have an account."""
    return {"text": terms()}


@router.get("/admin/terms")
async def get_written_terms(admin: User = Depends(get_current_admin)):
    return written_terms()


@router.put("/admin/terms")
async def set_terms(
    payload: TermsRequest, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)
):
    if payload.model_dump() != written_terms():
        record_admin_action(db, admin, "terms_changed", "shown" if payload.enabled else "not shown")
        write_terms(payload.enabled, payload.text)
    return written_terms()
