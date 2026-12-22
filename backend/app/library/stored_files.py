"""A post's file: what the post records about it, its place in storage, its thumbnail."""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from pathlib import Path

from ..core import calculate_md5, calculate_sha256, settings
from ..media import create_thumbnail, get_media_info, move_to_storage
from .similarity import phash_for_media

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FileFacts:
    sha256: str
    md5: str
    extension: str
    file_size: int
    width: int | None
    height: int | None
    duration: float | None


def inspect_file(path: Path) -> FileFacts:
    extension = path.suffix.lower()
    media = get_media_info(path, extension)
    return FileFacts(
        sha256=calculate_sha256(path),
        md5=calculate_md5(path),
        extension=extension,
        file_size=path.stat().st_size,
        width=media.get("width"),
        height=media.get("height"),
        duration=media.get("duration"),
    )


def make_thumbnail(source: Path, facts: FileFacts) -> tuple[Path, str | None]:
    """Make the thumbnail beside its final place; returns its path and the file's perceptual hash."""
    thumb = _thumb_path(facts.sha256).with_name(f"{uuid.uuid4()}.jpg")
    if not create_thumbnail(source, thumb, facts.extension):
        thumb.unlink(missing_ok=True)
        logger.warning("Failed to create thumbnail for %s", source)
    return thumb, phash_for_media(source, thumb, facts.extension)


def place_file(source: Path, thumb: Path, facts: FileFacts) -> None:
    move_to_storage(source, facts.sha256, facts.extension)
    if thumb.exists():
        thumb.replace(_thumb_path(facts.sha256))


def remove_file(sha256: str, extension: str) -> None:
    for path in (
        settings.posts_dir / sha256[:2] / f"{sha256}{extension}",
        _thumb_path(sha256),
        settings.cache_dir / sha256[:2] / f"{sha256}.gif",
    ):
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:  # e.g. still being served, on Windows
            logger.warning("Could not remove %s: %s", path, exc)


def _thumb_path(sha256: str) -> Path:
    return settings.thumbs_dir / sha256[:2] / f"{sha256}.jpg"
