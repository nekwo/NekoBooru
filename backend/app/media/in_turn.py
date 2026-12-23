"""Taking turns at what decodes a file somebody sent: looking a video over, and making a thumbnail.

A small file can hold a picture that takes gigabytes once it is decoded, so only so much of
that happens at once, whoever asks. An upload waits for its turn; it is never refused.
"""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

from PIL import Image

from ..core import FairSlots
from .file_types import VIDEO_EXTENSIONS

_Result = TypeVar("_Result")

# The WebP decoder holds four whole copies of a picture, those of the others about one of 4 bytes.
_BYTES_PER_PIXEL, _WEBP_BYTES_PER_PIXEL = 5, 16
# Next to every picture is a usual one: a JPEG or PNG of up to 53 megapixels, a WebP of up to 16.
_USUAL_BYTES = 256 * 1024**2
_pictures = FairSlots(4, each=3)
_huge_pictures = FairSlots(1)
_videos = FairSlots(2, each=1)


async def checked_in_turn(user_id: int, path: Path, check: Callable[..., _Result], *args) -> _Result:
    """``check(*args)`` in a worker thread, which looks over the file at ``path`` with check_media().

    For a picture that reads a few bytes and waits for nobody.
    """
    if path.suffix.lower() not in VIDEO_EXTENSIONS:
        return await asyncio.to_thread(check, *args)
    async with _videos.turn(user_id):
        return await asyncio.to_thread(check, *args)


async def decoded_in_turn(user_id: int, path: Path, work: Callable[..., _Result], *args) -> _Result:
    """``work(*args)`` in a worker thread, which decodes the checked file at ``path``.

    To be awaited without a turn of these already, and without holding the database.
    """
    async with (await asyncio.to_thread(_turns_for, path)).turn(user_id):
        return await asyncio.to_thread(work, *args)


def _turns_for(path: Path) -> FairSlots:
    if path.suffix.lower() in VIDEO_EXTENSIONS:
        return _videos
    try:
        with Image.open(path) as img:
            takes = img.width * img.height * (_WEBP_BYTES_PER_PIXEL if img.format == "WEBP" else _BYTES_PER_PIXEL)
            return _huge_pictures if takes > _USUAL_BYTES else _pictures
    except Exception:  # noqa: BLE001 - whatever is wrong with it, the work itself finds out
        return _pictures
