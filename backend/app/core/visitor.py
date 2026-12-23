"""Who is at the other end of a request.

The only place that decides whether a proxy is believed about it. The launchers switch
off uvicorn's own answer (``proxy_headers=False``), which believes anything on this machine.
"""
from __future__ import annotations

from ipaddress import IPv4Address, IPv6Address, ip_address, ip_network

from starlette.requests import HTTPConnection

from .config import parse_networks, settings

# How a proxy says whom it speaks for.
_FORWARDING_HEADERS = ("x-forwarded-for", "forwarded", "x-real-ip", "cf-connecting-ip")


def visitor_address(request: HTTPConnection) -> str:
    """The visitor's own address; behind a proxy in ``NEKO_TRUSTED_PROXIES``, the one it names.

    Each proxy adds whom it heard from at the end of X-Forwarded-For, so it is read
    backwards for as long as the one who wrote an entry is trusted. What stands before
    that may be made up.
    """
    address = _peer(request)
    if address is None:
        return request.client.host if request.client else ""
    for entry in reversed(",".join(request.headers.getlist("x-forwarded-for")).split(",")):
        heard_from = _address(_without_port(entry)) if _is_trusted(address) else None
        if heard_from is None:
            break
        address = heard_from
    return str(address)


def visitor_network(request: HTTPConnection) -> str:
    """Whom to count as one visitor. With IPv6 that is a /64, as every connection gets a whole one."""
    address = visitor_address(request)
    if isinstance(_address(address), IPv6Address):
        return str(ip_network(f"{address}/64", strict=False))
    return address


def came_over_https(request: HTTPConnection) -> bool:
    """Whether the visitor's side of the connection is HTTPS, also when a trusted proxy ends it."""
    if request.scope.get("scheme") in {"https", "wss"}:
        return True
    said = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    return said in {"https", "wss"} and _is_trusted(_peer(request))


def address_asked(request: HTTPConnection) -> str:
    """This server's address as the visitor used it, such as https://example.org. Only for telling that same visitor."""
    return f"{'https' if came_over_https(request) else 'http'}://{request.headers.get('host', '')}"


def came_through_a_proxy(request: HTTPConnection) -> bool:
    """Whether someone else may be asking through whoever is connected, trusted or not."""
    return any(header in request.headers for header in _FORWARDING_HEADERS) or _is_trusted(_peer(request))


def called_from_this_machine(request: HTTPConnection) -> bool:
    """A program on this computer itself, not a proxy here that lets others in."""
    peer = _peer(request)
    return peer is not None and peer.is_loopback and not came_through_a_proxy(request)


def bound_to_loopback() -> bool:
    """Whether only this computer can connect to the server."""
    host = settings.host.strip().lower()
    address = _address(host)
    return host == "localhost" or (address is not None and address.is_loopback)


def _peer(request: HTTPConnection) -> IPv4Address | IPv6Address | None:
    return _address(request.client.host) if request.client else None


def _is_trusted(address: IPv4Address | IPv6Address | None) -> bool:
    return address is not None and any(address in network for network in parse_networks(settings.trusted_proxies))


def _address(text: str) -> IPv4Address | IPv6Address | None:
    try:
        found = ip_address(text.strip().partition("%")[0])
    except ValueError:
        return None
    # A server listening on IPv6 too sees 10.0.0.1 as ::ffff:10.0.0.1.
    return getattr(found, "ipv4_mapped", None) or found


def _without_port(entry: str) -> str:
    entry = entry.strip()
    if entry.startswith("["):
        return entry[1:].partition("]")[0]
    return entry.partition(":")[0] if entry.count(":") == 1 else entry
