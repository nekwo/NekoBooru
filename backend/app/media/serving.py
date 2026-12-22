"""Answering a request for a stored picture with as little work as possible."""
from __future__ import annotations

from pathlib import Path

from fastapi import Response


def small_file_response(path: Path, media_type: str) -> Response | None:
    """The whole file; None if there is no such file.

    Blocks, so call it in a worker thread. FileResponse streams, which for a
    thumbnail costs several trips to one.
    """
    try:
        return Response(path.read_bytes(), media_type=media_type)
    except OSError:
        return None
