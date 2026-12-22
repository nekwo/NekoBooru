"""Copying the data folder to a new place."""
import logging
import shutil
from pathlib import Path

from ..core import SettingsManager, settings

logger = logging.getLogger(__name__)


def _copy_data_directory(old_dir: Path, new_dir: Path) -> dict:
    """
    Migrate data directory from old location to new location.
    Returns dict with migration results.
    """
    old_dir = Path(old_dir).resolve()
    new_dir = Path(new_dir).resolve()

    if old_dir == new_dir:
        return {
            "success": False,
            "message": "Source and destination directories are the same"
        }

    if not old_dir.exists():
        return {
            "success": False,
            "message": f"Source directory does not exist: {old_dir}"
        }

    if new_dir.exists() and any(new_dir.iterdir()):
        return {
            "success": False,
            "message": f"Destination directory is not empty: {new_dir}"
        }

    try:
        # Create destination directory structure
        new_dir.mkdir(parents=True, exist_ok=True)

        # Copy all contents
        copied_files = 0
        copied_dirs = 0

        for item in old_dir.iterdir():
            dest = new_dir / item.name
            if item.is_dir():
                shutil.copytree(item, dest, dirs_exist_ok=True)
                copied_dirs += 1
            else:
                shutil.copy2(item, dest)
                copied_files += 1

        return {
            "success": True,
            "message": "Successfully migrated data directory",
            "old_path": str(old_dir),
            "new_path": str(new_dir),
            "files_copied": copied_files,
            "directories_copied": copied_dirs
        }
    except Exception as e:
        logger.error(f"Migration failed: {e}")
        return {
            "success": False,
            "message": f"Migration failed: {str(e)}"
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
        if not copied["success"]:
            raise OSError(copied["message"])

    manager.set_data_dir(new_path)
    for folder in ("posts", "thumbs", "uploads"):
        (new_dir / folder).mkdir(parents=True, exist_ok=True)
    result = {"success": True, "message": "Data directory updated successfully", "new_path": new_path}
    return {**result, "migration": copied} if copied else result
