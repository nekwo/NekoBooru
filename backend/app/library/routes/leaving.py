"""Deleting an account: one's own, or as an admin somebody else's."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from ...accounts import (
    check_own_password,
    clear_session_cookie,
    get_current_admin,
    get_current_user,
    record_admin_action,
    start_leaving,
)
from ...core import get_db
from ...models import User
from ..leaving import remove_in_background

router = APIRouter(prefix="/api", tags=["account"])


class DeleteAccountRequest(BaseModel):
    password: str


@router.post("/account/delete")
async def delete_own_account(
    payload: DeleteAccountRequest,
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete the account and its library for good. It is shut at once; the rest goes in the background."""
    await check_own_password(current_user, payload.password)
    await start_leaving(db, current_user)
    await db.commit()
    remove_in_background()
    clear_session_cookie(request, response)
    return {"ok": True}


@router.delete("/admin/users/{user_id}")
async def delete_account(
    user_id: int, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)
):
    if user_id == admin.id:
        message = "Delete your own account from your account page, with your password."
        raise HTTPException(status_code=400, detail={"code": "own_account", "message": message})
    user = await db.get(User, user_id)
    if user is None or user.leaving_at is not None:
        raise HTTPException(status_code=404, detail="User not found")
    record_admin_action(db, admin, "account_deleted", user.username)
    await start_leaving(db, user)
    await db.commit()
    remove_in_background()
    return {"ok": True}
