"""Which one-off data repairs a database has had.

They are bits of ``PRAGMA user_version``, 0 in a new file. That is stored in the
database itself, so a restored older copy is repaired again.
"""
from __future__ import annotations

USAGE_RECOUNTED = 1
SIZES_UPRIGHT = 2
THUMBNAILS_BARE = 4
VIDEOS_LISTED = 8
ANALYSIS_WORDS_SPACED = 16


def _repairs(conn) -> int:
    return conn.exec_driver_sql("PRAGMA user_version").scalar()


def data_repair_done(conn, repair: int) -> bool:
    return bool(_repairs(conn) & repair)


def mark_data_repair_done(conn, repair: int) -> None:
    conn.exec_driver_sql(f"PRAGMA user_version = {_repairs(conn) | repair}")
