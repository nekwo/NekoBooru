"""A small object storage on this machine that speaks S3 (not a test module itself).

It refuses, as a real one does, what is not signed for exactly what arrived.
"""
import hashlib
import re
import threading
from contextlib import contextmanager
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from urllib.parse import parse_qs, unquote, urlsplit

BUCKET, KEY_ID, SECRET = "pictures", "test-key-id", "test-storage-secret"


class FakeS3:
    def __init__(self):
        self.objects: dict[str, bytes] = {}
        self.uploads: dict[str, dict[int, bytes]] = {}
        self.requests: list[tuple[str, str]] = []
        self.broken = lambda method, key: False  # answer 500

        class Handler(_Handler):
            storage = self

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self.endpoint = f"http://127.0.0.1:{self._server.server_address[1]}"

    @contextmanager
    def in_use(self):
        """The app keeps its files here meanwhile."""
        from pydantic import SecretStr

        from app.core import settings

        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        values = {
            "s3_endpoint": self.endpoint, "s3_bucket": BUCKET, "s3_key_id": KEY_ID,
            "s3_secret": SecretStr(SECRET), "s3_prefix": "neko",
        }
        before = {name: getattr(settings, name) for name in values}
        try:
            with patch("app.media.object_storage._WAITS", (0, 0)):
                for name, value in values.items():
                    setattr(settings, name, value)
                yield self
        finally:
            for name, value in before.items():
                setattr(settings, name, value)
            self._server.shutdown()
            self._server.server_close()


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    storage: FakeS3

    def log_message(self, *_args):
        pass

    def _answer(self, status, body=b"", **headers):
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _signed_for(self, body) -> bool:
        from app.media.s3_signature import signed_headers

        given = self.headers.get("authorization", "")
        names = re.search("SignedHeaders=([^,]+)", given)[1].split(";")
        ours = signed_headers(
            self.command, f"http://{self.headers['host']}{self.path}",
            {name: self.headers[name] for name in names if name not in ("host", "x-amz-date", "x-amz-content-sha256")},
            hashlib.sha256(body).hexdigest(), key_id=KEY_ID, secret=SECRET, region="us-east-1",
            at=datetime.strptime(self.headers["x-amz-date"], "%Y%m%dT%H%M%SZ"),
        )
        return ours["authorization"] == given

    def _handle(self):
        body = self.rfile.read(int(self.headers.get("content-length") or 0))
        parts = urlsplit(self.path)
        bucket, key = unquote(parts.path).lstrip("/").split("/", 1)
        query = {name: values[0] for name, values in parse_qs(parts.query, keep_blank_values=True).items()}
        storage = self.storage
        storage.requests.append((self.command, key))
        if bucket != BUCKET or not self._signed_for(body):
            return self._answer(403, b"<Error><Code>SignatureDoesNotMatch</Code></Error>")
        if storage.broken(self.command, key):
            return self._answer(500)
        if self.command == "POST" and "uploads" in query:
            storage.uploads["up&1"] = {}
            return self._answer(200, b"<R><UploadId>up&amp;1</UploadId></R>")
        if self.command == "POST":
            sent = storage.uploads.pop(query["uploadId"])
            assert [int(number) for number in re.findall(rb"<PartNumber>(\d+)<", body)] == sorted(sent)
            storage.objects[key] = b"".join(sent[number] for number in sorted(sent))
            return self._answer(200, b"<R></R>")
        if self.command == "PUT" and "partNumber" in query:
            storage.uploads[query["uploadId"]][int(query["partNumber"])] = body
            return self._answer(200, etag=f'"part-{query["partNumber"]}"')
        if self.command == "PUT":
            storage.objects[key] = body
            return self._answer(200)
        if self.command == "DELETE":
            storage.uploads.pop(query.get("uploadId"), None)
            if not query:
                storage.objects.pop(key, None)
            return self._answer(204)
        content = storage.objects.get(key)
        if content is None:
            return self._answer(404)
        etag = f'"{hashlib.md5(content).hexdigest()}"'
        if self.headers.get("if-none-match") == etag:
            return self._answer(304, etag=etag)
        wanted = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("range", ""))
        if not wanted:
            return self._answer(200, content, etag=etag)
        first, last = int(wanted[1]), min(int(wanted[2] or len(content)), len(content) - 1)
        if first > last:
            return self._answer(416, content_range=f"bytes */{len(content)}")
        return self._answer(
            206, content[first:last + 1], etag=etag, content_range=f"bytes {first}-{last}/{len(content)}"
        )

    do_GET = do_HEAD = do_PUT = do_POST = do_DELETE = _handle  # noqa: N815 - http.server naming
