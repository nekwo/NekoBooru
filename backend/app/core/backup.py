from __future__ import annotations

import logging
import sqlite3
import threading
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from .config import settings
from .database import get_engine
from .disk_room import require_disk_room

logger = logging.getLogger(__name__)

_UPGRADE_LABEL = "before-upgrade"
# What a copy was made for, by how its name begins. Each kind keeps its own newest, so that one
# never pushes out another: any account that may tag has copies made.
_KINDS = {_UPGRADE_LABEL: "upgrade", "pre-autotag": "job", "pre-apply-job": "job"}
_KEEP = {"upgrade": 3, "job": 10, "by hand": 10}
# Beside those, the newest of each of the last days that have one: ten small jobs of one account
# would otherwise push out every older copy.
_KEEP_DAYS = {"job": 7}
# The previous copy of the app waits two minutes for the next one, and most of that may go into loading.
_AHEAD_SECONDS = 30


@dataclass
class _CopyAhead:
    """A copy made while others could still write, and the connection that tells whether they did."""

    part: Path
    connection: sqlite3.Connection
    version: int

    def is_the_present_database(self) -> bool:
        return _data_version(self.connection) == self.version


_ahead: _CopyAhead | None = None


def backups_dir() -> Path:
    d = settings.data_dir / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


async def create_backup(label: str = "auto", *, prune: bool = True) -> Path:
    """Snapshot the SQLite database to ``data/backups`` and return the path.

    Uses ``VACUUM INTO``, which produces a single consistent, compacted copy of
    a live (WAL) database without the ``-wal``/``-shm`` sidecars and without
    holding a long write lock. Runs under AUTOCOMMIT because VACUUM cannot run
    inside an open transaction. ``prune=False`` leaves the older backups alone.
    """
    dest = _new_copy(label)
    safe = str(dest).replace("'", "''")
    async with get_engine().connect() as conn:
        conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
        try:
            await conn.execute(text(f"VACUUM INTO '{safe}'"))
        except SQLAlchemyError:
            dest.unlink(missing_ok=True)  # the part a full disk had room for
            raise
    logger.info("Created database backup: %s", dest)
    if prune:
        _prune_old_backups(_kind(dest))
    return dest


def _new_copy(label: str) -> Path:
    label = "".join(c if c.isalnum() or c in "-_" else "-" for c in (label or "auto")) or "auto"
    # Microseconds too: VACUUM INTO refuses an existing file, so two backups in
    # the same second (a job started right after another) must not collide.
    return backups_dir() / f"nekobooru-{label}-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}.db"


async def backup_before_job(label: str) -> None:
    """Copy the database before a job changes many posts.

    Every job gets its own copy: going back to an older one would also undo what others did since.
    Raises DiskFull when the copy would take the room the server itself needs.
    """
    require_disk_room(settings.database_path.stat().st_size)
    await create_backup(label)


async def backup_before_upgrade() -> Path:
    """Copy the database before a newer version changes its tables.

    Raises RuntimeError when that fails; the start must stop then, with the database as it was.
    """
    try:
        copy = _take_copy_ahead() or await create_backup(_UPGRADE_LABEL, prune=False)
    except (OSError, sqlite3.Error, SQLAlchemyError) as exc:
        raise _no_copy(exc) from exc
    _prune_old_backups("upgrade")
    return copy


def backup_ahead_of_upgrade() -> None:
    """Make that copy already while the previous version still runs, so that nobody has to wait for it.

    backup_before_upgrade() uses it if the database is still the same then, and makes another one if not.
    Raises RuntimeError as that does. A copy that takes long is given up, and made when it is needed.
    """
    global _ahead
    connection = None
    try:
        for left_over in backups_dir().glob(f"nekobooru-{_UPGRADE_LABEL}-*.part"):
            left_over.unlink()
        part = _new_copy(_UPGRADE_LABEL).with_suffix(".part")  # not a backup until it is known to be complete
        connection = sqlite3.connect(settings.database_path, isolation_level=None, check_same_thread=False)
        version = _data_version(connection)
        too_long = threading.Timer(_AHEAD_SECONDS, connection.interrupt)
        too_long.start()
        try:
            connection.execute("VACUUM INTO ?", (str(part),))
        except sqlite3.Error as exc:
            part.unlink(missing_ok=True)
            if str(exc) != "interrupted":
                raise
            logger.info("Copying the database takes long, so it is done after the previous version has stopped")
        else:
            _ahead, connection = _CopyAhead(part, connection, version), None
        finally:
            too_long.cancel()
    except (OSError, sqlite3.Error) as exc:
        raise _no_copy(exc) from exc
    finally:
        if connection is not None:
            connection.close()


def _take_copy_ahead() -> Path | None:
    global _ahead
    ahead, _ahead = _ahead, None
    if ahead is None:
        return None
    try:
        complete = ahead.is_the_present_database()
    finally:
        ahead.connection.close()
    if not complete:
        ahead.part.unlink()
        return None
    logger.info("Created database backup while the previous version was running: %s", ahead.part.with_suffix(".db"))
    return ahead.part.rename(ahead.part.with_suffix(".db"))


def _data_version(connection: sqlite3.Connection) -> int:
    """Another number than before once any other connection, also one of another process, has written."""
    return connection.execute("PRAGMA data_version").fetchone()[0]


def _no_copy(exc: Exception) -> RuntimeError:
    size = settings.database_path.stat().st_size / 1024**2
    return RuntimeError(
        "NekoBooru did not start. This version changes the database, and the copy it makes first failed: "
        f"{getattr(exc, 'orig', None) or exc}. The database was not changed. The copy needs up to {size:.0f} MB "
        f"in {settings.data_dir / 'backups'}. Make room there or fix the problem, then start again."
    )


def _kind(copy: Path) -> str:
    return next((kind for label, kind in _KINDS.items() if copy.name.startswith(f"nekobooru-{label}-")), "by hand")


def _prune_old_backups(kind: str) -> None:
    files = sorted(
        (path for path in backups_dir().glob("nekobooru-*.db") if _kind(path) == kind),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    newest_of_day: dict[date, Path] = {}
    for path in files:
        newest_of_day.setdefault(date.fromtimestamp(path.stat().st_mtime), path)
    kept = {*files[:_KEEP[kind]], *list(newest_of_day.values())[:_KEEP_DAYS.get(kind, 0)]}
    for old in files:
        if old in kept:
            continue
        try:
            old.unlink()
        except OSError as exc:  # noqa: BLE001
            logger.warning("Could not prune old backup %s: %s", old, exc)
