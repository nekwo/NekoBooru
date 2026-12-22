"""A proxy on this machine that reaches public hosts only, for programs that open addresses themselves.

FFmpeg follows redirects and playlist entries on its own, so checking the address
it was given is not enough. Sent through here, every connection it makes is checked.
"""
from __future__ import annotations

import base64
import functools
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

from .public_addresses import PrivateAddressError, check_public_url, proxy_for, refuse_private

CONNECT_TIMEOUT_SECONDS = 30


def _address(host: str, port: int) -> str:
    return f"[{host}]:{port}" if ":" in host else f"{host}:{port}"


def _pipe(source: socket.socket, target: socket.socket) -> None:
    try:
        while data := source.recv(65536):
            target.sendall(data)
    except OSError:
        pass  # Either end hung up.
    finally:
        try:
            target.shutdown(socket.SHUT_WR)
        except OSError:
            pass


class _Handler(BaseHTTPRequestHandler):
    # HTTP/1.0: one request a connection, so no request can ride on another's check.

    def log_message(self, *_args):
        pass

    def _open(self, scheme: str, host: str, port: int) -> tuple[socket.socket, str | None]:
        """A connection to the host and None, or to the proxy this machine uses for it and its sign-in header."""
        check_public_url(f"{scheme}://{_address(host, port)}")
        outer = urlsplit(proxy_for(scheme, host) or "")
        if outer.scheme == "http" and outer.hostname:
            sock = socket.create_connection((outer.hostname, outer.port or 80), CONNECT_TIMEOUT_SECONDS)
            if not outer.username:
                return sock, ""
            login = f"{unquote(outer.username)}:{unquote(outer.password or '')}"
            return sock, f"Proxy-Authorization: Basic {base64.b64encode(login.encode()).decode()}\r\n"
        sock = socket.create_connection((host, port), CONNECT_TIMEOUT_SECONDS)
        try:
            # The name may have resolved to something else this time.
            refuse_private(host, [sock.getpeername()[0]])
        except PrivateAddressError:
            sock.close()
            raise
        return sock, None

    def _relay(self, scheme: str, host: str | None, port: int, request) -> None:
        """Connect, send what ``request`` makes of ``_open``'s sign-in header, and pass on the answer."""
        try:
            if not host:
                raise ValueError("no host")
            sock, login = self._open(scheme, host, port)
        except PrivateAddressError as exc:
            return self.send_error(403, str(exc))
        except (OSError, ValueError):
            return self.send_error(502)
        with sock:
            sock.settimeout(None)
            opening = request(login)
            if opening is not None:
                sock.sendall(opening.encode("latin-1"))
            else:
                self.send_response_only(200)
                self.end_headers()
            threading.Thread(target=_pipe, args=(self.connection, sock), daemon=True).start()
            _pipe(sock, self.connection)

    def do_CONNECT(self):  # noqa: N802 - http.server naming
        target = urlsplit(f"//{self.path}")
        # An outer proxy answers the same request itself.
        self._relay(
            "https", target.hostname, target.port or 443,
            lambda login: None if login is None else f"CONNECT {self.path} HTTP/1.0\r\n{login}\r\n",
        )

    def do_GET(self):  # noqa: N802 - http.server naming
        target = urlsplit(self.path)
        if target.scheme != "http":
            return self.send_error(400)
        headers = "".join(
            f"{name}: {value}\r\n" for name, value in self.headers.items()
            if name.lower() not in {"connection", "proxy-connection", "proxy-authorization"}
        )
        path = target._replace(scheme="", netloc="").geturl() or "/"

        def request(login: str | None) -> str:
            asked = path if login is None else self.path
            return f"{self.command} {asked} HTTP/1.1\r\n{headers}{login or ''}Connection: close\r\n\r\n"

        self._relay("http", target.hostname, target.port or 80, request)

    do_HEAD = do_GET  # noqa: N815 - http.server naming


@functools.cache
def public_proxy_url() -> str:
    """The proxy's address; it starts on first use and runs as long as the server does."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, name="public-proxy", daemon=True).start()
    return f"http://127.0.0.1:{server.server_address[1]}"
