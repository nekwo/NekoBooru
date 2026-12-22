"""What every import from a pasted address shares: its failure, the address check, saving and naming the file."""
from __future__ import annotations

from pathlib import Path
from urllib.parse import ParseResult, urlparse

import aiofiles
import httpx

from ..accounts import BROWSE_BOORUS, DOWNLOAD_LINKS
from ..boorus import is_booru_address
from ..core import DiskFull, require_disk_room, settings
from ..media import MIME_TO_EXT, normalize_upload_extension


class ImportFailed(Exception):
    """An import that cannot go on; status_code is the HTTP status a route answers with."""

    def __init__(self, status_code: int, detail: str | dict):
        super().__init__(f"{status_code}: {detail}")
        self.status_code = status_code
        self.detail = detail


def require_room(needed: int = 0) -> None:
    """Fail the import when the disk has no room for so many more bytes."""
    try:
        require_disk_room(needed)
    except DiskFull as exc:
        raise ImportFailed(507, str(exc)) from exc


def parse_web_url(url: str) -> ParseResult:
    try:
        parsed = urlparse(url)
    except ValueError:
        parsed = None
    if parsed is None or parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ImportFailed(400, "Invalid URL")
    return parsed


def tick_for(url: str | None) -> str:
    """What an account must be allowed for the server to fetch this address for it."""
    return BROWSE_BOORUS if is_booru_address(url or "") else DOWNLOAD_LINKS


def media_extension(content_type: str | None, path: str | None) -> str | None:
    """The extension to store a file under, by its content type or else its name; None when it is not allowed."""
    mime = (content_type or "").split(";", 1)[0].strip().lower()
    extension = MIME_TO_EXT.get(mime) or normalize_upload_extension(Path(path or "").suffix)
    extension = ".jpg" if extension == ".jpeg" else extension
    return extension if extension in settings.allowed_extensions else None


def file_name(path: str, fallback: str, extension: str) -> str:
    """The name at the end of a URL path, ending in the extension the file really has."""
    name = Path(path).name or f"{fallback}{extension}"
    return name if Path(name).suffix.lower() == extension else f"{Path(name).stem}{extension}"


async def save_response(
    response: httpx.Response, path: Path, *, limit: int | None = None, too_large: str | None = None, on_bytes=None
) -> int:
    """Write the body to disk and return its size. What breaks off part way, or passes the limit, is removed."""
    limit = limit or settings.max_direct_upload_size
    declared = int(response.headers.get("content-length") or 0)
    refused = ImportFailed(413, too_large or f"The file is larger than the limit of {limit // 1024**2} MB")
    if declared > limit:
        raise refused
    require_room(declared)
    size = 0
    try:
        async with aiofiles.open(path, "wb") as out:
            async for chunk in response.aiter_bytes(256 * 1024):
                size += len(chunk)
                if size > limit:
                    raise refused
                require_room()
                await out.write(chunk)
                if on_bytes is not None:
                    on_bytes(size)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return size
