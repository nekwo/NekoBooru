"""A post's file: what the post records about it, its place in storage, its thumbnail."""
from __future__ import annotations

import logging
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


def store_file(source: Path, facts: FileFacts) -> tuple[Path, str | None]:
    """Move the file into storage and make its thumbnail; returns its new path and perceptual hash."""
    stored = move_to_storage(source, facts.sha256, facts.extension)
    thumb = settings.thumbs_dir / facts.sha256[:2] / f"{facts.sha256}.jpg"
    if not create_thumbnail(stored, thumb, facts.extension):
        logger.warning("Failed to create thumbnail for %s", stored)
    return stored, phash_for_media(stored, thumb, facts.extension)
