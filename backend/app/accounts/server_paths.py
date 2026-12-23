"""Where the server keeps its files is for admins to know."""
from __future__ import annotations

import re
from pathlib import PurePosixPath, PureWindowsPath

from ..models import User


# A path inside a sentence, as error messages carry them. A web address is not one.
_PATH_IN_TEXT = re.compile(r"""(?:(?<![A-Za-z])[A-Za-z]:[\\/]|\\\\|(?<![\w/:.])/(?=[\w.-]+/))[^"'\r\n]*""")


def hide_server_paths(answer, user: User):
    """``answer`` as this user may see it: for a regular account every absolute path in it is None."""
    return answer if user.is_admin else _without_paths(answer)


def without_server_paths(message: str) -> str:
    """An error message of a library, for everybody to read."""
    return _PATH_IN_TEXT.sub("(server path)", message)


def _without_paths(value):
    if isinstance(value, dict):
        return {key: _without_paths(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_without_paths(item) for item in value]
    if isinstance(value, str) and (PureWindowsPath(value).drive or PurePosixPath(value).is_absolute()):
        # A drive is one letter or a network share; "https:" is neither.
        return None
    if isinstance(value, str):
        return without_server_paths(value)
    return value
