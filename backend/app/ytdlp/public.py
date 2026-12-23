"""yt-dlp, kept to public hosts and to small answers."""
from __future__ import annotations

import functools
import os

from ..public_addresses import PrivateAddressError, check_public_url, private_allowed, proxy_hosts, refuse_private
from ..public_proxy import public_proxy_url
from .answers import limit_answers

# How yt-dlp may connect: only this handler, over these, opens its connections through the check below.
_HANDLER, _SCHEMES = "Urllib", ("http:", "https:", "data:")
_PROXY_VARIABLES = {"http_proxy", "https_proxy", "all_proxy", "no_proxy"}


@functools.cache
def _ytdlp_class(single_file_only: tuple[str, ...]):
    import yt_dlp
    from yt_dlp.downloader import external, fragment
    from yt_dlp.networking import _urllib
    from yt_dlp.networking.exceptions import RequestError
    from yt_dlp.postprocessor.ffmpeg import FFmpegPostProcessor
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
            if not private_allowed():
                env = {key: value for key, value in (env or os.environ).items() if key.lower() not in _PROXY_VARIABLES}
                env["http_proxy"] = public_proxy_url()  # FFmpeg reads this one for https too
            super().__init__(args, *remaining, env=env, **kwargs)

    external.Popen = PublicPopen

    # Joining and repairing what was downloaded: what the site called a video may be a playlist.
    run_ffmpeg, read_metadata = FFmpegPostProcessor.real_run_ffmpeg, FFmpegPostProcessor.get_metadata_object

    def run_on_single_files(self, inputs, outputs, **kwargs):
        return run_ffmpeg(self, [(path, [*single_file_only, *options]) for path, options in inputs], outputs, **kwargs)

    FFmpegPostProcessor.real_run_ffmpeg = run_on_single_files
    FFmpegPostProcessor.get_metadata_object = lambda self, path, opts=(): read_metadata(self, path, [*single_file_only, *opts])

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


def public_youtube_dl(options: dict, single_file_only: list[str]):
    """A YoutubeDL that keeps to public hosts. ``single_file_only``: how FFmpeg is told to open no other file."""
    return _ytdlp_class(tuple(single_file_only))(options)
