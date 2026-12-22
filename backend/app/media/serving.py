"""Answering a request for a stored picture with as little work as possible."""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import Response

# What begins with this is asked for by an image CDN: the only stored files sent without a sign-in,
# and the only ones a cache may share between people.
CDN_PATH = "/api/media/cdn/"


def has_copy(if_none_match: str | None, etag: str) -> bool:
    """Whether the browser says it already holds this version of the file."""
    if not if_none_match:
        return False
    held = [tag.strip().removeprefix("W/") for tag in if_none_match.split(",")]
    return "*" in held or etag in held


def small_file_response(path: Path, media_type: str, cache_control: str, if_none_match: str | None) -> Response | None:
    """The whole file, or 304 if the browser has it; None if there is no such file.

    Blocks, so call it in a worker thread. FileResponse streams, which for a
    thumbnail costs several trips to one.
    """
    try:
        with open(path, "rb") as file:
            info = os.fstat(file.fileno())
            headers = {"etag": f'"{info.st_mtime_ns:x}-{info.st_size:x}"', "cache-control": cache_control}
            if has_copy(if_none_match, headers["etag"]):
                return Response(status_code=304, headers=headers)
            return Response(file.read(), media_type=media_type, headers=headers)
    except OSError:
        return None
