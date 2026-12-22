"""Copying the data folder to a new place."""
import logging
import shutil
from pathlib import Path

logger = logging.getLogger(__name__)


def migrate_data_directory(old_dir: Path, new_dir: Path) -> dict:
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
            "message": f"Successfully migrated data directory",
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
