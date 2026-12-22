from __future__ import annotations

from typing import NoReturn

from fastapi import Depends

from ..core import settings, SettingsManager
from ..models import User
from .current_user import get_current_user
from .refusals import Refusal

DISABLED_MESSAGE = "Booru search is disabled on this instance. An admin can enable it in Settings."
NOT_ALLOWED_MESSAGE = "An admin has not allowed this account to use boorus."


def booru_search_enabled() -> bool:
    """The instance-wide admin switch, read from settings.json."""
    return SettingsManager(settings.config_file).get_booru_search_settings().get("enabled") is True


def booru_search_allowed(user: User) -> bool:
    """Whether ``user`` may browse boorus: the server's switch and the account's tick."""
    return bool(user.can_browse_boorus) and booru_search_enabled()


def refuse_boorus(user: User) -> NoReturn:
    message = DISABLED_MESSAGE if user.can_browse_boorus else NOT_ALLOWED_MESSAGE
    raise Refusal(403, "booru_search_disabled", message)


async def require_booru_search(current_user: User = Depends(get_current_user)) -> User:
    if not booru_search_allowed(current_user):
        refuse_boorus(current_user)
    return current_user


async def require_booru_imports(current_user: User = Depends(get_current_user)) -> User:
    """For importing one post from its own page, which the extension does with the server's switch off too."""
    if not current_user.can_browse_boorus:
        refuse_boorus(current_user)
    return current_user
