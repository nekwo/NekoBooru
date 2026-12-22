"""What an account may be called. Names from before these rules keep working."""
from __future__ import annotations

import unicodedata

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import User
from .refusals import Refusal

MAX_LENGTH = User.username.type.length


class UsernameRefused(Refusal):
    def __init__(self, message: str):
        super().__init__(422, "username_invalid", message)


class UsernameTaken(Refusal):
    def __init__(self):
        super().__init__(409, "username_taken", "That username is already taken.")


def clean_username(name: str) -> str:
    """The name as it is kept; raises UsernameRefused for one that nobody may have."""
    name = name.strip()
    if not name:
        raise UsernameRefused("A username is required.")
    if len(name) > MAX_LENGTH:
        raise UsernameRefused(f"A username may have at most {MAX_LENGTH} characters.")
    if not name.isprintable():  # control characters, and invisible ones that make two names look the same
        raise UsernameRefused("A username may only have characters that can be seen.")
    return name


async def refuse_taken(db: AsyncSession, name: str, own_id: int) -> None:
    """Raise when another account's name differs from this one by its capitals at most."""
    others = await db.execute(select(User.username).where(User.id != own_id))
    if _compared(name) in map(_compared, others.scalars()):
        raise UsernameTaken


def _compared(name: str) -> str:
    return unicodedata.normalize("NFKC", name).casefold()
