"""What an account starts with, signed up or added by an admin. Admins get none of it: nothing limits them at first."""
from __future__ import annotations

from ..core import SettingsManager, settings
from ..models import User
from .permissions import set_ticks, usual_ticks


def chosen_start() -> dict:
    """The admins' choice, as the clients see it: ``{storageLimit, permissions}``. Without one all is as the
    columns have it, and no limit."""
    saved = SettingsManager(settings.config_file).get_sign_up_settings().get("newAccounts") or {}
    usual, chosen = usual_ticks(), saved.get("permissions") or {}
    return {
        "storageLimit": saved.get("storageLimit"),
        "permissions": {tick: bool(chosen.get(tick, on)) for tick, on in usual.items()},
    }


def give_start(user: User) -> None:
    """Set it on an account that is not saved yet."""
    start = chosen_start()
    user.storage_limit = start["storageLimit"]
    set_ticks(user, start["permissions"])
