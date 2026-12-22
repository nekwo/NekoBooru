"""Preparing the database before the app, or a script, uses it."""
from __future__ import annotations

from sqlalchemy import select

from .core import async_session, backup_before_upgrade
from .models import User, create_schema, ensure_default_categories, schema_change_pending
from .sync import backfill_sync_log_if_empty, register_sync_listeners


async def init_db() -> None:
    """Bring the database up to date and start logging changes for sync."""
    if await schema_change_pending():
        await backup_before_upgrade()
    await create_schema()

    # Capture all subsequent writes (web UI + API) into the sync change log.
    register_sync_listeners()

    # Seed the change log for a pre-existing library so a fresh client's first
    # sync returns everything (no-op once any change has been logged).
    async with async_session() as session:
        await backfill_sync_log_if_empty(session)

    # Seed default tag categories for every existing user. Covers both a
    # genuinely fresh per-user library and the migration backfill case (an
    # upgraded install where the migration just reassigned the old global
    # categories to one admin, leaving every other user with none yet).
    async with async_session() as session:
        user_ids = [uid for (uid,) in (await session.execute(select(User.id))).all()]
    for user_id in user_ids:
        async with async_session() as session:
            await ensure_default_categories(session, user_id)
