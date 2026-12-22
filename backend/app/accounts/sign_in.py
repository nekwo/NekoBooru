"""Letting someone in with a name and a password."""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import select

from ..models import User
from .lookup_db import in_lookup_session
from .passwords import password_matches


async def check_sign_in(username: str, password: str) -> User:
    """The account these belong to. A wrong password and a name nobody has get the same answer."""
    # Read and let go of the database first: the check that follows is slow on purpose.
    user = await in_lookup_session(lambda db: db.scalar(select(User).where(User.username == username.strip())))
    if not await password_matches(password, user.password_hash if user else None) or user is None:
        raise HTTPException(status_code=401, detail="Invalid username or password")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="This account has been deactivated")
    return user
