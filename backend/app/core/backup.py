from __future__ import annotations

import logging
import time
from datetime import datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from .config import settings
from .database import get_engine

logger = logging.getLogger(__name__)

_UPGRADE_LABEL = "before-upgrade"
# What a copy was made for, by how its name begins. Each kind keeps its own newest, so that one
# never pushes out another: any account that may tag has copies made.
_KINDS = {_UPGRADE_LABEL: "upgrade", "pre-autotag": "job", "pre-apply-job": "job"}
_KEEP = {"upgrade": 3, "job": 10, "by hand": 10}
# A job goes without a copy of its own while the last job's is this young, in seconds.
_JOB_COPY_LASTS = 3600
_last_job_copy: tuple[Path, float] | None = None  # only one known to be whole: made since the start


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
    label = "".join(c if c.isalnum() or c in "-_" else "-" for c in (label or "auto")) or "auto"
    # Microseconds too: VACUUM INTO refuses an existing file, so two backups in
    # the same second (a job started right after another) must not collide.
    dest = backups_dir() / f"nekobooru-{label}-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}.db"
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


async def backup_before_job(label: str) -> None:
    """Copy the database before a job changes many posts, unless another job did so just before."""
    global _last_job_copy
    if _last_job_copy and _last_job_copy[0].exists() and time.monotonic() - _last_job_copy[1] < _JOB_COPY_LASTS:
        return
    _last_job_copy = (await create_backup(label), time.monotonic())


async def backup_before_upgrade() -> Path:
    """Copy the database before a newer version changes its tables.

    Raises RuntimeError when that fails; the start must stop then, with the database as it was.
    """
    try:
        copy = await create_backup(_UPGRADE_LABEL, prune=False)
    except (OSError, SQLAlchemyError) as exc:
        size = settings.database_path.stat().st_size / 1024**2
        raise RuntimeError(
            "NekoBooru did not start. This version changes the database, and the copy it makes first failed: "
            f"{getattr(exc, 'orig', None) or exc}. The database was not changed. The copy needs up to {size:.0f} MB "
            f"in {settings.data_dir / 'backups'}. Make room there or fix the problem, then start again."
        ) from exc
    _prune_old_backups("upgrade")
    return copy


def _kind(copy: Path) -> str:
    return next((kind for label, kind in _KINDS.items() if copy.name.startswith(f"nekobooru-{label}-")), "by hand")


def _prune_old_backups(kind: str) -> None:
    files = sorted(
        (path for path in backups_dir().glob("nekobooru-*.db") if _kind(path) == kind),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for old in files[_KEEP[kind]:]:
        try:
            old.unlink()
        except OSError as exc:  # noqa: BLE001
            logger.warning("Could not prune old backup %s: %s", old, exc)
