"""Uses a running server as a person would, over HTTP. For try-image.sh; needs nothing but Python.

    check.py first <address> <setup code> <video>   a new server: first account, a picture, a video
    check.py again <address> <setup code> <video>   the same one after a restart: all of it is still there
"""
from __future__ import annotations

import json
import struct
import sys
import urllib.error
import urllib.request
import uuid
import zlib
from pathlib import Path

ACCOUNT = {"username": "container-check", "password": "only-for-this-check"}


def main() -> None:
    step, address, setup_code, video = sys.argv[1:]
    server = Server(address)
    if step == "first":
        first(server, setup_code, Path(video))
    server.token = server.json("POST", "/api/auth/token-login", ACCOUNT)["token"]
    everything_is_there(server)


def first(server: Server, setup_code: str, video: Path) -> None:
    expect("asks for the setup code", server.json("GET", "/api/auth/status")["setupCodeNeeded"], True)
    status, _, answer = server.ask("POST", "/api/auth/bootstrap-admin", {**ACCOUNT, "setupCode": "wrong"})
    expect("refuses a wrong setup code", (status, json.loads(answer)["detail"]["code"]), (403, "setup_code_wrong"))
    server.json("POST", "/api/auth/bootstrap-admin", {**ACCOUNT, "setupCode": setup_code})

    server.token = server.json("POST", "/api/auth/token-login", ACCOUNT)["token"]
    for name, content in (("picture.png", png(64, 48)), ("video.mp4", video.read_bytes())):
        token = server.json("POST", "/api/uploads", file=(name, content))["token"]
        server.json("POST", "/api/posts", {"contentToken": token, "tags": ["container_check"], "autoTag": False})
        print(f"ok: added {name}")


def everything_is_there(server: Server) -> None:
    found = server.json("GET", "/api/posts?q=container_check")
    posts = found if isinstance(found, list) else found["results"]
    expect("has both posts", sorted(post["extension"] for post in posts), [".mp4", ".png"])
    for post in posts:
        expect(f"knows the size of the {post['extension']}", (post["width"], post["height"]), (64, 48))
        status, kind, thumbnail = server.ask("GET", post["thumbUrl"])
        expect(f"has its thumbnail, made by {'FFmpeg' if post['duration'] else 'Pillow'}", (status, kind), (200, "image/jpeg"))
        expect("which is a JPEG", thumbnail[:2], b"\xff\xd8")
        expect("has the file itself", server.ask("GET", post["contentUrl"])[0], 200)
    page, kind, _ = server.ask("GET", "/")
    expect("serves the web app", (page, kind.split(";")[0]), (200, "text/html"))


def expect(what: str, found, wanted) -> None:
    if found != wanted:
        sys.exit(f"FAILED: {what}: got {found!r}, wanted {wanted!r}")
    print(f"ok: {what}")


def png(width: int, height: int) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = b"".join(b"\0" + bytes((x * 4 % 256, y * 5 % 256, 90)[c] for x in range(width) for c in range(3)) for y in range(height))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


class Server:
    def __init__(self, address: str):
        self.address = address.rstrip("/")
        self.token = ""

    def ask(self, method: str, path: str, body: dict | None = None, file: tuple[str, bytes] | None = None):
        """The status, the content type and the body of the answer."""
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        elif file is not None:
            mark = uuid.uuid4().hex
            headers["Content-Type"] = f"multipart/form-data; boundary={mark}"
            start = f'--{mark}\r\nContent-Disposition: form-data; name="content"; filename="{file[0]}"\r\n\r\n'
            data = start.encode() + file[1] + f"\r\n--{mark}--\r\n".encode()
        request = urllib.request.Request(self.address + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=60) as answer:
                return answer.status, answer.headers.get("Content-Type", ""), answer.read()
        except urllib.error.HTTPError as refused:
            return refused.code, refused.headers.get("Content-Type", ""), refused.read()

    def json(self, method: str, path: str, body: dict | None = None, file: tuple[str, bytes] | None = None):
        status, _, answer = self.ask(method, path, body, file)
        if status >= 300:
            sys.exit(f"FAILED: {method} {path} answered {status}: {answer[:500]!r}")
        return json.loads(answer)


if __name__ == "__main__":
    main()
