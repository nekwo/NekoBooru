"""Whether other people use this server: an admin's choice, and on by itself while anything made for them is in use.

It only spares somebody at home the settings and the background work for others. What is
allowed never depends on it.
"""
from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session as DbSession

from ..core import SettingsManager, record_failure, settings
from ..models import DirectoryEntry, Post, PostReport, ServerLibraryChoice, User
from .admin_log import record_admin_action
from .lookup_db import in_lookup_session
from .publishing_switch import invites_allowed, publishing_allowed
from .refusals import Refusal
from .sign_up import OFF, chosen_mode
from .terms import written_terms

_LOOK_EVERY = 60  # seconds
# Work for others goes on for so long after the last use, to clear up behind it.
_GO_ON_FOR = 2 * 60 * 60

_IN_WORDS = {
    "accounts": "there is more than one account",
    "signUp": "people can make an account",
    "terms": "the terms of use are shown",
    "serverLibrary": "there is a server library",
    "publishing": "accounts may publish boorus",
    "invites": "accounts may invite people on other servers",
    "booruList": "it keeps a list of boorus",
    "reports": "a report is open",
    "storageLimits": "an account has a storage limit",
}


def for_others(db: DbSession) -> bool:
    return _chosen() or bool(in_use(db))


def in_use(db: DbSession) -> list[str]:
    """What there is that only makes sense with other people, as keys of _IN_WORDS."""
    accounts, limits, library, listed, reports = db.execute(
        select(
            select(func.count(User.id)).where(User.is_active.is_(True)).scalar_subquery(),
            exists().where(User.storage_limit.is_not(None), User.leaving_at.is_(None)),
            exists().where(ServerLibraryChoice.owner_id.is_not(None)),
            exists().where(DirectoryEntry.state == "listed"),
            exists().where(
                PostReport.dismissed_at.is_(None), Post.id == PostReport.post_id, Post.deleted_at.is_(None)
            ),
        )
    ).one()
    found = {
        "accounts": accounts > 1,
        "signUp": chosen_mode() != OFF,
        "terms": written_terms()["enabled"],
        "serverLibrary": library,
        "publishing": publishing_allowed(),
        "invites": invites_allowed(),
        "booruList": listed or SettingsManager(settings.config_file).get_directory_settings().get("taking") is True,
        "reports": reports,
        "storageLimits": limits,
    }
    return [what for what, used in found.items() if used]


def _chosen() -> bool:
    return SettingsManager(settings.config_file).get_hosting_settings().get("forOthers") is True


async def choose_for_others(db: AsyncSession, admin: User, wanted: bool) -> None:
    """Raises Refusal for "no" while something is in use."""
    used = await db.run_sync(in_use)
    if used and not wanted:
        reasons = ", ".join(_IN_WORDS[what] for what in used)
        raise Refusal(400, "hosting_in_use", f"Other people use this server: {reasons}. Change that first.")
    if wanted != _chosen():
        record_admin_action(db, admin, "for_others_on" if wanted else "for_others_off")
        SettingsManager(settings.config_file).set_hosting_settings({"forOthers": wanted})


async def run_for_others(work: Callable[[], Awaitable[None]]) -> None:
    """Run endless work only while other people use this server, for as long as the app does."""
    running: asyncio.Task | None = None
    unused_since = None
    now = asyncio.get_running_loop().time
    try:
        while True:
            try:
                needed = await in_lookup_session(for_others)
            except Exception as exc:  # noqa: BLE001 - asked again the next time
                record_failure("Looking whether other people use this server", exc)
                needed = running is not None
            unused_since = None if needed else unused_since or now()
            if needed and running is None:
                running = asyncio.create_task(work())
            elif running is not None and unused_since is not None and now() - unused_since > _GO_ON_FOR:
                running.cancel()
                running = None
            await asyncio.sleep(_LOOK_EVERY)
    finally:
        if running is not None:
            running.cancel()
            await asyncio.wait({running})
