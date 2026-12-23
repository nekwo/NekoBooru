from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session as DbSession

from ...core import get_db, settings
from ...models import ApiToken, User
from ..admin_log import record_admin_action
from ..auth import (
    create_session,
    generate_api_token,
    revoke_api_token,
    revoke_session,
    sign_out_everywhere,
)
from ..current_user import (
    SESSION_COOKIE_NAME,
    bearer_token,
    for_signed_in_user,
    get_current_admin,
    get_current_user,
)
from ..hosting import for_others
from ..passwords import MIN_PASSWORD_LENGTH
from ..permissions import BROWSE_BOORUS, set_ticks, ticks, what_it_may
from ..publishing_switch import invites_allowed, publishing_allowed
from ..session_cookie import clear_session_cookie, set_session_cookie
from ..setup_code import check_setup_code, setup_code_needed
from ..server_library import read_server_library
from ..sharing import decline_share, read_shares, share_library_with, shared_with_me, UnknownUsers
from ..sign_in import check_own_password, check_sign_in
from ..sign_up import sign_up_mode
from ..storage import storage_used, storage_used_by_all
from ..terms import terms
from ..users import add_first_admin, has_any_user, new_user, save_new_user, set_password

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Two people opening a new server at once: only one becomes its admin.
_first_account = asyncio.Lock()


class BootstrapAdminRequest(BaseModel):
    username: str
    password: str
    setupCode: str = ""


class LoginRequest(BaseModel):
    username: str
    password: str


class TokenLoginRequest(BaseModel):
    username: str
    password: str
    label: str = "Browser Extension"


StorageLimit = Annotated[int | None, Field(ge=0, lt=2**63)]


class CreateUserRequest(BaseModel):
    username: str
    password: str
    isAdmin: bool = False


class TicksRequest(BaseModel):
    browseBoorus: bool | None = None
    downloadLinks: bool | None = None
    useAi: bool | None = None
    addToServerLibrary: bool | None = None


class UpdateUserRequest(BaseModel):
    isActive: bool | None = None
    isAdmin: bool | None = None
    password: str | None = None
    may: TicksRequest | None = None
    # Sent as null it takes the limit away; left out it stays.
    storageLimit: StorageLimit = None


class ChangePasswordRequest(BaseModel):
    current: str
    new: str


class SharesRequest(BaseModel):
    granteeUsernames: list[str]


class DeclineShareRequest(BaseModel):
    username: str
    declined: bool


class CreateTokenRequest(BaseModel):
    label: str = "Extension"


@router.get("/status")
async def auth_status(request: Request, db: AsyncSession = Depends(get_db)):
    has_users = await has_any_user(db)
    return {
        "hasUsers": has_users,
        "setupCodeNeeded": not has_users and setup_code_needed(request),
        "minPasswordLength": MIN_PASSWORD_LENGTH,
        "signUp": await sign_up_mode(db),
        "hasTerms": terms() is not None,
    }


@router.post("/bootstrap-admin")
async def bootstrap_admin(
    payload: BootstrapAdminRequest, request: Request, response: Response, db: AsyncSession = Depends(get_db)
):
    if not await has_any_user(db) and setup_code_needed(request):
        await check_setup_code(request, payload.setupCode)
    async with _first_account:
        if await has_any_user(db):
            raise HTTPException(status_code=409, detail="An admin account already exists")
        admin = await add_first_admin(db, payload.username, payload.password)
        session_id = await create_session(db, admin.id)
        await db.commit()
    set_session_cookie(request, response, session_id, admin)
    return admin.to_dict()


@router.post("/login")
async def login(payload: LoginRequest, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    user = await check_sign_in(request, payload.username, payload.password)
    session_id = await create_session(db, user.id, request.headers.get("user-agent"))
    await db.commit()
    set_session_cookie(request, response, session_id, user)
    return user.to_dict()


@router.post("/token-login")
async def token_login(payload: TokenLoginRequest, request: Request, db: AsyncSession = Depends(get_db)):
    """Username/password -> a fresh API token, for clients that can't hold a session cookie.

    A browser extension page is a different site from the instance, so a
    SameSite=Lax session cookie set here would never make it back on the
    extension's later cross-site fetches. Skipping the cookie and minting a
    bearer token in the same request lets the extension options page offer a
    normal login form instead of asking the user to paste a token generated
    in the web UI.
    """
    user = await check_sign_in(request, payload.username, payload.password)
    token, raw_token = await generate_api_token(db, user.id, payload.label)
    await db.commit()
    data = user.to_dict()
    data["token"] = raw_token
    return data


@router.post("/logout")
async def logout(request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    session_id = request.cookies.get(SESSION_COOKIE_NAME)
    if session_id:
        await revoke_session(db, session_id)
        await db.commit()
    clear_session_cookie(request, response)
    return {"ok": True}


@router.get("/directory")
async def list_directory(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Other active usernames - enough for any user to pick who to share with.

    Unlike GET /users (admin-only, full account details), this is available
    to every logged-in user and returns just usernames.
    """
    result = await db.execute(
        select(User.username).where(User.id != current_user.id, User.is_active.is_(True)).order_by(User.username)
    )
    return [row[0] for row in result.all()]


@router.get("/me")
async def me(request: Request):
    def describe(db: DbSession, user: User) -> dict:
        server = read_server_library(db)
        may = what_it_may(user, server)
        return {
            **user.to_dict(),
            "sharedWithMe": shared_with_me(db, user),
            "serverLibrary": server.as_seen_by(user) if server else None,
            "may": may,
            "canBrowseBoorus": may[BROWSE_BOORUS],  # for clients from before "may"
            "mayPublish": publishing_allowed(),
            "mayInvite": invites_allowed(),
            "forOthers": for_others(db),
            "managed": settings.managed,
        }

    return await for_signed_in_user(request, describe)


# ---------------------------------------------------------------------------
# Admin: user management
# ---------------------------------------------------------------------------

def _for_admins(user: User, storage_used: int) -> dict:
    return {**user.to_dict(), "may": ticks(user), "storageLimit": user.storage_limit, "storageUsed": storage_used}


def record_tick(db: AsyncSession, admin: User, whose: str, tick: str, on: bool) -> None:
    record_admin_action(db, admin, "account_may_changed", f"{whose}: {tick} {'allowed' if on else 'not allowed'}")


def record_storage_limit(db: AsyncSession, admin: User, whose: str, limit: int | None) -> None:
    record_admin_action(db, admin, "storage_limit_set", f"{whose}: {'none' if limit is None else f'{limit} bytes'}")


@router.get("/users")
async def list_users(admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(User).where(User.leaving_at.is_(None)).order_by(User.username))
    used = await storage_used_by_all(db)
    return [_for_admins(user, used.get(user.id, 0)) for user in result.scalars().all()]


@router.post("/users")
async def create_user(
    payload: CreateUserRequest,
    admin: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    user = await new_user(payload.username, payload.password, is_admin=payload.isAdmin)
    record_admin_action(db, admin, "account_created", user.username)
    await save_new_user(db, user)
    return _for_admins(user, 0)


@router.patch("/users/{user_id}")
async def update_user(
    user_id: int,
    payload: UpdateUserRequest,
    request: Request,
    admin: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(User).where(User.id == user_id, User.leaving_at.is_(None)))
    user = result.scalars().first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    if payload.isActive is not None:
        if user.id == admin.id and not payload.isActive:
            raise HTTPException(status_code=400, detail="You cannot deactivate your own account")
        if user.is_active != payload.isActive:
            user.is_active = payload.isActive
            if not user.is_active:  # or what was signed in then would go on once it is active again
                await sign_out_everywhere(db, user.id)
            record_admin_action(
                db, admin, "account_activated" if payload.isActive else "account_deactivated", user.username
            )
    if payload.isAdmin is not None:
        if user.id == admin.id and not payload.isAdmin:
            raise HTTPException(status_code=400, detail="You cannot remove your own admin access")
        if user.is_admin != payload.isAdmin:
            user.is_admin = payload.isAdmin
            record_admin_action(db, admin, "admin_added" if payload.isAdmin else "admin_removed", user.username)
    if payload.password is not None:
        await set_password(
            db,
            user,
            payload.password,
            keep_session=request.cookies.get(SESSION_COOKIE_NAME) if user.id == admin.id else None,
        )
        record_admin_action(db, admin, "password_set", user.username)
    if payload.may is not None:
        for tick in set_ticks(user, payload.may.model_dump(exclude_none=True)):
            record_tick(db, admin, user.username, tick, ticks(user)[tick])
    if "storageLimit" in payload.model_fields_set and user.storage_limit != payload.storageLimit:
        user.storage_limit = payload.storageLimit
        record_storage_limit(db, admin, user.username, payload.storageLimit)

    await db.commit()
    return _for_admins(user, await storage_used(db, user.id))


# ---------------------------------------------------------------------------
# Self-service: password
# ---------------------------------------------------------------------------

@router.post("/password")
async def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Every other session and API token of the account ends; the session that asked stays."""
    await check_own_password(current_user, payload.current)
    user = await db.get(User, current_user.id)
    await set_password(db, user, payload.new, keep_session=request.cookies.get(SESSION_COOKIE_NAME))
    await db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------
# Self-service: library sharing
# ---------------------------------------------------------------------------

@router.get("/shares")
async def list_shares(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await db.run_sync(read_shares, current_user)


@router.put("/shares")
async def set_shares(
    payload: SharesRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    usernames = {name.strip() for name in payload.granteeUsernames if name.strip()}
    try:
        await share_library_with(db, current_user, usernames)
    except UnknownUsers as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return await db.run_sync(read_shares, current_user)


@router.put("/shares/declined")
async def set_share_declined(
    payload: DeclineShareRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """For whom a library is shared with: to see it (``declined`` false), which it takes at first, or not to."""
    await decline_share(db, current_user, payload.username, payload.declined)
    return await db.run_sync(read_shares, current_user)


# ---------------------------------------------------------------------------
# Self-service: API tokens (browser extension / sync clients)
# ---------------------------------------------------------------------------

@router.get("/tokens")
async def list_tokens(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(ApiToken).where(ApiToken.user_id == current_user.id).order_by(ApiToken.created_at)
    )
    return [t.to_dict() for t in result.scalars().all()]


@router.post("/tokens")
async def create_token(
    payload: CreateTokenRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    token, raw_token = await generate_api_token(db, current_user.id, payload.label)
    await db.commit()
    data = token.to_dict()
    data["token"] = raw_token
    return data


@router.delete("/token")
async def delete_own_token(request: Request, db: AsyncSession = Depends(get_db)):
    """A client logs out: the token this is asked with ends, whatever cookie comes along."""
    if not await revoke_api_token(db, bearer_token(request) or ""):
        raise HTTPException(status_code=401, detail="Not authenticated")
    await db.commit()
    return {"ok": True}


@router.delete("/tokens/{token_id}")
async def delete_token(
    token_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(ApiToken).where(ApiToken.id == token_id, ApiToken.user_id == current_user.id)
    )
    token = result.scalars().first()
    if token is None:
        raise HTTPException(status_code=404, detail="Token not found")
    await db.delete(token)
    await db.commit()
    return {"ok": True}
