"""Uploaded files waiting to become posts: the token store and file-type naming."""

from __future__ import annotations

import uuid
from pathlib import Path

from ..core import settings

# Mapping of content-type to extension
MIME_TO_EXT = {
    'image/jpeg': '.jpg',
    'image/jfif': '.jpg',
    'image/png': '.png',
    'image/gif': '.gif',
    'image/webp': '.webp',
    'video/webm': '.webm',
    'video/mp4': '.mp4',
}

# In-memory store for upload tokens (maps token -> temp file path)
# In production, you might want to use Redis or a database table
upload_tokens: dict[str, Path] = {}


def normalize_upload_extension(extension: str) -> str:
    """Map browser/OS JPEG variants to the app's canonical stored extension."""
    ext = (extension or "").lower()
    if ext == ".jfif":
        return ".jpg"
    return ext


def get_upload_path(token: str) -> Path | None:
    """Get the temporary file path for an upload token.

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
    recovered = next((item for item in uploads_dir.glob(f"{token}.*") if item.is_file()), None)
    if recovered:
        upload_tokens[token] = recovered
    return recovered


def register_upload(token: str, path: Path) -> None:
    """Remember where an upload's file is until it becomes a post."""
    upload_tokens[token] = path


def remove_upload_token(token: str):
    """Remove an upload token after processing."""
    upload_tokens.pop(token, None)
