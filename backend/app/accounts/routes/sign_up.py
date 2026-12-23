"""Making an account of one's own, and what an admin decides about that."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core import get_db
from ...models import SignUpCode, User
from ..admin_log import record_admin_action
from ..auth import create_session
from ..current_user import get_current_admin
from ..new_accounts import chosen_start
from ..session_cookie import set_session_cookie
from ..sign_up import add_code, choose, chosen_mode, sign_up
from .auth import StorageLimit, TicksRequest, record_storage_limit, record_tick

router = APIRouter(prefix="/api", tags=["sign-up"])

# Whom the admin log names, where a change to one account has its name.
_NEW_ACCOUNTS = "new accounts"


class SignUpRequest(BaseModel):
    username: str
    password: str
    code: str = ""


class NewAccountsRequest(BaseModel):
    # Sent as null it takes the limit away; left out it stays.
    storageLimit: StorageLimit = None
    permissions: TicksRequest = TicksRequest()


class ChoiceRequest(BaseModel):
    """What is left out stays as it is."""

    mode: Literal["off", "code", "open"] | None = None
    newAccounts: NewAccountsRequest = NewAccountsRequest()


class CodeRequest(BaseModel):
    label: str = Field(default="", max_length=100)
    # None: without limit.
    uses: int | None = Field(default=None, ge=1, le=1_000_000)
    days: int | None = Field(default=None, ge=1, le=3650)


@router.post("/auth/sign-up")
async def make_own_account(
    payload: SignUpRequest, request: Request, response: Response, db: AsyncSession = Depends(get_db)
):
    user = await sign_up(db, request, payload.username, payload.password, payload.code)
    session_id = await create_session(db, user.id, request.headers.get("user-agent"))
    await db.commit()
    set_session_cookie(request, response, session_id, user)
    return user.to_dict()


@router.get("/admin/sign-up")
async def get_choice(admin: User = Depends(get_current_admin)):
    return {"mode": chosen_mode(), "newAccounts": chosen_start()}


@router.put("/admin/sign-up")
async def set_choice(
    payload: ChoiceRequest, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)
):
    before, mode, start = chosen_mode(), payload.mode or chosen_mode(), chosen_start()
    wanted = payload.newAccounts
    new_ticks = {**start["permissions"], **wanted.permissions.model_dump(exclude_none=True)}
    limit = wanted.storageLimit if "storageLimit" in wanted.model_fields_set else start["storageLimit"]
    choose(mode, {"storageLimit": limit, "permissions": new_ticks})
    if mode != before:
        record_admin_action(db, admin, "sign_up_mode_set", mode)
    # In the words of the same changes to one account.
    if limit != start["storageLimit"]:
        record_storage_limit(db, admin, _NEW_ACCOUNTS, limit)
    for tick, on in new_ticks.items():
        if on != start["permissions"][tick]:
            record_tick(db, admin, _NEW_ACCOUNTS, tick, on)
    return await get_choice(admin)


@router.get("/admin/sign-up-codes")
async def list_codes(admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    codes = await db.execute(select(SignUpCode).order_by(SignUpCode.id.desc()))
    return [code.to_dict() for code in codes.scalars()]


@router.post("/admin/sign-up-codes")
async def make_code(
    payload: CodeRequest, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)
):
    code, raw_code = add_code(db, payload.label, payload.uses, payload.days)
    record_admin_action(db, admin, "sign_up_code_made", code.label)
    await db.commit()
    return {**code.to_dict(), "code": raw_code}


@router.delete("/admin/sign-up-codes/{code_id}")
async def withdraw_code(code_id: int, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    code = await db.get(SignUpCode, code_id)
    if code is None:
        raise HTTPException(status_code=404, detail="Code not found")
    await db.delete(code)
    record_admin_action(db, admin, "sign_up_code_withdrawn", code.label)
    await db.commit()
    return {"ok": True}
