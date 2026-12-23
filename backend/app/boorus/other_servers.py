"""Asking another NekoBooru: the only place that sends a request to one.

The address comes from a user, and whoever answers may be anybody. Only public hosts are
asked, over HTTPS, and a redirect is followed on the same host alone. How long an answer
may take and how large it may be is limited here; what it says is checked in
other_answers.py.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import zlib
from dataclasses import dataclass, field

import httpx

from ..accounts import Refusal
from ..core import APP_VERSION, public_client, settings
from .outbound import cool_down, retry_after, seconds_left

logger = logging.getLogger(__name__)

BOORU_NAME = re.compile(r"[a-z0-9-]{3,40}")
_BOORU_PATH = re.compile(rf"/b/({BOORU_NAME.pattern})(?:/.*)?")
_INVITE_CODE = re.compile(r"[A-Za-z0-9_-]{20,100}")

_API = "/api/public/v1"
_MOST_BYTES = 5 * 1024**2
_SECONDS = 10
_FILE_TIMEOUT = httpx.Timeout(30, connect=10, pool=30)
_MOST_REDIRECTS = 3
# How long one that does not answer is left alone.
_FAILED_SECONDS = 30
_HEADERS = {"User-Agent": f"NekoBooru/{APP_VERSION}"}

_client: httpx.AsyncClient | None = None
_client_loop: asyncio.AbstractEventLoop | None = None
# Those being left alone because they did not answer, not because they asked for it.
_failed: set[str] = set()


class AddressWrong(Refusal):
    def __init__(self, message: str = "This is not the address of a booru. It looks like https://example.org/b/name."):
        super().__init__(422, "booru_address_wrong", message)


class BooruGone(Refusal):
    """The server answers, but has no such booru, or does not let this account see it any more."""

    def __init__(self, message: str = "This booru is not there, or no longer open to you."):
        super().__init__(404, "booru_gone", message)


class BooruUnreachable(Refusal):
    def __init__(self, message: str = "The server of this booru does not answer."):
        super().__init__(502, "booru_unreachable", message)


class BooruBusy(Refusal):
    def __init__(self, seconds: float):
        super().__init__(
            503, "booru_busy", "The server of this booru asks to slow down.", retry_after=max(1, math.ceil(seconds))
        )


@dataclass(frozen=True)
class Place:
    """Something another server lets out, and what it takes to ask for it."""

    origin: str  # https://example.org
    path: str = ""  # below its public API
    token: str | None = field(default=None, repr=False)

    @property
    def host(self) -> str:
        return self.origin.partition("://")[2]


@dataclass(frozen=True)
class BooruAddress:
    """The public address of a booru."""

    origin: str
    name: str

    def __str__(self) -> str:
        return f"{self.origin}/b/{self.name}"

    @property
    def place(self) -> Place:
        return Place(self.origin, f"/boorus/{self.name}")


@dataclass(frozen=True)
class InviteLink:
    origin: str
    code: str = field(repr=False)


def read_address(text: str) -> BooruAddress | InviteLink:
    """What somebody pasted: the address of a booru, or of a page in it, or an invite link. Raises AddressWrong."""
    url = _web_url(text)
    booru = _BOORU_PATH.fullmatch(url.path)
    if booru:
        return BooruAddress(_origin_of(url), booru[1])
    if url.path.rstrip("/") == "/invite" and _INVITE_CODE.fullmatch(url.fragment):
        return InviteLink(_origin_of(url), url.fragment)
    raise AddressWrong()


def read_booru_address(text: str) -> BooruAddress:
    address = read_address(text)
    if isinstance(address, InviteLink):
        raise AddressWrong()
    return address


def read_server_address(text: str) -> str:
    """The origin of a server somebody named, whatever page of it was pasted."""
    return _origin_of(_web_url(text))


async def ask(place: Place, path: str = "", params: dict | None = None, *, send: dict | None = None) -> dict:
    """The JSON object it answers. ``send`` is posted. Raises one of the refusals above, or bad_search."""
    _refuse_while_left_alone(place.origin)
    try:
        status, headers, body = await asyncio.wait_for(_exchange(place, path, params, send), _SECONDS)
    except httpx.PoolTimeout as exc:  # ours are all in use
        raise BooruBusy(_SECONDS) from exc
    except (httpx.HTTPError, asyncio.TimeoutError) as exc:
        raise _did_not_answer(place.origin, exc) from exc
    if status in (429, 503):
        raise _slowed_down(place.origin, headers.get("retry-after"))
    if status in (401, 404, 410):
        raise BooruGone()
    if status >= 500:
        raise _did_not_answer(place.origin, f"HTTP {status}")
    try:
        answer = await asyncio.to_thread(json.loads, body)
    except (ValueError, RecursionError):
        answer = None
    if not isinstance(answer, dict):
        raise BooruUnreachable("What answers at this address is not a NekoBooru.")
    if status >= 400:
        raise Refused(status, answer)
    if status != 200:
        raise BooruUnreachable("What answers at this address is not a NekoBooru.")
    return answer


class Refused(Exception):
    """The other server understood the question and says no; ``code`` and ``message`` are its own words."""

    def __init__(self, status: int, answer: dict):
        detail = answer.get("detail")
        detail = detail if isinstance(detail, dict) else {}
        super().__init__(f"HTTP {status}")
        self.status = status
        self.code, self.message = (str(detail.get(key) or "")[:300] for key in ("code", "message"))


async def open_file(place: Place, path: str, byte_range: str | None = None) -> httpx.Response:
    """A picture or video, its body not read yet; the caller closes it. Raises like ask()."""
    _refuse_while_left_alone(place.origin)
    # As it is stored, so that a part of it is a part of the file.
    headers = {"Accept-Encoding": "identity", **({"Range": byte_range} if byte_range else {})}
    try:
        response = await _send(place, path, None, None, headers, _FILE_TIMEOUT)
    except httpx.PoolTimeout as exc:
        raise BooruBusy(_SECONDS) from exc
    except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
        raise _did_not_answer(place.origin, exc) from exc
    except httpx.HTTPError as exc:  # one file can take long to be made ready there
        raise BooruUnreachable("The server of this booru does not send this file.") from exc
    if response.status_code in (200, 206) and response.headers.get("content-encoding", "identity") == "identity":
        return response
    await response.aclose()
    if response.status_code == 429:
        raise _slowed_down(place.origin, response.headers.get("retry-after"))
    if response.status_code == 503:  # this file alone may not be ready
        raise BooruBusy(retry_after(response.headers.get("retry-after")) or _SECONDS)
    if response.status_code in (401, 404, 410):
        raise BooruGone("This file is no longer there.")
    raise BooruUnreachable("The server of this booru does not send this file.")


async def close_other_servers() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
    _client = None


def _web_url(text: str) -> httpx.URL:
    text = text.strip()
    try:
        url = httpx.URL(text if "://" in text else f"https://{text}")
    except (httpx.InvalidURL, ValueError) as exc:
        raise AddressWrong() from exc
    if url.scheme not in ("http", "https") or not url.host or url.userinfo:
        raise AddressWrong()
    return url


def _origin_of(url: httpx.URL) -> str:
    scheme = "http" if url.scheme == "http" and settings.allow_private_fetch else "https"
    return f"{scheme}://{url.netloc.decode('ascii')}"


async def _exchange(
    place: Place, path: str, params: dict | None, send: dict | None
) -> tuple[int, httpx.Headers, bytes]:
    response = await _send(place, path, params, send, {"Accept-Encoding": "gzip"}, _SECONDS)
    try:
        body = b""
        async for chunk in response.aiter_raw():
            body += chunk
            if len(body) > _MOST_BYTES:
                raise httpx.DecodingError("the answer is too large")
        encoding = response.headers.get("content-encoding", "identity").lower()
        if encoding == "gzip":
            body = _unpacked(body)
        elif encoding != "identity":
            raise httpx.DecodingError(f"packed as {encoding[:20]}")
        return response.status_code, response.headers, body
    finally:
        await response.aclose()


def _unpacked(packed: bytes) -> bytes:
    """Never more than a little past the limit, however much is packed into it."""
    try:
        body = zlib.decompressobj(31).decompress(packed, _MOST_BYTES + 1)
    except zlib.error as exc:
        raise httpx.DecodingError("damaged") from exc
    if len(body) > _MOST_BYTES:
        raise httpx.DecodingError("the answer is too large")
    return body


async def _send(
    place: Place, path: str, params: dict | None, send: dict | None, headers: dict, timeout: float | httpx.Timeout
) -> httpx.Response:
    client = _shared_client()
    url = httpx.URL(f"{place.origin}{_API}{place.path}{path}", params=params)
    headers = {**_HEADERS, **headers, **({"Authorization": f"Bearer {place.token}"} if place.token else {})}
    for _ in range(1 + _MOST_REDIRECTS):
        request = client.build_request("GET" if send is None else "POST", url, json=send, headers=headers, timeout=timeout)
        response = await client.send(request, stream=True)
        if not response.has_redirect_location:
            return response
        await response.aclose()
        url = url.join(response.headers["location"])
        if send is not None or (url.scheme, url.netloc) != (request.url.scheme, request.url.netloc):
            raise BooruUnreachable("This address leads to another one. Use the one your browser shows there.")
    raise httpx.TooManyRedirects("too many redirects", request=request)


def _shared_client() -> httpx.AsyncClient:
    """One for all, for making one takes long. Another event loop needs its own."""
    global _client, _client_loop
    loop = asyncio.get_running_loop()
    if _client is None or _client.is_closed or _client_loop is not loop:
        _client, _client_loop = public_client(_SECONDS, follow_redirects=False, connections=64), loop
    return _client


def _refuse_while_left_alone(origin: str) -> None:
    seconds = seconds_left(origin)
    if not seconds:
        _failed.discard(origin)
    elif origin in _failed:
        raise BooruUnreachable()
    else:
        raise BooruBusy(seconds)


def _did_not_answer(origin: str, why: object) -> BooruUnreachable:
    _failed.intersection_update([left_alone for left_alone in _failed if seconds_left(left_alone)])
    _failed.add(origin)
    cool_down(origin, _FAILED_SECONDS, f"did not answer ({why})")
    return BooruUnreachable()


def _slowed_down(origin: str, wait: str | None) -> BooruBusy:
    _failed.discard(origin)
    cool_down(origin, retry_after(wait))
    return BooruBusy(seconds_left(origin))
