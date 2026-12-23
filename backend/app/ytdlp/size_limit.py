"""How much one yt-dlp download may bring, whichever way it downloads."""
from __future__ import annotations

# FFmpeg stops by itself a little past the limit, and says nothing; the finished file is then too large.
_PAST = 1024 * 1024


class TooLarge(Exception):
    """The download turned out to be larger than it may be."""


class SizeLimit:
    def __init__(self, most: int):
        self._most = most
        # Video and audio arrive as separate files, each counting from zero.
        self._arrived: dict[str, int] = {}
        # For yt-dlp: what it has FFmpeg download reports nothing until it is done.
        self.options = {"external_downloader_args": {"ffmpeg_o": ["-fs", str(most + _PAST)]}}

    def check_announced(self, info: dict) -> None:
        """By what the site says of the formats that were chosen, if it does."""
        self._check(sum(int(part.get("filesize") or 0) for part in info.get("requested_formats") or [info]))

    def arrived(self, data: dict) -> int:
        """The bytes there are by now, from what yt-dlp gives its ``progress_hooks``."""
        self._arrived[str(data.get("tmpfilename") or data.get("filename") or "")] = int(data.get("downloaded_bytes") or 0)
        size = sum(self._arrived.values())
        self._check(size)
        return size

    def _check(self, size: int) -> None:
        if size > self._most:
            raise TooLarge()
