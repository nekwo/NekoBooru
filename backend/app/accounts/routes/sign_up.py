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
from ..session_cookie import set_session_cookie
from ..sign_up import add_code, choose_mode, chosen_mode, sign_up

router = APIRouter(prefix="/api", tags=["sign-up"])


class SignUpRequest(BaseModel):
    username: str
    password: str
    code: str = ""


class ModeRequest(BaseModel):
    mode: Literal["off", "code", "open"]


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
    set_session_cookie(request, response, session_id)
    return user.to_dict()


@router.get("/admin/sign-up")
async def get_mode(admin: User = Depends(get_current_admin)):
    return {"mode": chosen_mode()}


@router.put("/admin/sign-up")
async def set_mode(
    payload: ModeRequest, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)
):
    if payload.mode != chosen_mode():
        record_admin_action(db, admin, "sign_up_mode_set", payload.mode)
        choose_mode(payload.mode)
    return {"mode": payload.mode}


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
