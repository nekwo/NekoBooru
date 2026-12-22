"""One file downloaded from its own address, with progress the caller can follow."""
from __future__ import annotations

import re
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

import httpx

from ..core import settings
from ..media import MIME_TO_EXT, normalize_upload_extension, register_upload
from .media_sites import download_key, is_sankaku_hotlink_placeholder, media_referer, media_user_agent, original_media_url
from .public_fetch import public_client
from .remote_files import ImportFailed, file_name, parse_web_url, save_response

# Bytes received so far for downloads a caller asked to follow. A slow source
# (Sankaku throttles video) otherwise looks exactly like a hung request.
_PROGRESS_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")
_PROGRESS_TTL_SECONDS = 600
_fetch_progress: dict[str, dict] = {}


def _follow(progress_id: str | None, total: int | None) -> dict | None:
    if not progress_id or not _PROGRESS_ID.match(progress_id):
        return None
    now = time.monotonic()
    for key in [key for key, entry in _fetch_progress.items() if now - entry["started"] > _PROGRESS_TTL_SECONDS]:
        _fetch_progress.pop(key, None)
    entry = {"received": 0, "total": total, "done": False, "started": now}
    _fetch_progress[progress_id] = entry
    return entry


def download_progress(progress_id: str) -> dict | None:
    entry = _fetch_progress.get(progress_id)
    return entry and {"received": entry["received"], "total": entry["total"], "done": entry["done"]}


# Files being downloaded right now, so a second request for the same
# one is refused rather than run alongside it.
_active_downloads: set[str] = set()


async def download_url(url: str, owner_id: int, *, referer: str | None = None, progress_id: str | None = None) -> dict:
    """Download a file and return an upload token of ``owner_id``'s for it."""
    url = original_media_url(url.strip())
    parsed = parse_web_url(url)

    # The same file twice at once is a double click, not a wish for two
    # copies; with a throttled source it also halves the speed of both.
    key = download_key(parsed)
    if key in _active_downloads:
        raise ImportFailed(409, "This file is already downloading. Wait for that import to finish.")
    _active_downloads.add(key)
    try:
        return await _download(url, parsed, owner_id, referer, progress_id)
    except ImportFailed:
        raise
    except httpx.HTTPStatusError as exc:
        raise ImportFailed(400, f"Failed to fetch URL: HTTP {exc.response.status_code}") from exc
    except httpx.RequestError as exc:
        raise ImportFailed(400, f"Failed to fetch URL: {exc}") from exc
    except Exception as exc:
        raise ImportFailed(500, f"Failed to process URL: {exc}") from exc
    finally:
        _active_downloads.discard(key)


async def _download(url: str, parsed, owner_id: int, referer: str | None, progress_id: str | None) -> dict:
    token = str(uuid.uuid4())
    # Use common browser headers to avoid blocks
    headers = {
        "User-Agent": media_user_agent(parsed.hostname),
        "Accept": "image/*,video/*,*/*",
        "Referer": media_referer(parsed.hostname, _usable_referer(referer) or f"{parsed.scheme}://{parsed.netloc}/"),
    }
    # Streamed to disk rather than held in memory, so a large video
    # neither doubles the process's footprint nor hides its progress.
    async with public_client(30.0) as client, client.stream("GET", url, headers=headers) as response:
        response.raise_for_status()
        if is_sankaku_hotlink_placeholder(response.url):
            raise ImportFailed(400, "Sankaku refused the download and sent its hotlink placeholder instead")
        extension = _extension(response.headers.get("content-type", ""), parsed.path)
        path = settings.uploads_dir / f"{token}{extension}"
        progress = _follow(progress_id, int(response.headers.get("content-length") or 0) or None)
        try:
            size = await save_response(
                response, path, on_bytes=None if progress is None else lambda received: progress.update(received=received)
            )
        finally:
            if progress is not None:
                progress["done"] = True
    register_upload(token, path, owner_id)
    return {"token": token, "filename": file_name(parsed.path, "image", extension), "size": size, "url": url}


def _usable_referer(referer: str | None) -> str | None:
    try:
        parsed = urlparse(referer or "")
    except ValueError:
        return None
    return referer if parsed.scheme in {"http", "https"} and parsed.netloc else None


def _extension(content_type: str, url_path: str) -> str:
    content_type = content_type.split(";")[0].strip()
    extension = MIME_TO_EXT.get(content_type)
    if not extension:
        extension = normalize_upload_extension(Path(url_path).suffix)
        if extension not in settings.allowed_extensions:
            raise ImportFailed(400, f"Could not determine file type. Content-Type: {content_type}")
    if extension not in settings.allowed_extensions:
        raise ImportFailed(400, f"File type {extension} not allowed. Allowed types: {settings.allowed_extensions}")
    return extension
