"""yt-dlp, kept to public hosts, and the cookies saved for it."""
from __future__ import annotations

import functools
import os

from ..core import settings
from .public_addresses import PrivateAddressError, check_public_url, proxy_hosts, refuse_private
from .public_proxy import public_proxy_url

_PROXY_VARIABLES = {"http_proxy", "https_proxy", "all_proxy", "no_proxy"}


@functools.cache
def _ytdlp_class():
    import yt_dlp
    from yt_dlp.downloader import external
    from yt_dlp.networking import _urllib
    from yt_dlp.networking.exceptions import RequestError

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

    class PublicPopen(external.Popen):
        """FFmpeg opens addresses itself, redirects and playlist entries too, so it gets a proxy that checks them."""

        def __init__(self, args, *remaining, env=None, **kwargs):
            if not settings.allow_private_fetch:
                env = {key: value for key, value in (env or os.environ).items() if key.lower() not in _PROXY_VARIABLES}
                env["http_proxy"] = public_proxy_url()  # FFmpeg reads this one for https too
            super().__init__(args, *remaining, env=env, **kwargs)

    external.Popen = PublicPopen

    class PublicYoutubeDL(yt_dlp.YoutubeDL):
        def build_request_director(self, handlers, preferences=None):
            # The requests library opens its own connections, past the check above.
            return super().build_request_director([rh for rh in handlers if rh.RH_KEY != "Requests"], preferences)

        def urlopen(self, req):
            try:
                check_public_url(req if isinstance(req, str) else getattr(req, "url", None) or req.full_url)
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


def cookie_file() -> str | None:
    """The cookies saved in Settings for yt-dlp, when there are any."""
    path = settings.ytdlp_cookies_file
    return str(path) if path.exists() else None


def public_youtube_dl(options: dict):
    """A YoutubeDL that keeps to public hosts. Raises ImportError when yt-dlp is not installed."""
    return _ytdlp_class()(options)
