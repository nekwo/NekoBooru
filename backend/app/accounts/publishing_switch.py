"""Whether accounts here may publish boorus: one switch for the whole server, the admin's, off by default.

It sits here because every account is told; what is published is the publishing package's.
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
