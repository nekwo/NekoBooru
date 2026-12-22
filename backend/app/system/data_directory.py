"""Moving the library to another data folder: copying the present one there and saving the new path."""
import logging
import shutil
import sqlite3
import threading
from contextlib import closing
from pathlib import Path

from ..core import SettingsManager, settings

logger = logging.getLogger(__name__)

_copying = threading.Lock()


def _copy_data_directory(old_dir: Path, new_dir: Path) -> dict:
    """Copy everything in ``old_dir``. What an unfinished copy wrote is removed again.

    The server keeps running meanwhile, so the database goes through SQLite's own
    backup: its file and the ``-wal`` beside it, copied one by one, may not match.
    """
    old_dir, new_dir = old_dir.resolve(), new_dir.resolve()
    if new_dir.is_relative_to(old_dir):
        raise ValueError("The new folder is inside the present data folder")
    if new_dir.exists() and any(new_dir.iterdir()):
        raise ValueError(f"Destination directory is not empty: {new_dir}")
    if not _copying.acquire(blocking=False):
        raise ValueError("The data folder is already being copied")
    try:
        new_dir.mkdir(parents=True, exist_ok=True)
        database = settings.database_path
        if database.exists():
            with closing(sqlite3.connect(database)) as source, closing(sqlite3.connect(new_dir / database.name)) as copy:
                source.backup(copy)
        live = {database.name, f"{database.name}-wal", f"{database.name}-shm"}
        files, folders = 0, 0
        for item in old_dir.iterdir():
            if item.is_dir():
                shutil.copytree(item, new_dir / item.name)
                folders += 1
            elif item.name not in live:
                shutil.copy2(item, new_dir)
                files += 1
    except Exception as exc:
        logger.exception("Copying the data folder failed")
        for item in new_dir.iterdir() if new_dir.exists() else ():
            shutil.rmtree(item, ignore_errors=True) if item.is_dir() else item.unlink(missing_ok=True)
        raise OSError(f"Migration failed: {exc}") from exc
    finally:
        _copying.release()
    return {
        "success": True,
        "message": "Successfully migrated data directory",
        "old_path": str(old_dir),
        "new_path": str(new_dir),
        "files_copied": files + database.exists(),
        "directories_copied": folders,
    }


def change_data_directory(raw_path: str, migrate: bool) -> dict:
    """Save a new data folder. When the present one would stay behind, say so unless ``migrate`` copies it.

    Raises ValueError for a folder that cannot be used and OSError when the copy fails.
    """
    manager = SettingsManager(settings.config_file)
    new_path = manager.normalize_path(raw_path)
    new_dir, old_dir = Path(new_path), settings.data_dir
    if not new_dir.parent.exists():
        raise ValueError(f"Parent directory does not exist: {new_dir.parent}")

    copied = None
    if old_dir.exists() and old_dir != new_dir:
        if not migrate:
            return {
                "needs_migration": True,
                "old_path": str(old_dir),
                "new_path": new_path,
                "message": "Data directory exists at old location. Set migrate=true to migrate data.",
            }
        copied = _copy_data_directory(old_dir, new_dir)

    manager.set_data_dir(new_path)
    for folder in ("posts", "thumbs", "uploads"):
        (new_dir / folder).mkdir(parents=True, exist_ok=True)
    result = {"success": True, "message": "Data directory updated successfully", "new_path": new_path}
    return {**result, "migration": copied} if copied else result
