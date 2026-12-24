import asyncio
import hashlib
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, patch

ADMIN = {"username": "admin", "password": "correct horse battery staple"}
MEMBER = {"username": "bob", "password": "hunter2222"}
CREDENTIALS = ("10", "secret-key")


class FakeResponse:
    def __init__(self, status_code=200, payload=None, *, body=None, headers=None):
        import json

        self.status_code = status_code
        self.headers = {key.lower(): value for key, value in (headers or {}).items()}
        self.content = body if body is not None else json.dumps(payload).encode()

    def json(self):
        import json

        return json.loads(self.content)


class FakeClient:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.calls = []
        self.headers = None

    def __call__(self, *, headers, timeout, follow_redirects):
        self.headers = headers
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False

    async def get(self, url, *, params):
        self.calls.append((url, params))
        if self.error:
            raise self.error
        return self.response


class BooruSearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls._env_keys = [
            "NEKO_CONFIG_DIR",
            "NEKO_CONFIG_FILE",
            "NEKO_DATA_DIR",
            "NEKO_LOGS_DIR",
            "NEKO_MODELS_DIR",
            "NEKO_RUNTIMES_DIR",
            "NEKO_CACHE_DIR",
        ]
        cls._previous_env = {key: os.environ.get(key) for key in cls._env_keys}
        tmp_root = Path(cls.tmp.name)
        os.environ["NEKO_CONFIG_DIR"] = str(tmp_root / "config")
        os.environ["NEKO_CONFIG_FILE"] = str(tmp_root / "config" / "settings.json")
        os.environ["NEKO_DATA_DIR"] = str(tmp_root / "data")
        os.environ["NEKO_LOGS_DIR"] = str(tmp_root / "logs")
        os.environ["NEKO_MODELS_DIR"] = str(tmp_root / "models")
        os.environ["NEKO_RUNTIMES_DIR"] = str(tmp_root / "runtimes")
        os.environ["NEKO_CACHE_DIR"] = str(tmp_root / "cache")
        backend_path = str(Path(__file__).resolve().parents[1] / "backend")
        if backend_path not in sys.path:
            sys.path.insert(0, backend_path)

        from fastapi.testclient import TestClient
        from app.core.database import reset_engine_for_tests
        from app.main import app

        reset_engine_for_tests()

        cls.admin = TestClient(app)
        cls.admin.__enter__()
        assert cls.admin.post("/api/auth/bootstrap-admin", json=ADMIN).status_code == 200
        assert cls.admin.post("/api/auth/login", json=ADMIN).status_code == 200
        created = cls.admin.post("/api/auth/users", json=MEMBER)
        assert created.status_code == 200, created.text
        cls.member = TestClient(app)
        assert cls.member.post("/api/auth/login", json=MEMBER).status_code == 200
        me = cls.admin.get("/api/auth/me").json()
        cls.admin_id = me["id"]
        cls.member_id = created.json()["id"]
        cls.posts = cls._seed_library()

    @classmethod
    def tearDownClass(cls):
        cls.admin.put("/api/settings/booru-search", json={"enabled": False})
        cls.admin.__exit__(None, None, None)
        from app.core import get_engine

        asyncio.run(get_engine().dispose())
        for key, value in cls._previous_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        cls.tmp.cleanup()

    # Files imported from one booru, for matching another booru's copy by MD5.
    SEED_MD5S = {"a_danbooru": "d" * 32, "a_sankaku_deleted": "f" * 32, "b_e621": "e" * 32, "b_danbooru": "d" * 32}

    sha256s = {}

    @classmethod
    def _seed_library(cls) -> dict:
        from app.core import async_session
        from app.models import Post, Tag
        from app.models import PostTag

        rows = [
            ("a_danbooru", cls.admin_id, ["danbooru_1"], False),
            ("a_danbooru_copy", cls.admin_id, ["danbooru_1"], False),
            ("a_sankaku_deleted", cls.admin_id, ["sankaku_abc"], True),
            ("a_sankaku_mixed", cls.admin_id, ["sankaku_zjrmd0qxwad"], False),
            ("b_e621", cls.member_id, ["e621_5"], False),
            ("b_danbooru", cls.member_id, [], False),
        ]

        async def _seed():
            ids = {}
            async with async_session() as session:
                tags = {}
                for label, owner_id, tag_names, deleted in rows:
                    digest = hashlib.sha256(f"{label}-{time.time_ns()}".encode()).hexdigest()
                    post = Post(
                        sha256=digest,
                        filename=f"{label}.png",
                        extension=".png",
                        file_size=1,
                        owner_id=owner_id,
                        deleted_at=datetime.utcnow() if deleted else None,
                        md5=cls.SEED_MD5S.get(label),
                        original_sha256="c" * 64 if label == "a_danbooru" else None,
                        original_md5="9" * 32 if label == "a_danbooru" else None,
                    )
                    session.add(post)
                    await session.flush()
                    ids[label] = post.id
                    cls.sha256s[label] = digest
                    for name in tag_names:
                        tag = tags.get((owner_id, name))
                        if tag is None:
                            tag = Tag(name=name, owner_id=owner_id)
                            session.add(tag)
                            await session.flush()
                            tags[(owner_id, name)] = tag
                        await session.execute(PostTag.insert().values(post_id=post.id, tag_id=tag.id))
                await session.commit()
            return ids

        return asyncio.run(_seed())

    def setUp(self):
        from app.boorus import gelbooru, search

        gelbooru._tag_category_cache.clear()
        search._safebooru_count_cache.clear()
        self._switch(True)

    def _switch(self, enabled: bool):
        resp = self.admin.put("/api/settings/booru-search", json={"enabled": enabled})
        self.assertEqual(resp.status_code, 200, resp.text)

    def _assert_coded(self, resp, status, code):
        self.assertEqual(resp.status_code, status, resp.text)
        self.assertEqual(resp.json()["detail"]["code"], code)

    # ------------------------------------------------------------------
    # Gate
    # ------------------------------------------------------------------

    def test_gate_blocks_every_route_but_status(self):
        self._switch(False)
        fetch = AsyncMock(return_value={"post": []})
        with patch("app.boorus.search.fetch_json", fetch):
            for client in (self.admin, self.member):
                self._assert_coded(client.get("/api/booru-search/gelbooru?tags=x"), 403, "booru_search_disabled")
                self._assert_coded(client.get("/api/booru-search/safebooru"), 403, "booru_search_disabled")
                self._assert_coded(
                    client.post("/api/booru-search/in-library", json={"keys": ["danbooru:1"]}),
                    403,
                    "booru_search_disabled",
                )
                self._assert_coded(
                    client.post("/api/booru-search/gelbooru-categories", json={"tags": ["solo"]}),
                    403,
                    "booru_search_disabled",
                )
                self._assert_coded(
                    client.get(
                        "/api/booru-search/gelbooru-media", params={"url": "https://img4.gelbooru.com/thumbnails/a.jpg"}
                    ),
                    403,
                    "booru_search_disabled",
                )
                status = client.get("/api/booru-search/status")
                self.assertEqual(status.status_code, 200)
                self.assertIs(status.json()["enabled"], False)
        fetch.assert_not_awaited()

    def test_status_reports_capability_and_gelbooru_key(self):
        from app.boorus import dapi

        with patch.object(dapi, "gelbooru_credentials", return_value=CREDENTIALS):
            body = self.member.get("/api/booru-search/status").json()
        self.assertEqual(body, {
            "enabled": True,
            "gelbooruConfigured": True,
            "sources": ["danbooru", "e621", "sankaku", "gelbooru", "safebooru"],
        })
        with patch.object(dapi, "gelbooru_credentials", return_value=None):
            self.assertIs(self.member.get("/api/booru-search/status").json()["gelbooruConfigured"], False)

    def test_routes_need_a_login(self):
        from fastapi.testclient import TestClient
        from app.main import app

        anonymous = TestClient(app)
        self.assertEqual(anonymous.get("/api/booru-search/status").status_code, 401)
        self.assertEqual(anonymous.get("/api/booru-search/gelbooru").status_code, 401)
        self.assertEqual(anonymous.get("/api/booru-search/gelbooru-media", params={"url": "x"}).status_code, 401)

    # ------------------------------------------------------------------
    # Relays
    # ------------------------------------------------------------------

    def test_gelbooru_relay_passes_params_and_raw_rows(self):
        from app.boorus import dapi, search

        rows = [{"id": 3, "tags": "cat_ears solo", "file_url": "https://img3.gelbooru.com/3.png"}, {"id": 2}]
        client = FakeClient(FakeResponse(200, {"@attributes": {"limit": 42, "offset": 84, "count": 12345}, "post": rows}))
        with patch.object(dapi, "gelbooru_credentials", return_value=CREDENTIALS), patch.object(
            search.httpx, "AsyncClient", client
        ):
            resp = self.member.get(
                "/api/booru-search/gelbooru",
                params={"page": 3, "limit": 42, "tags": " cat_ears   rating:general "},
            )
        self.assertEqual(resp.status_code, 200, resp.text)
        self.assertEqual(resp.json(), {"site": "gelbooru", "page": 3, "limit": 42, "total": 12345, "posts": rows})
        url, params = client.calls[0]
        self.assertEqual(url, "https://gelbooru.com/index.php")
        self.assertEqual(params["pid"], 2)
        self.assertEqual(params["limit"], 42)
        self.assertEqual(params["tags"], "cat_ears rating:general")
        self.assertEqual((params["page"], params["s"], params["q"], params["json"]), ("dapi", "post", "index", 1))
        self.assertEqual((params["user_id"], params["api_key"]), CREDENTIALS)
        self.assertNotIn("secret-key", resp.text)

    def test_gelbooru_relay_single_post_and_empty_pages(self):
        from app.boorus import dapi, search

        with patch.object(dapi, "gelbooru_credentials", return_value=CREDENTIALS):
            with patch.object(search, "fetch_json", AsyncMock(return_value={"post": {"id": 9}})):
                single = self.member.get("/api/booru-search/gelbooru").json()
            with patch.object(search, "fetch_json", AsyncMock(return_value={"@attributes": {"count": 0}})):
                empty = self.member.get("/api/booru-search/gelbooru").json()
        self.assertEqual(single["posts"], [{"id": 9}])
        self.assertIsNone(single["total"])
        self.assertEqual((single["page"], single["limit"]), (1, 42))
        self.assertEqual(empty["posts"], [])
        self.assertEqual(empty["total"], 0)

    def test_relay_reports_what_the_site_answered(self):
        import httpx
        from email.utils import formatdate
        from app.boorus import dapi, search

        with patch.object(dapi, "gelbooru_credentials", return_value=None):
            resp = self.member.get("/api/booru-search/gelbooru?tags=x")
        self._assert_coded(resp, 400, "gelbooru_credentials_missing")
        self.assertIn("Settings", resp.json()["detail"]["message"])

        in_two_minutes = formatdate(time.time() + 120, usegmt=True)
        for site, client, status, code, message, retry_after in (
            ("gelbooru", FakeClient(FakeResponse(401, {})), 400, "gelbooru_credentials_missing", "rejected the saved API", None),
            ("safebooru", FakeClient(FakeResponse(403, {})), 502, "upstream_error", "HTTP 403", None),
            ("gelbooru", FakeClient(FakeResponse(429, {}, headers={"Retry-After": "12.2"})), 429, "upstream_throttled", "429", (13, 13)),
            ("gelbooru", FakeClient(FakeResponse(429, {}, headers={"Retry-After": in_two_minutes})), 429, "upstream_throttled", "429", (100, 121)),
            ("gelbooru", FakeClient(FakeResponse(429, {}, headers={"Retry-After": "soon"})), 429, "upstream_throttled", "429", (60, 60)),
            ("safebooru", FakeClient(FakeResponse(503, {})), 429, "upstream_throttled", "503", (60, 60)),
            ("gelbooru", FakeClient(FakeResponse(500, {})), 502, "upstream_error", "HTTP 500", None),
            ("gelbooru", FakeClient(FakeResponse(200, body=b"<html>")), 502, "upstream_error", "HTTP 200", None),
            ("gelbooru", FakeClient(error=httpx.ConnectError("down")), 502, "upstream_error", "could not be reached", None),
            ("gelbooru", FakeClient(error=httpx.ReadTimeout("slow")), 502, "upstream_error", "responding too slowly", None),
        ):
            with self.subTest(site=site, message=message, retry_after=retry_after), patch.object(
                dapi, "gelbooru_credentials", return_value=CREDENTIALS
            ), patch.object(search.httpx, "AsyncClient", client):
                resp = self.member.get(f"/api/booru-search/{site}?tags=x")
                self._assert_coded(resp, status, code)
                self.assertIn(message, resp.json()["detail"]["message"])
                self.assertNotIn(CREDENTIALS[1], resp.text)
                self.assertTrue(client.headers["User-Agent"].startswith("NekoBooru/"))
                if retry_after:
                    self.assertTrue(retry_after[0] <= resp.json()["detail"]["retryAfter"] <= retry_after[1])
                    self.assertEqual(resp.headers["retry-after"], str(resp.json()["detail"]["retryAfter"]))

    def test_relay_rejects_bad_parameters(self):
        from app.boorus import dapi, search

        fetch = AsyncMock(return_value=[])
        with patch.object(dapi, "gelbooru_credentials", return_value=CREDENTIALS), patch.object(
            search, "fetch_json", fetch
        ), patch.object(search, "_safebooru_total", AsyncMock(return_value=None)):
            for query in ("page=0", "page=501", "limit=0", "limit=101", f"tags={'a' * 501}"):
                for site in ("gelbooru", "safebooru"):
                    resp = self.member.get(f"/api/booru-search/{site}?{query}")
                    self.assertEqual(resp.status_code, 400, (site, query, resp.text))
                    self.assertIsInstance(resp.json()["detail"], str)
            ok = self.member.get("/api/booru-search/safebooru", params={"page": 500, "limit": 100})
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(fetch.await_count, 1)

    def test_safebooru_relay_passes_bare_arrays(self):
        from app.boorus import search

        rows = [{"id": 7, "hash": "abc", "tags": "1girl solo"}]
        client = FakeClient(FakeResponse(200, rows))
        count = patch.object(search, "_safebooru_total", AsyncMock(return_value=None))
        count.start()
        self.addCleanup(count.stop)
        with patch.object(search.httpx, "AsyncClient", client):
            resp = self.member.get("/api/booru-search/safebooru", params={"tags": "1girl  solo", "page": 2, "limit": 42})
        self.assertEqual(resp.json(), {"site": "safebooru", "page": 2, "limit": 42, "total": None, "posts": rows})
        url, params = client.calls[0]
        self.assertEqual(url, "https://safebooru.org/index.php")
        self.assertEqual((params["tags"], params["pid"], params["limit"]), ("1girl solo", 1, 42))
        self.assertNotIn("api_key", params)
        self.assertNotIn("user_id", params)

        # A search with no results is an empty body.
        for body in (b"  ", b'{"post": []}', b'"nothing"'):
            client = FakeClient(FakeResponse(200, body=body))
            with patch.object(search.httpx, "AsyncClient", client):
                answer = self.member.get("/api/booru-search/safebooru").json()
            # Both dapi sites default to their own 42-post page.
            self.assertEqual((answer["posts"], answer["page"], answer["limit"]), ([], 1, 42))
            self.assertEqual((client.calls[0][1]["pid"], client.calls[0][1]["limit"]), (0, 42))

    def test_safebooru_total_comes_from_the_cached_xml_count(self):
        from app.boorus import search

        xml = b'<?xml version="1.0" encoding="UTF-8"?><posts count="8243" offset="0"></posts>'
        client = FakeClient(FakeResponse(200, body=xml))
        page = AsyncMock(return_value=[{"id": 1}])
        with patch.object(search, "fetch_json", page), patch.object(search.httpx, "AsyncClient", client):
            first = self.member.get("/api/booru-search/safebooru", params={"tags": " cat_ears  solo "}).json()
            second = self.member.get("/api/booru-search/safebooru", params={"tags": "cat_ears solo", "page": 2}).json()
            self.assertEqual((first["total"], second["total"]), (8243, 8243))
            self.assertEqual(len(client.calls), 1)  # paging reuses the cached count
            url, params = client.calls[0]
            self.assertEqual(url, "https://safebooru.org/index.php")
            self.assertEqual(params, {"page": "dapi", "s": "post", "q": "index", "tags": "cat_ears solo", "limit": 0})
            self.assertTrue(client.headers["User-Agent"].startswith("NekoBooru/"))

            self.member.get("/api/booru-search/safebooru", params={"tags": "dog"})
            self.assertEqual(len(client.calls), 2)  # cached per tag string
            stamp, total = search._safebooru_count_cache["cat_ears solo"]
            search._safebooru_count_cache["cat_ears solo"] = (stamp - search.SAFEBOORU_COUNT_TTL, total)
            self.member.get("/api/booru-search/safebooru", params={"tags": "cat_ears solo"})
            self.assertEqual(len(client.calls), 3)  # expired after ten minutes

    def test_safebooru_count_failure_leaves_total_null(self):
        import httpx
        from app.boorus import dapi, search

        page = AsyncMock(return_value=[{"id": 1}])
        failures = [
            FakeClient(FakeResponse(429, {}, headers={"Retry-After": "5"})),
            FakeClient(FakeResponse(503, {})),
            FakeClient(FakeResponse(500, {})),
            FakeClient(error=httpx.ConnectError("down")),
            FakeClient(FakeResponse(200, body=b"<html>not xml</html>")),
            FakeClient(FakeResponse(200, body=b"")),
        ]
        for client in failures:
            with patch.object(search, "fetch_json", page), patch.object(search.httpx, "AsyncClient", client):
                resp = self.member.get("/api/booru-search/safebooru", params={"tags": "solo"})
            self.assertEqual(resp.status_code, 200, resp.text)
            self.assertEqual(resp.json()["total"], None)
            self.assertEqual(resp.json()["posts"], [{"id": 1}])
            self.assertEqual(len(client.calls), 1)
        self.assertEqual(search._safebooru_count_cache, {})  # failures are not remembered

        # A failed page never asks for the count.
        count = AsyncMock(return_value=5)
        throttled = AsyncMock(side_effect=dapi.UpstreamThrottled("Safebooru is rate limiting requests (HTTP 429)"))
        with patch.object(search, "fetch_json", throttled), patch.object(search, "_safebooru_total", count):
            resp = self.member.get("/api/booru-search/safebooru", params={"tags": "solo"})
        self._assert_coded(resp, 429, "upstream_throttled")
        count.assert_not_awaited()

    # ------------------------------------------------------------------
    # In-library lookup
    # ------------------------------------------------------------------

    def _copy(self, name: str, *, shared: bool) -> dict:
        sha256 = self.sha256s[name]
        thumb = f"/api/media/thumbs/{sha256[:2]}/{sha256}.jpg"
        return {"postId": self.posts[name], "shared": shared, "thumbUrl": thumb}

    def test_in_library_lookup_scopes_to_visible_live_posts(self):
        keys = ["danbooru:1", "sankaku:abc", "e621:5", "bogus", "danbooru:zzz", "sankaku:zjrmd0QxWaD"]
        resp = self.admin.post("/api/booru-search/in-library", json={"keys": keys})
        self.assertEqual(resp.status_code, 200, resp.text)
        self.assertEqual(resp.json(), {"found": {
            "danbooru:1": self._copy("a_danbooru", shared=False),
            "sankaku:zjrmd0QxWaD": self._copy("a_sankaku_mixed", shared=False),
        }})

        member_view = self.member.post("/api/booru-search/in-library", json={"keys": keys}).json()
        self.assertEqual(member_view, {"found": {"e621:5": self._copy("b_e621", shared=False)}})

        shared = self.member.put("/api/auth/shares", json={"granteeUsernames": ["admin"]})
        self.assertEqual(shared.status_code, 200, shared.text)
        self.admin.put("/api/auth/shares/declined", json={"username": MEMBER["username"], "declined": False})
        try:
            found = self.admin.post("/api/booru-search/in-library", json={"keys": keys}).json()["found"]
            self.assertEqual(found["e621:5"], self._copy("b_e621", shared=True))
            self.assertIn("danbooru:1", found)
            self.assertNotIn("sankaku:abc", found)
        finally:
            self.member.put("/api/auth/shares", json={"granteeUsernames": []})

    def test_in_library_lookup_matches_another_booru_copy_by_md5(self):
        keys = ["gelbooru:77", "gelbooru:78", "gelbooru:79", "safebooru:80", "gelbooru:81", "danbooru:1"]
        md5s = {
            "gelbooru:77": "D" * 32,      # a_danbooru's file, upper-cased by the booru
            "gelbooru:78": "e" * 32,      # the member's file: not visible to admin
            "gelbooru:79": "f" * 32,      # a deleted post's file
            "safebooru:80": "not-a-md5",
            "gelbooru:81": "9" * 32,      # a_danbooru's file as it was before its metadata went
            "danbooru:1": "0" * 32,       # its own id tag already answers
        }
        resp = self.admin.post("/api/booru-search/in-library", json={"keys": keys, "md5s": md5s})
        self.assertEqual(resp.status_code, 200, resp.text)
        self.assertEqual(resp.json(), {"found": {
            "gelbooru:77": self._copy("a_danbooru", shared=False),
            "gelbooru:81": self._copy("a_danbooru", shared=False),
            "danbooru:1": self._copy("a_danbooru", shared=False),
        }})

    def test_in_library_lookup_knows_a_post_of_any_source_by_its_file(self):
        sha256s = {
            "neko.example/b/cats:1": self.sha256s["a_sankaku_mixed"].upper(),
            "neko.example/b/cats:2": self.sha256s["b_e621"],             # the member's: not visible to admin
            "neko.example/b/cats:3": self.sha256s["a_sankaku_deleted"],
            "neko.example/b/cats:4": "0" * 63,
            "neko.example/b/cats:5": "c" * 64,                           # as it was before its metadata went
        }
        resp = self.admin.post("/api/booru-search/in-library", json={"keys": [*sha256s, "x:6"], "sha256s": sha256s})
        self.assertEqual(resp.json(), {"found": {
            "neko.example/b/cats:1": self._copy("a_sankaku_mixed", shared=False),
            "neko.example/b/cats:5": self._copy("a_danbooru", shared=False),
        }})

    def test_in_library_lookup_prefers_your_own_copy(self):
        lookup = {"keys": ["gelbooru:77", "gelbooru:81", "danbooru:1"], "md5s": {"gelbooru:77": "d" * 32, "gelbooru:81": "9" * 32}}
        shared = self.admin.put("/api/auth/shares", json={"granteeUsernames": [MEMBER["username"]]})
        self.assertEqual(shared.status_code, 200, shared.text)
        self.member.put("/api/auth/shares/declined", json={"username": "admin", "declined": False})
        try:
            found = self.member.post("/api/booru-search/in-library", json=lookup).json()["found"]
            self.assertEqual(found["gelbooru:77"], self._copy("b_danbooru", shared=False))
            self.assertEqual(found["danbooru:1"], self._copy("a_danbooru", shared=True))
            self.assertNotIn("gelbooru:81", found)  # what a file was before is for who may change its post
        finally:
            self.admin.put("/api/auth/shares", json={"granteeUsernames": []})

    def test_in_library_lookup_limits(self):
        empty = self.admin.post("/api/booru-search/in-library", json={"keys": []})
        self.assertEqual(empty.status_code, 400)
        self.assertEqual(self.admin.post("/api/booru-search/in-library", json={}).status_code, 400)
        too_many = self.admin.post("/api/booru-search/in-library", json={"keys": [f"danbooru:{i}" for i in range(501)]})
        self.assertEqual(too_many.status_code, 400)
        self.assertIsInstance(too_many.json()["detail"], str)
        many = self.admin.post("/api/booru-search/in-library", json={"keys": [f"danbooru:{i}" for i in range(500)]})
        self.assertEqual(many.status_code, 200)
        self.assertEqual(list(many.json()["found"]), ["danbooru:1"])
        malformed = ["bogus", "danbooru:", "danbooru:zzz", "pixiv:1", "nekobooru:4", ":1", "sankaku:a b", "danbooru:1:2"]
        nothing_valid = self.admin.post("/api/booru-search/in-library", json={"keys": malformed})
        self.assertEqual(nothing_valid.json(), {"found": {}})

    # ------------------------------------------------------------------
    # Gelbooru categories
    # ------------------------------------------------------------------

    def test_gelbooru_categories_come_from_gelbooru_and_report_errors(self):
        from app.boorus import dapi, gelbooru

        url = "/api/booru-search/gelbooru-categories"
        fetch = AsyncMock(return_value={"tag": [{"name": "templus", "type": 1}]})
        with patch.object(dapi, "gelbooru_credentials", return_value=CREDENTIALS), patch.object(
            gelbooru, "fetch_json", fetch
        ):
            body = self.member.post(url, json={"tags": ["templus", "solo", "solo", " "]}).json()
        self.assertEqual(body["categories"], {"templus": "artist", "solo": "general"})
        sent = fetch.await_args.args[0]
        self.assertEqual((sent["names"], sent["user_id"], sent["api_key"]), ("templus solo", *CREDENTIALS))

        with patch.object(dapi, "gelbooru_credentials", return_value=None):
            missing = self.member.post(url, json={"tags": ["solo"]})
        self._assert_coded(missing, 400, "gelbooru_credentials_missing")

        rejected = AsyncMock(side_effect=PermissionError("Gelbooru rejected the saved API credentials"))
        with patch.object(dapi, "gelbooru_credentials", return_value=CREDENTIALS), patch.object(
            gelbooru, "fetch_json", rejected
        ):
            self._assert_coded(self.member.post(url, json={"tags": ["unseen_tag"]}), 400, "gelbooru_credentials_missing")

        for tags in ([], [f"tag_{i}" for i in range(501)]):
            self.assertEqual(self.member.post(url, json={"tags": tags}).status_code, 400)

    # ------------------------------------------------------------------
    # Honest User-Agent for e621 file hosts (section 2.6)
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # Gelbooru media relay (its CDN redirects any non-gelbooru.com referer)
    # ------------------------------------------------------------------

    def _media_transport(self, seen, *, status=200, body=b"jpegbytes", headers=None):
        import httpx

        def handler(request):
            seen.append(request)
            return httpx.Response(status, content=body, headers=headers or {"content-type": "image/jpeg"})

        return httpx.MockTransport(handler)

    def test_gelbooru_media_is_relayed_with_a_gelbooru_referer(self):
        from app.boorus import gelbooru_media

        seen = []
        url = "https://img4.gelbooru.com/thumbnails/1b/c2/thumbnail_1bc2.jpg"
        with patch.object(gelbooru_media, "_media_transport", self._media_transport(seen)):
            resp = self.member.get("/api/booru-search/gelbooru-media", params={"url": url})
        self.assertEqual(resp.status_code, 200, resp.text)
        self.assertEqual(resp.content, b"jpegbytes")
        self.assertEqual(resp.headers["content-type"], "image/jpeg")
        self.assertIn("max-age", resp.headers["cache-control"])
        self.assertEqual(str(seen[0].url), url)
        self.assertEqual(seen[0].headers["referer"], "https://gelbooru.com/")

    def test_gelbooru_media_reuses_one_pooled_client(self):
        # A new AsyncClient costs ~400 ms (CA bundle) and a fresh TLS handshake,
        # and builds on the event loop, so a page of thumbnails queued behind it.
        import httpx
        from app.boorus import gelbooru_media

        seen = []
        url = "https://img4.gelbooru.com/thumbnails/1b/c2/thumbnail_1bc2.jpg"
        with patch.object(gelbooru_media, "_media_transport", self._media_transport(seen)),                 patch.object(gelbooru_media.httpx, "AsyncClient", wraps=httpx.AsyncClient) as made:
            # self.admin is the entered TestClient: one event loop, as under uvicorn.
            for _ in range(3):
                resp = self.admin.get("/api/booru-search/gelbooru-media", params={"url": url})
                self.assertEqual(resp.status_code, 200, resp.text)
        self.assertEqual(len(seen), 3)
        self.assertEqual(made.call_count, 1)

    def test_gelbooru_media_passes_video_ranges_through(self):
        from app.boorus import gelbooru_media

        seen = []
        transport = self._media_transport(
            seen,
            status=206,
            body=b"part",
            headers={"content-type": "video/mp4", "content-range": "bytes 0-3/100", "accept-ranges": "bytes"},
        )
        url = "https://video-cdn3.gelbooru.com/images/aa/bb/clip.mp4"
        with patch.object(gelbooru_media, "_media_transport", transport):
            resp = self.member.get("/api/booru-search/gelbooru-media", params={"url": url}, headers={"Range": "bytes=0-3"})
        self.assertEqual(resp.status_code, 206, resp.text)
        self.assertEqual(resp.headers["content-range"], "bytes 0-3/100")
        self.assertEqual(seen[0].headers["range"], "bytes=0-3")

    def test_gelbooru_media_refuses_anything_but_gelbooru_media(self):
        from app.boorus import gelbooru_media

        seen = []
        with patch.object(gelbooru_media, "_media_transport", self._media_transport(seen)):
            for url in (
                "https://evil.example/thumbnails/a.jpg",
                "http://img4.gelbooru.com/images/a.jpg",
                "https://img4.gelbooru.com/index.php?page=dapi",
                "https://gelbooru.com/images/a.jpg",
                "https://img4.gelbooru.com.evil.example/images/a.jpg",
                "https://img4.gelbooru.com/images/../index.php",
            ):
                self._assert_coded(self.member.get("/api/booru-search/gelbooru-media", params={"url": url}), 400, "bad_media_url")
        self.assertEqual(seen, [])

if __name__ == "__main__":
    unittest.main()
