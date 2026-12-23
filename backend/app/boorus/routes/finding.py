"""Finding boorus to add, and hiding the ones nobody wants to be shown."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ...accounts import require_booru_search
from ...core import get_db
from ...models import User
from ..finding import find_boorus, hidden_boorus, hide

router = APIRouter(prefix="/api/boorus", tags=["boorus"])


class HiddenRequest(BaseModel):
    address: str = Field(max_length=2000)
    everyone: bool = False  # for admins


@router.get("/find")
async def find(user: User = Depends(require_booru_search)):
    return await find_boorus(user)


@router.get("/hidden")
async def list_hidden(user: User = Depends(require_booru_search), db: AsyncSession = Depends(get_db)):
    return {"boorus": await hidden_boorus(db, user)}


@router.post("/hidden")
async def hide_booru(
    request: HiddenRequest, user: User = Depends(require_booru_search), db: AsyncSession = Depends(get_db)
):
    await hide(db, user, request.address, everyone=request.everyone, hidden=True)
    return {"ok": True}


@router.delete("/hidden")
async def show_booru(
    request: HiddenRequest, user: User = Depends(require_booru_search), db: AsyncSession = Depends(get_db)
):
    await hide(db, user, request.address, everyone=request.everyone, hidden=False)
    return {"ok": True}
