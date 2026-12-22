"""Fetching the addresses users paste, from public hosts only.

Any account may ask the server to download a link. Without a check that link
could name this machine, the router or another device on the network, and the
server would hand back what it answered. Redirects are checked like the first
address, and the connection itself is checked too, because a name may resolve
to something else the second time.
"""
from __future__ import annotations

import asyncio
import functools
import ipaddress
import os
import socket
from urllib.parse import urlsplit
from urllib.request import getproxies, proxy_bypass

import httpcore
import httpx

from ..core import settings

_NAT64 = ipaddress.ip_network("64:ff9b::/96")
# Local VPN and proxy tools answer every DNS query from this range.
_FAKE_DNS = ipaddress.ip_network("198.18.0.0/15")

_PROXY_VARIABLES = {"http_proxy", "https_proxy", "all_proxy", "no_proxy"}

_test_transport: httpx.AsyncBaseTransport | None = None  # tests swap in an httpx.MockTransport


class PrivateAddressError(OSError):
    def __init__(self, host: str):
        super().__init__(f"{host} is not a public address, so the server will not fetch from it")


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%", 1)[0])
    if ip.version == 6:
        inner = ip.ipv4_mapped or ip.sixtofour
        if ip in _NAT64:
            inner = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
        ip = inner or ip
    return (ip.is_global and not ip.is_multicast) or (ip.version == 4 and ip in _FAKE_DNS)


def refuse_private(host: str, addresses) -> None:
    if not settings.allow_private_fetch and not all(_is_public(address) for address in addresses):
        raise PrivateAddressError(host)


def proxy_for(scheme: str, host: str) -> str | None:
    proxies = getproxies()
    proxy = proxies.get(scheme) or proxies.get("all")
    return proxy if proxy and not proxy_bypass(host) else None


def _proxy_hosts() -> set[str | None]:
    """The proxies this machine is set to use, which are often on it."""
    return {
        urlsplit(address if "://" in address else f"//{address}").hostname
        for name, address in getproxies().items() if name != "no"
    }


def check_public_url(url: str) -> None:
    """Raise PrivateAddressError when the URL's host is on this machine or its network."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    try:
        found = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        return  # The connection fails by itself, or a proxy knows the name.
    refuse_private(host, [entry[4][0] for entry in found])


class _PublicBackend(httpcore.AsyncNetworkBackend):
    """Checks the address a connection really reached before anything is sent over it."""

    def __init__(self):
        self._backend = httpcore.AnyIOBackend()

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        stream = await self._backend.connect_tcp(host, port, timeout, local_address, socket_options)
        try:
            refuse_private(host, [stream.get_extra_info("server_addr")[0]])
        except PrivateAddressError as exc:
            await stream.aclose()
            raise httpcore.ConnectError(str(exc)) from exc
        return stream

    async def sleep(self, seconds):
        await self._backend.sleep(seconds)


class _PublicTransport(httpx.AsyncBaseTransport):
    """httpx calls this once per hop, so a redirect is checked like the first address."""

    def __init__(self):
        self._transports: dict[str | None, httpx.AsyncHTTPTransport] = {}

    def _transport(self, proxy: str | None) -> httpx.AsyncHTTPTransport:
        if proxy not in self._transports:
            transport = httpx.AsyncHTTPTransport(proxy=proxy)
            if proxy is None:
                transport._pool = httpcore.AsyncConnectionPool(
                    ssl_context=httpx.create_ssl_context(), network_backend=_PublicBackend()
                )
            self._transports[proxy] = transport
        return self._transports[proxy]

    async def handle_async_request(self, request):
        try:
            await asyncio.to_thread(check_public_url, str(request.url))
        except PrivateAddressError as exc:
            raise httpx.ConnectError(str(exc), request=request) from exc
        transport = self._transport(proxy_for(request.url.scheme, request.url.host))
        return await transport.handle_async_request(request)

    async def aclose(self):
        for transport in self._transports.values():
            await transport.aclose()


def public_client(timeout: float | httpx.Timeout) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=_test_transport or _PublicTransport(), follow_redirects=True, timeout=timeout
    )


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
            if address[0] not in _proxy_hosts():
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
                from .public_proxy import public_proxy_url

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
