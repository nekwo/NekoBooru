"""Where a post's file is kept."""
import shutil
from pathlib import Path

from ..core import settings


def move_to_storage(source: Path, sha256: str, extension: str) -> Path:
    """Move file to content-addressable storage."""
    # Create subdirectory based on first 2 chars of hash
    subdir = settings.posts_dir / sha256[:2]
    subdir.mkdir(parents=True, exist_ok=True)

    dest = subdir / f"{sha256}{extension}"
    shutil.move(str(source), str(dest))
    return dest
