"""yt-dlp, kept to public hosts, and the cookies saved for it."""
from __future__ import annotations

import functools
import io
import os

from ..core import (
    PrivateAddressError,
    SettingsManager,
    async_session,
    check_public_url,
    proxy_hosts,
    public_proxy_url,
    refuse_private,
    settings,
)
from ..media import SINGLE_FILE_ONLY
from ..models import User
from ..process_limits import limit_memory
from .ytdlp_answers import limit_answers

# How long an FFmpeg that yt-dlp starts may take: a long broadcast downloads slowly.
TOOL_SECONDS = 6 * 3600
# How yt-dlp may connect: only this handler, over these, opens its connections through the check below.
_HANDLER, _SCHEMES = "Urllib", ("http:", "https:", "data:")
_PROXY_VARIABLES = {"http_proxy", "https_proxy", "all_proxy", "no_proxy"}


@functools.cache
def _ytdlp_class():
    import yt_dlp
    from yt_dlp.downloader import external, fragment
    from yt_dlp.networking import _urllib
    from yt_dlp.networking.exceptions import RequestError
    from yt_dlp.postprocessor import ffmpeg as postprocessor
    from yt_dlp.utils import sanitize_url

    connect = _urllib.create_connection

    def create_connection(address, *args, **kwargs):
        sock = connect(address, *args, **kwargs)
        try:
            if address[0] not in proxy_hosts():
                refuse_private(address[0], [sock.getpeername()[0]])
        except PrivateAddressError:
            sock.close()
            raise
        return sock

    _urllib.create_connection = create_connection
    limit_answers(_urllib, fragment)

    class PublicPopen(external.Popen):
        """FFmpeg opens addresses itself, redirects and playlist entries too, so it gets a proxy that checks them."""

        def __init__(self, args, *remaining, env=None, **kwargs):
            if not settings.allow_private_fetch:
                env = {key: value for key, value in (env or os.environ).items() if key.lower() not in _PROXY_VARIABLES}
                env["http_proxy"] = public_proxy_url()  # FFmpeg reads this one for https too
            super().__init__(args, *remaining, env=env, **kwargs)
            limit_memory(self, settings.media_tool_memory_mb)

        def wait(self, timeout=None):
            return super().wait(timeout or TOOL_SECONDS)

    external.Popen = PublicPopen

    class LimitedPopen(postprocessor.Popen):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            limit_memory(self, settings.media_tool_memory_mb)

        @classmethod
        def run(cls, *args, timeout=None, **kwargs):
            return super().run(*args, timeout=timeout or TOOL_SECONDS, **kwargs)

    postprocessor.Popen = LimitedPopen

    # Joining and repairing what was downloaded: what the site called a video may be a playlist.
    FFmpegPostProcessor = postprocessor.FFmpegPostProcessor
    run_ffmpeg, read_metadata = FFmpegPostProcessor.real_run_ffmpeg, FFmpegPostProcessor.get_metadata_object

    def run_on_single_files(self, inputs, outputs, **kwargs):
        return run_ffmpeg(self, [(path, [*SINGLE_FILE_ONLY, *options]) for path, options in inputs], outputs, **kwargs)

    FFmpegPostProcessor.real_run_ffmpeg = run_on_single_files
    FFmpegPostProcessor.get_metadata_object = lambda self, path, opts=(): read_metadata(self, path, [*SINGLE_FILE_ONLY, *opts])

    class PublicYoutubeDL(yt_dlp.YoutubeDL):
        def build_request_director(self, handlers, preferences=None):
            return super().build_request_director([rh for rh in handlers if rh.RH_KEY == _HANDLER], preferences)

        def urlopen(self, req):
            url = sanitize_url(req if isinstance(req, str) else getattr(req, "url", None) or req.full_url)
            if not url.lower().startswith(_SCHEMES):
                raise RequestError(f"Addresses that begin with {url.partition(':')[0][:20]}: are not fetched")
            try:
                check_public_url(url)
            except PrivateAddressError as exc:
                raise RequestError(str(exc)) from exc
            return super().urlopen(req)

        def dl(self, name, info, subtitle=False, test=False):
            # FFmpeg may do the download. Its proxy covers http and https; this is all there is for rtmp and ftp.
            for part in info.get("requested_formats") or [info]:
                if part.get("url"):
                    check_public_url(part["url"])
            return super().dl(name, info, subtitle, test)

    return PublicYoutubeDL


async def saved_cookies(owner_id: int) -> str | None:
    """The cookies saved in Settings, when there are any and this account's downloads may use them.

    They are somebody's login: with them an account sees what that login does.
    """
    path = settings.ytdlp_cookies_file
    if not path.exists():
        return None
    if not SettingsManager(settings.config_file).ytdlp_cookies_for_everyone():
        async with async_session() as db:
            user = await db.get(User, owner_id)
        if user is None or not user.is_admin:
            return None
    return path.read_text(encoding="utf-8", errors="replace")


def with_cookies(cookies: str | None) -> dict:
    """The options for it. yt-dlp writes what it has at the end back to where it read, so it only gets a copy."""
    return {"cookiefile": io.StringIO(cookies)} if cookies else {}


def public_youtube_dl(options: dict):
    """A YoutubeDL that keeps to public hosts. Raises ImportError when yt-dlp is not installed."""
    return _ytdlp_class()(options)
