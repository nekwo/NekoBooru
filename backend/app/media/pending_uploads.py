"""Uploaded files waiting to become posts: the token store."""

from __future__ import annotations

import time
import uuid
from pathlib import Path

from ..core import settings
from .upload_check import check_media

# In-memory store for upload tokens (maps token -> temp file path)
# In production, you might want to use Redis or a database table
upload_tokens: dict[str, Path] = {}

# A file beside the upload names the account that uploaded it, so that is known
# after a restart too.
_OWNER_SUFFIX = ".owner"

# Long enough for an upload page left open over a holiday week.
ABANDONED_AFTER_SECONDS = 7 * 24 * 3600


def _owner_file(token: str) -> Path:
    return Path(settings.uploads_dir) / f"{token}{_OWNER_SUFFIX}"


def own_upload_path(token: str, user_id: int) -> Path | None:
    """The file behind an upload token, for the account that uploaded it and nobody else.

    Every route that takes a token from a client asks here. None as well when
    the file is gone or its owner is not on record.
    """
    path = get_upload_path(token)
    if path is None or not path.exists():
        return None
    try:
        owner = _owner_file(token).read_text(encoding="ascii")
    except (OSError, ValueError):
        return None
    return path if owner == str(user_id) else None


def get_upload_path(token: str) -> Path | None:
    """Get the temporary file path for an upload token, whoever uploaded it.

    ``upload_tokens`` is in-process, so a restart — a crash, an update, the dev
    server reloading on a file change — drops every pending token and the user
    sees "Invalid or expired content token" even though their file uploaded
    fine and is still sitting on disk. The temp file is named after the token,
    so recover it from the filesystem when the map has no entry.
    """
    path = upload_tokens.get(token)
    if path:
        return path

    # The token reaches the glob below, so only accept the UUIDs upload_file()
    # issues; anything else could try to escape the uploads directory.
    try:
        uuid.UUID(str(token))
    except (AttributeError, TypeError, ValueError):
        return None

    uploads_dir = Path(settings.uploads_dir)
    if not uploads_dir.is_dir():
        return None
    recovered = next(
        (item for item in uploads_dir.glob(f"{token}.*") if item.suffix != _OWNER_SUFFIX and item.is_file()), None
    )
    if recovered:
        upload_tokens[token] = recovered
    return recovered


def accept_upload(token: str, path: Path, owner_id: int) -> Path:
    """Check a file that has arrived and remember it, and whose it is, until it becomes a post.

    Every upload that gets a token comes through here. The file gets the
    extension of what it really is; one that is refused (MediaRefused) is
    removed. Blocks, so call it in a worker thread.
    """
    try:
        facts = check_media(path)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    path = path.replace(path.with_name(f"{token}{facts.extension}"))
    _owner_file(token).write_text(str(owner_id), encoding="ascii")
    upload_tokens[token] = path
    return path


def remove_upload_token(token: str):
    """Remove an upload token after processing."""
    if upload_tokens.pop(token, None):
        _owner_file(token).unlink(missing_ok=True)


def remove_uploads_of(owner_id: int) -> None:
    """Delete what this account uploaded and did not make a post of."""
    for record in Path(settings.uploads_dir).glob(f"*{_OWNER_SUFFIX}"):
        try:
            if record.read_text(encoding="ascii") != str(owner_id):
                continue
            upload_tokens.pop(record.stem, None)
            for path in record.parent.glob(f"{record.stem}.*"):
                path.unlink(missing_ok=True)
        except (OSError, ValueError):  # being read; it goes with the abandoned ones
            continue


def remove_abandoned_uploads() -> int:
    """Delete uploads nobody turned into a post for ABANDONED_AFTER_SECONDS; returns how many went."""
    uploads_dir = Path(settings.uploads_dir)
    files: dict[str, list[Path]] = {}
    for path in uploads_dir.iterdir() if uploads_dir.is_dir() else ():
        token = path.name.split(".", 1)[0]
        try:
            uuid.UUID(token)  # every upload is named after its token; anything else is not ours to delete
        except ValueError:
            continue
        files.setdefault(token, []).append(path)

    oldest = time.time() - ABANDONED_AFTER_SECONDS
    removed = 0
    for token, paths in files.items():
        try:
            if max(_arrived(path) for path in paths) > oldest:
                continue
            for path in paths:
                path.unlink()
        except OSError:  # being read, or just now made into a post
            continue
        upload_tokens.pop(token, None)
        removed += 1
    return removed


def _arrived(path: Path) -> float:
    # Not the date of change alone: yt-dlp gives a file the date its site published it.
    stat = path.stat()
    return max(stat.st_mtime, stat.st_ctime)
