"""Where the server keeps its files is for admins to know."""
from __future__ import annotations

from pathlib import PurePosixPath, PureWindowsPath

from ..models import User


def hide_server_paths(answer, user: User):
    """``answer`` as this user may see it: for a regular account every absolute path in it is None."""
    return answer if user.is_admin else _without_paths(answer)


def _without_paths(value):
    if isinstance(value, dict):
        return {key: _without_paths(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_without_paths(item) for item in value]
    if isinstance(value, str) and (PureWindowsPath(value).drive or PurePosixPath(value).is_absolute()):
        # A drive is one letter or a network share; "https:" is neither.
        return None
    return value
