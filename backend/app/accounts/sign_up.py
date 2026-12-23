"""Making an account of one's own: whether this server lets people, and the codes it may ask for."""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta

from fastapi import Request
from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..core import AttemptLimit, SettingsManager, settings, take_turn, visitor_network
from ..models import SignUpCode, User
from .auth import hash_token
from .new_accounts import chosen_start
from .refusals import Refusal
from .users import has_any_user, new_user, save_new_user

OFF, WITH_CODE, OPEN = "off", "code", "open"
MODES = (OFF, WITH_CODE, OPEN)

# Successes count too: a stranger should neither try many codes and names nor make many accounts.
_BY_ADDRESS = AttemptLimit(10, forget_every=5 * 60)


async def sign_up_mode(db: AsyncSession) -> str:
    """How accounts are made here. Never by signing up while there is no admin yet."""
    mode = chosen_mode()
    return mode if mode != OFF and await has_any_user(db) else OFF


def chosen_mode() -> str:
    """The admin's choice; anything unknown in the settings file counts as off."""
    mode = SettingsManager(settings.config_file).get_sign_up_settings().get("mode")
    return mode if mode in MODES else OFF


def choose(mode: str, start: dict) -> None:
    """Save who can make an account and what a new one starts with. Raises Refusal.

    A server that let everyone in before there was a limit to choose stays as it is.
    """
    without_limit = mode == OPEN and start["storageLimit"] is None
    if without_limit and not (chosen_mode() == OPEN and chosen_start()["storageLimit"] is None):
        raise Refusal(
            400,
            "storage_limit_needed",
            "When anyone can make an account, each new one needs a storage limit, or strangers could fill the disk.",
        )
    SettingsManager(settings.config_file).set_sign_up_settings({"mode": mode, "newAccounts": start})


async def sign_up(db: AsyncSession, request: Request, username: str, password: str, code: str) -> User:
    """A new standard account, saved."""
    mode = await sign_up_mode(db)
    if mode == OFF:
        raise Refusal(403, "sign_up_off", "Accounts on this server are made by an admin.")
    await db.commit()  # frees the connection while this waits and hashes
    await take_turn((_BY_ADDRESS, visitor_network(request)))
    if mode == WITH_CODE and await db.scalar(select(SignUpCode.id).where(*_usable(code))) is None:
        raise _wrong_code()
    await db.commit()
    user = await new_user(username, password)
    if mode == WITH_CODE:
        await _use_up(db, code)
    await save_new_user(db, user)  # gives the use back when the name is taken
    return user


async def _use_up(db: AsyncSession, code: str) -> None:
    """Take one use of the code, in the transaction that adds the account."""
    # Judged and taken in one statement, so that two people cannot both have the last one.
    taken = await db.execute(update(SignUpCode).where(*_usable(code)).values(uses_left=SignUpCode.uses_left - 1))
    if not taken.rowcount:
        raise _wrong_code()


def _usable(code: str) -> tuple:
    return (
        SignUpCode.code_hash == _hash(code),
        or_(SignUpCode.uses_left.is_(None), SignUpCode.uses_left > 0),
        or_(SignUpCode.expires_at.is_(None), SignUpCode.expires_at > datetime.utcnow()),
    )


def _wrong_code() -> Refusal:
    return Refusal(403, "sign_up_code_wrong", "This code does not work, or no longer. Ask whoever gave it to you.")


def _hash(code: str) -> str:
    return hash_token(code.strip().lower())


def add_code(db: AsyncSession, label: str, uses: int | None, days: int | None) -> tuple[SignUpCode, str]:
    """A new code and what it reads, which is not kept. The caller commits."""
    raw_code = secrets.token_hex(10)
    now = datetime.utcnow()
    code = SignUpCode(
        label=label.strip(),
        code_hash=_hash(raw_code),
        uses_left=uses,
        expires_at=now + timedelta(days=days) if days is not None else None,
        created_at=now,
    )
    db.add(code)
    return code, raw_code
