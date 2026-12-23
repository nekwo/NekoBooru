"""How much of a site's answer yt-dlp may hold in memory.

It reads pages, lists of formats and packed answers whole, and in this process: one page of a
hostile site could take all the memory there is, and keep every other request waiting while
yt-dlp searches it. What it downloads in blocks passes untouched.
"""
from __future__ import annotations

import http.client
import os
import zlib

MOST_BYTES = 32 * 1024**2
# A web page or XML, which it goes through many times over: nothing else is answered meanwhile.
MOST_PAGE_BYTES = 8 * 1024**2
# One part of a stream, which goes from the disk through memory into the video.
MOST_PART_BYTES = 128 * 1024**2
_BLOCK = 256 * 1024
_BEGINNING = 512  # tells what an answer is
_GZIP, _BARE, _ZLIB = 31, -zlib.MAX_WBITS, zlib.MAX_WBITS


class AnswerTooLarge(OSError):
    """An OSError, for yt-dlp makes its own error of that."""


def limit_answers(networking, fragments) -> None:
    """Change yt-dlp's own classes: ``networking`` is its _urllib module, ``fragments`` its downloader.fragment."""
    handler = networking.HTTPHandler
    respond = handler.http_response

    def http_response(self, request, response):
        # Before anything reads: unpacking and following a redirect read it whole too.
        response.read = _whole_or_blocks(response)
        return respond(self, request, response)

    handler.http_response = handler.https_response = http_response
    handler.gz = staticmethod(lambda packed: _unpacked(packed, _GZIP))
    handler.deflate = staticmethod(_undeflated)
    # Brotli cannot be told where to stop, so it is not asked for.
    networking.brotli = None
    networking.SUPPORTED_ENCODINGS[:] = ["gzip", "deflate"]

    read_part = fragments.FragmentFD._read_fragment

    def read_fragment(self, ctx):
        part = ctx.get("fragment_filename_sanitized")
        if part and os.path.exists(part) and os.path.getsize(part) > MOST_PART_BYTES:
            raise AnswerTooLarge("One part of this video is too large.")
        return read_part(self, ctx)

    fragments.FragmentFD._read_fragment = read_fragment


def _whole_or_blocks(response: http.client.HTTPResponse):
    read, beginning = response.read, b""

    def limited(amount: int | None = None) -> bytes:
        nonlocal beginning
        if amount is not None and amount >= 0:
            block = read(amount)
            beginning = (beginning + block)[:_BEGINNING]
            return block
        _refuse_too_large(beginning, response.length or 0)
        blocks, size = [], 0
        while block := limited(_BLOCK):
            blocks.append(block)
            size += len(block)
            _refuse_too_large(beginning, size)
        if response.length:
            raise http.client.IncompleteRead(b"".join(blocks), response.length)
        return b"".join(blocks)

    return limited


def _undeflated(packed: bytes) -> bytes:
    try:
        return _unpacked(packed, _BARE)
    except zlib.error:
        return _unpacked(packed, _ZLIB)


def _unpacked(packed: bytes, kind: int) -> bytes:
    if not packed:
        return packed
    unpacking = zlib.decompressobj(kind)
    body = unpacking.decompress(packed, MOST_BYTES + 1)
    _refuse_too_large(body[:_BEGINNING], len(body))
    if not unpacking.eof:
        raise zlib.error("incomplete or truncated stream")
    return body


def _refuse_too_large(beginning: bytes, size: int) -> None:
    if size <= MOST_PAGE_BYTES:
        return
    from yt_dlp.utils import is_html

    most = MOST_PAGE_BYTES if is_html(beginning) else MOST_BYTES
    if size > most:
        raise AnswerTooLarge(f"The site's answer is larger than {most // 1024**2} MB")
