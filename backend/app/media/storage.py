"""Where a post's file is kept."""
import shutil
from pathlib import Path

from ..core import settings


def move_to_storage(source: Path, sha256: str, extension: str) -> Path:
    """Move file to content-addressable storage; a copy that is already there is kept, as it may be being read."""
    # Create subdirectory based on first 2 chars of hash
    subdir = settings.posts_dir / sha256[:2]
    subdir.mkdir(parents=True, exist_ok=True)

    dest = subdir / f"{sha256}{extension}"
    if dest.exists() and dest.stat().st_size == source.stat().st_size:
        source.unlink()
    else:
        shutil.move(str(source), str(dest))
    return dest
