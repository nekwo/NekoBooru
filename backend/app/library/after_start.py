"""What the app does for a library in the background after a start."""
from __future__ import annotations

import logging

from .content_md5 import backfill_md5s
from .leaving import remove_leaving_accounts
from .upright_sizes import correct_turned_posts

logger = logging.getLogger(__name__)


async def run_backfill() -> None:
    """Finish removing deleted accounts, and bring posts an older version stored up to date."""
    for bring_up_to_date in (remove_leaving_accounts, correct_turned_posts, backfill_md5s):
        try:
            await bring_up_to_date()
        except Exception as exc:  # noqa: BLE001 - background courtesy; retried next start
            logger.warning("Backfill stopped in %s: %s", bring_up_to_date.__name__, exc)
