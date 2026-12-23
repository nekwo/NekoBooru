"""What somebody is told when something went wrong that nobody foresaw."""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def unexpected(doing: str, exc: BaseException) -> str:
    """Write the error into the log, and return what to answer instead of it.

    Its own text can name folders, other computers and SQL, which are not for every account.
    """
    logger.error("%s failed", doing, exc_info=exc)
    return f"{doing} failed because of a problem on the server. Its log has the details."
