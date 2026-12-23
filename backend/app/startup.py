"""Preparing the database before the app, or a script, uses it."""
from __future__ import annotations

import asyncio
import gc

from sqlalchemy.orm import configure_mappers

from .core import async_session, backup_ahead_of_upgrade, backup_before_upgrade, get_engine, settings
from .models import create_schema, ensure_default_categories, schema_change_pending, users_lacking_categories
from .sync import backfill_sync_log_if_empty, register_sync_listeners


def prepare_ahead() -> None:
    """What the start takes time for and can be done while the previous copy still answers.

    It changes nothing. An upgrade that would have to stop for want of a backup stops here, and the previous copy goes on.
    """
    configure_mappers()
    if settings.database_path.exists():  # else asking would make an empty one
        asyncio.run(_look_ahead())
    # The app's own collection at its start then has little left to look at.
    gc.collect()
    gc.freeze()


async def _look_ahead() -> None:
    try:
        if await schema_change_pending():  # init_db() gets the same answer at once
            backup_ahead_of_upgrade()
    finally:
        await get_engine().dispose()  # its connections belong to this event loop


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
        user_ids = await users_lacking_categories(session)
    for user_id in user_ids:
        async with async_session() as session:
            await ensure_default_categories(session, user_id)
