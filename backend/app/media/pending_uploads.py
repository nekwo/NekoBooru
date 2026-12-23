"""Uploaded files waiting to become posts: the token store."""

from __future__ import annotations

import json
import time
import uuid
from collections import OrderedDict
from pathlib import Path

from ..core import settings
from .upload_check import check_media

# In-memory store for upload tokens (maps token -> temp file path)
# In production, you might want to use Redis or a database table
upload_tokens: dict[str, Path] = {}

# A file beside the upload names the account that uploaded it and what it called the
# file, so that both are known after a restart too.
_OWNER_SUFFIX = ".owner"

# Those a post is being made of right now, and the latest ones that are used up, each with its account.
_taken: dict[str, int] = {}
_used_up: OrderedDict[str, int] = OrderedDict()
_REMEMBER_USED = 1000

# Long enough for an upload page left open over a holiday week.
ABANDONED_AFTER_SECONDS = 7 * 24 * 3600


def _owner_file(token: str) -> Path:
    return Path(settings.uploads_dir) / f"{token}{_OWNER_SUFFIX}"


def _record(token: str) -> tuple[int | None, str | None]:
    """Whose upload it is and its name; None for what is not on record."""
    try:
        record = json.loads(_owner_file(token).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, None
    # A version before this one wrote down the account alone.
    return (record["owner"], record["name"]) if isinstance(record, dict) else (record, None)


def upload_name(token: str) -> str | None:
    """What the account called the file it uploaded, if it said."""
    return _record(token)[1] if get_upload_path(token) else None


def name_as_sent(name: str | None) -> str | None:
    """A file's name as somebody sent it, fit to be kept: without folders and what cannot be shown."""
    last = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    return "".join(character for character in last if character.isprintable()).strip()[:255] or None


def own_upload_path(token: str, user_id: int) -> Path | None:
    """The file behind an upload token, for the account that uploaded it and nobody else.

    Every route that takes a token from a client asks here. None as well when
    the file is gone or its owner is not on record.
    """
    path = get_upload_path(token)
    if path is None or not path.exists():
        return None
    return path if _record(token)[0] == user_id else None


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


def accept_upload(token: str, path: Path, owner_id: int, name: str | None = None) -> Path:
    """Check a file that has arrived and remember it, and whose it is, until it becomes a post.

    Every upload that gets a token comes through here. ``name`` is what whoever sent it calls it. The file gets the
    extension of what it really is; one that is refused (MediaRefused) is
    removed. Blocks, so call it in a worker thread.
    """
    try:
        facts = check_media(path)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    path = path.replace(path.with_name(f"{token}{facts.extension}"))
    record = {"owner": owner_id, "name": name_as_sent(name)}
    _owner_file(token).write_text(json.dumps(record), encoding="utf-8")
    upload_tokens[token] = path
    return path


class UploadTaken(Exception):
    def __init__(self):
        super().__init__("This file is being saved already, or was used before. If there is no post of it, add it again.")


def take_upload(token: str, user_id: int) -> Path | None:
    """own_upload_path() for whoever uses the file up: until let_go_of_upload() nobody else can take it.

    Raises UploadTaken when somebody has, or when it is used up.
    """
    if user_id in (_taken.get(token), _used_up.get(token)):
        raise UploadTaken
    path = own_upload_path(token, user_id)
    if path is not None:
        _taken[token] = user_id
    return path


def let_go_of_upload(token: str) -> None:
    """Whoever took it is done. When its file is still there, it can be taken again."""
    user_id = _taken.pop(token)
    path = get_upload_path(token)
    if path is not None and path.exists():
        return
    remove_upload_token(token)
    _used_up[token] = user_id
    if len(_used_up) > _REMEMBER_USED:
        _used_up.popitem(last=False)


def upload_is_taken(token: str) -> bool:
    return token in _taken


def remove_upload_token(token: str):
    """Remove an upload token after processing."""
    if upload_tokens.pop(token, None):
        _owner_file(token).unlink(missing_ok=True)


def discard_upload(token: str) -> None:
    """Delete an upload nobody is to make a post of."""
    path = get_upload_path(token)
    if path is not None:
        path.unlink(missing_ok=True)
    upload_tokens.pop(token, None)
    _owner_file(token).unlink(missing_ok=True)


def uploads_of(owner_id: int) -> dict[str, Path]:
    """What this account uploaded and has not made a post of, by token. Reads the records of all of them."""
    found = {}
    for record in Path(settings.uploads_dir).glob(f"*{_OWNER_SUFFIX}"):
        path = own_upload_path(record.stem, owner_id)
        if path is not None:
            found[record.stem] = path
    return found


def remove_uploads_of(owner_id: int) -> None:
    """Delete what this account uploaded and did not make a post of."""
    for record in Path(settings.uploads_dir).glob(f"*{_OWNER_SUFFIX}"):
        try:
            if _record(record.stem)[0] != owner_id:
                continue
            upload_tokens.pop(record.stem, None)
            for path in record.parent.glob(f"{record.stem}.*"):
                path.unlink(missing_ok=True)
        except OSError:  # being read; it goes with the abandoned ones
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
