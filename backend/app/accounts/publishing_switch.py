"""Whether accounts here may publish boorus, and whether they may invite people on other servers.

One switch each for the whole server, the admin's, off by default. They sit here because
every account is told; what is published or given is the publishing package's.
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from ..core import SettingsManager, settings
from ..models import User
from .admin_log import record_admin_action


def publishing_allowed() -> bool:
    return SettingsManager(settings.config_file).get_publishing_settings().get("enabled") is True


async def allow_publishing(db: AsyncSession, admin: User, enabled: bool) -> None:
    """Off closes every booru at once and changes none of them: on, they are open as they were."""
    if enabled == publishing_allowed():
        return
    record_admin_action(db, admin, "publishing_on" if enabled else "publishing_off")
    await db.flush()
    SettingsManager(settings.config_file).set_publishing_settings({"enabled": enabled})
    await db.commit()


def invites_allowed() -> bool:
    return SettingsManager(settings.config_file).get_invite_settings().get("enabled") is True


async def allow_invites(db: AsyncSession, admin: User, enabled: bool) -> None:
    """Off stops every invite and all they gave at once and changes none of them: on, they work as they did."""
    if enabled == invites_allowed():
        return
    record_admin_action(db, admin, "invites_on" if enabled else "invites_off")
    await db.flush()
    SettingsManager(settings.config_file).set_invite_settings({"enabled": enabled})
    await db.commit()
