"""Which addresses the server may fetch for a user: public ones only.

Any account may ask the server to download a link. Without a check that link
could name this machine, the router or another device on the network, and the
server would hand back what it answered.

Kept free of app imports: the process yt-dlp runs in needs it, and must start quickly.
"""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit
from urllib.request import getproxies, proxy_bypass

_NAT64 = ipaddress.ip_network("64:ff9b::/96")
# Local VPN and proxy tools answer every DNS query from this range. A server in a data centre has
# none, and there it can be somebody's network.
_FAKE_DNS = ipaddress.ip_network("198.18.0.0/15")
# Counted as public, but not: what Azure tells its own machines, and what IPv6 networks used at home once.
_NOT_PUBLIC = (ipaddress.ip_network("168.63.129.16/32"), ipaddress.ip_network("fec0::/10"))


class _Strictest:
    allow_private_fetch = False
    managed = True


_settings = _Strictest


def follow_settings(settings) -> None:
    """Go by these: ``allow_private_fetch`` and ``managed`` of core's settings."""
    global _settings
    _settings = settings


def private_allowed() -> bool:
    return bool(_settings.allow_private_fetch)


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
    if ip.version == 4 and ip in _FAKE_DNS:
        return not _settings.managed
    return ip.is_global and not ip.is_multicast and not any(ip in network for network in _NOT_PUBLIC)


def refuse_private(host: str, addresses) -> None:
    if not private_allowed() and not all(_is_public(address) for address in addresses):
        raise PrivateAddressError(host)


def proxy_for(scheme: str, host: str) -> str | None:
    proxies = getproxies()
    proxy = proxies.get(scheme) or proxies.get("all")
    return proxy if proxy and not proxy_bypass(host) else None


def proxy_hosts() -> set[str | None]:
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
