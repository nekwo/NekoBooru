import asyncio
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch


class AuthApiTests(unittest.TestCase):
    """Covers the Phase 1 auth foundation: bootstrap, login/logout/me, admin
    user management, sharing grants, and API tokens. Per-router content
    scoping (posts/pools/favorites private by owner) is exercised separately
    in test_post_isolation.py.

    Needs a database with zero users at the start, so it calls
    ``reset_engine_for_tests()`` in setUpClass - see that function's
    docstring in app/core/database.py for why every DB-backed test class needs it,
    not just this one.
    """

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
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

        from fastapi.testclient import TestClient
        from app.main import app
        from app.core.database import reset_engine_for_tests

        # app.core.database's engine is a module-level singleton fixed at first
        # import; under `unittest discover` every test class in the process
        # would otherwise share whichever class's database happened to be
        # created first, regardless of this class's own NEKO_DATA_DIR above -
        # this class specifically needs a database with zero users in it, so
        # this isn't optional here the way it might look elsewhere.
        reset_engine_for_tests()

        cls.client = TestClient(app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        from app.core import get_engine

        asyncio.run(get_engine().dispose())
        for key, value in cls._previous_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        cls.tmp.cleanup()

    def _seed_preexisting_content(self):
        """Insert a post/pool/favorite/sync_log rows directly, bypassing the
        (now-authenticated) HTTP API - this simulates data that was already
        in the database from before the multi-user migration ever ran, which
        is exactly what bootstrap-admin's backfill needs to handle. Real
        pre-existing rows can no longer be produced by uploading through
        /api/posts, since that endpoint requires a logged-in user now.
        """
        import hashlib
        from app.core import async_session
        from app.models import Favorite, Pool, Post, SyncLog

        stamp = time.time_ns()
        digest = hashlib.sha256(f"pre-existing-{stamp}".encode()).hexdigest()

        async def _seed():
            async with async_session() as session:
                post = Post(sha256=digest, filename="pre-existing.png", extension=".png", file_size=1)
                session.add(post)
                await session.flush()
                session.add(Favorite(post_id=post.id))
                session.add(Pool(name="Pre-existing pool"))
                session.add(SyncLog(entity_type="post", entity_key=digest, op="upsert"))
                session.add(SyncLog(entity_type="tag", entity_key="some-preexisting-tag", op="upsert"))
                await session.commit()
                return post.id, post.sha256

        return asyncio.run(_seed())

    def _query_row(self, model_name, **filters):
        from app import models
        from app.core import async_session
        from sqlalchemy import select

        model = getattr(models, model_name)

        async def _run():
            async with async_session() as session:
                stmt = select(model)
                for key, value in filters.items():
                    stmt = stmt.where(getattr(model, key) == value)
                result = await session.execute(stmt)
                return result.scalars().first()

        return asyncio.run(_run())

    # ------------------------------------------------------------------
    # Bootstrap
    # ------------------------------------------------------------------

    def test_01_status_reports_no_users_before_bootstrap(self):
        resp = self.client.get("/api/auth/status")
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.json()["hasUsers"])

    def test_02_bootstrap_backfills_preexisting_content_to_new_admin(self):
        post_id, sha256 = self._seed_preexisting_content()

        boot = self.client.post(
            "/api/auth/bootstrap-admin", json={"username": "admin", "password": "correct horse battery staple"}
        )
        self.assertEqual(boot.status_code, 200, boot.text)
        admin = boot.json()
        self.assertTrue(admin["isAdmin"])
        self.__class__.admin_id = admin["id"]

        db_post = self._query_row("Post", id=post_id)
        self.assertEqual(db_post.owner_id, admin["id"])

        db_pool = self._query_row("Pool", name="Pre-existing pool")
        self.assertEqual(db_pool.owner_id, admin["id"])

        db_fav = self._query_row("Favorite", post_id=post_id)
        self.assertEqual(db_fav.user_id, admin["id"])

        tag_sync_row = self._query_row("SyncLog", entity_type="tag")
        self.assertIsNotNone(tag_sync_row)
        self.assertEqual(tag_sync_row.user_id, admin["id"])

        post_sync_row = self._query_row("SyncLog", entity_type="post", entity_key=sha256)
        self.assertEqual(post_sync_row.user_id, admin["id"])

    def test_03_bootstrap_fails_once_admin_exists(self):
        resp = self.client.post("/api/auth/bootstrap-admin", json={"username": "someone-else", "password": "x"})
        self.assertEqual(resp.status_code, 409)

    def test_04_admin_management_requires_authentication(self):
        self.client.cookies.clear()
        resp = self.client.post("/api/auth/users", json={"username": "bob", "password": "hunter2222"})
        self.assertEqual(resp.status_code, 401)

    # ------------------------------------------------------------------
    # Login / logout / me
    # ------------------------------------------------------------------

    def test_04_the_web_app_route_serves_nothing_outside_its_folder(self):
        # It needs no login, so a path climbing out would hand anyone the database,
        # and on Windows one naming another computer would make the server contact it.
        self.client.cookies.clear()
        for path in (
            "/..%2f..%2fCLAUDE.md", "/%2e%2e/%2e%2e/CLAUDE.md", "/..%5c..%5cCLAUDE.md",
            "/%5C%5C127.0.0.1%5Cshare%5Cx", "/%2F127.0.0.1/share/x", "/C:/x", "/assets/C:/x", "/x%00y",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.get("/posts/1").status_code, 200)

    def test_05_login_rejects_wrong_password(self):
        resp = self.client.post("/api/auth/login", json={"username": "admin", "password": "nope"})
        self.assertEqual(resp.status_code, 401)

    def test_06_login_success_and_me(self):
        resp = self.client.post(
            "/api/auth/login", json={"username": "admin", "password": "correct horse battery staple"}
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        me = self.client.get("/api/auth/me")
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["username"], "admin")
        self.assertTrue(me.json()["isAdmin"])

    def test_07_logout_invalidates_session(self):
        logout = self.client.post("/api/auth/logout")
        self.assertEqual(logout.status_code, 200)
        me = self.client.get("/api/auth/me")
        self.assertEqual(me.status_code, 401)

    # ------------------------------------------------------------------
    # Admin user management + non-admin restrictions
    # ------------------------------------------------------------------

    def test_08_admin_creates_second_user(self):
        login = self.client.post(
            "/api/auth/login", json={"username": "admin", "password": "correct horse battery staple"}
        )
        self.assertEqual(login.status_code, 200)
        created = self.client.post("/api/auth/users", json={"username": "bob", "password": "hunter2222"})
        self.assertEqual(created.status_code, 200, created.text)
        self.assertFalse(created.json()["isAdmin"])
        self.client.post("/api/auth/logout")

    def test_09_non_admin_cannot_list_users(self):
        login = self.client.post("/api/auth/login", json={"username": "bob", "password": "hunter2222"})
        self.assertEqual(login.status_code, 200, login.text)
        resp = self.client.get("/api/auth/users")
        self.assertEqual(resp.status_code, 403)
        self.client.post("/api/auth/logout")

    def test_09_non_admin_cannot_change_the_server(self):
        login = self.client.post("/api/auth/login", json={"username": "bob", "password": "hunter2222"})
        self.assertEqual(login.status_code, 200, login.text)
        for method, path in (
            ("PUT", "/api/settings/server"),
            ("PUT", "/api/settings/data-dir"),
            ("POST", "/api/settings/ytdlp-cookies"),
            ("DELETE", "/api/settings/ytdlp-cookies"),
            ("PUT", "/api/settings/ytdlp"),
            ("POST", "/api/settings/ytdlp/update"),
            ("POST", "/api/runtime/ai/install"),
            ("POST", "/api/runtime/ai/cancel-install"),
            ("POST", "/api/runtime/restart"),
            ("PUT", "/api/updates/settings"),
            ("POST", "/api/updates/check"),
            ("PUT", "/api/auto-tags/settings"),
            ("POST", "/api/auto-tags/models/wd/download"),
            ("POST", "/api/auto-tags/models/download-all"),
            ("POST", "/api/auto-tags/models/download-job/cancel"),
            ("DELETE", "/api/auto-tags/models/wd"),
            ("PUT", "/api/auto-tags/huggingface-token"),
            ("DELETE", "/api/auto-tags/huggingface-token"),
            ("PUT", "/api/auto-tags/gelbooru-credentials"),
            ("DELETE", "/api/auto-tags/gelbooru-credentials"),
            ("PUT", "/api/auto-tags/worker-token"),
            ("DELETE", "/api/auto-tags/worker-token"),
            ("POST", "/api/auto-tags/models/wd/load"),
            ("POST", "/api/auto-tags/models/wd/unload"),
            ("PUT", "/api/settings/extension"),
            ("PUT", "/api/settings/ai-model-defaults"),
            ("GET", "/api/settings"),
            ("GET", "/api/settings/ytdlp"),
            ("GET", "/api/runtime/ai/profiles"),
            ("GET", "/api/debug/paths"),
        ):
            with self.subTest(method=method, path=path):
                self.assertEqual(self.client.request(method, path).status_code, 403)
        self.client.post("/api/auth/logout")

    def test_09_non_admin_is_not_shown_where_the_server_keeps_files(self):
        models = [{"id": "wd", "files": {"model.onnx": {"downloaded": True, "path": str(Path(self.tmp.name) / "m")}}}]
        seen = {}
        for name, password in (("admin", "correct horse battery staple"), ("bob", "hunter2222")):
            self.client.post("/api/auth/login", json={"username": name, "password": password})
            with patch("app.ai.routes.auto_tags.model_statuses", return_value=models), patch(
                "app.ai.routes.auto_tags.tagger_status", return_value={"models": models}
            ), patch(
                "app.ai.routes.auto_tags.current_model_load_job",
                return_value={"error": f"Load model from {Path(self.tmp.name) / 'm.onnx'} failed, see https://example.com/help/me"},
            ):
                for path in ("/api/runtime/status", "/api/auto-tags/status", "/api/auto-tags/models", "/api/auto-tags/models/load-job"):
                    answer = self.client.get(path)
                    self.assertEqual(answer.status_code, 200, answer.text)
                    seen[name, path] = Path(self.tmp.name).name in answer.text
                    if path == "/api/runtime/status":
                        for_admins = {"disk", "backgroundFailures"}
                        self.assertEqual(answer.json().keys() & for_admins, for_admins if name == "admin" else set())
            self.client.post("/api/auth/logout")
        for (name, path), shown in seen.items():
            self.assertEqual(shown, name == "admin", (name, path))

    def test_09_a_new_password_signs_the_account_out_everywhere(self):
        token = self.client.post(
            "/api/auth/token-login", json={"username": "bob", "password": "hunter2222"}
        ).json()["token"]
        self.client.cookies.clear()
        bearer = {"Authorization": f"Bearer {token}"}
        bob = self.client.get("/api/auth/me", headers=bearer)
        self.assertEqual(bob.status_code, 200, bob.text)
        self.client.post("/api/auth/login", json={"username": "admin", "password": "correct horse battery staple"})
        changed = self.client.patch(f"/api/auth/users/{bob.json()['id']}", json={"password": "hunter2222"})
        self.assertEqual(changed.status_code, 200, changed.text)
        self.client.post("/api/auth/logout")
        self.client.cookies.clear()
        self.assertEqual(self.client.get("/api/auth/me", headers=bearer).status_code, 401)

    def test_10_deactivated_user_cannot_log_in(self):
        login = self.client.post(
            "/api/auth/login", json={"username": "admin", "password": "correct horse battery staple"}
        )
        self.assertEqual(login.status_code, 200)
        users = self.client.get("/api/auth/users").json()
        bob = next(u for u in users if u["username"] == "bob")
        credentials = {"username": "bob", "password": "hunter2222"}
        token = self.client.post("/api/auth/token-login", json=credentials).json()["token"]
        session = type(self.client)(self.client.app)
        self.assertEqual(session.post("/api/auth/login", json=credentials).status_code, 200)
        patched = self.client.patch(f"/api/auth/users/{bob['id']}", json={"isActive": False})
        self.assertEqual(patched.status_code, 200, patched.text)
        self.client.post("/api/auth/logout")

        blocked = self.client.post("/api/auth/login", json={"username": "bob", "password": "hunter2222"})
        self.assertEqual(blocked.status_code, 403)

        # Reactivate for the remaining tests.
        self.client.post(
            "/api/auth/login", json={"username": "admin", "password": "correct horse battery staple"}
        )
        self.client.patch(f"/api/auth/users/{bob['id']}", json={"isActive": True})
        self.client.post("/api/auth/logout")

        # Active again, but whoever was signed in then has to sign in again.
        self.assertEqual(session.get("/api/auth/me").status_code, 401)
        self.assertEqual(self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code, 401)

    def test_10_what_admins_did_is_listed_for_admins_only(self):
        self.client.post("/api/auth/login", json={"username": "admin", "password": "correct horse battery staple"})
        made = self.client.post("/api/auth/users", json={"username": "listed", "password": "listed-password"}).json()
        self.client.patch(f"/api/auth/users/{made['id']}", json={"password": "another-password", "isActive": True})

        entries = self.client.get("/api/admin/log").json()["entries"]
        self.assertEqual(
            [(entry["admin"], entry["action"], entry["about"]) for entry in entries[:2]],
            [("admin", "password_set", "listed"), ("admin", "account_created", "listed")],
        )

        self.client.post("/api/auth/login", json={"username": "listed", "password": "another-password"})
        self.assertEqual(self.client.get("/api/admin/log").status_code, 403)
        self.client.post("/api/auth/login", json={"username": "admin", "password": "correct horse battery staple"})

    # ------------------------------------------------------------------
    # Sharing
    # ------------------------------------------------------------------

    def test_11_owner_can_grant_and_revoke_a_share(self):
        self.client.post(
            "/api/auth/login", json={"username": "admin", "password": "correct horse battery staple"}
        )
        put_resp = self.client.put("/api/auth/shares", json={"granteeUsernames": ["bob"]})
        self.assertEqual(put_resp.status_code, 200, put_resp.text)
        self.assertEqual(put_resp.json()["sharedByMe"], ["bob"])

        # Another account more, and then bob no longer: what stays shared does not get in the way.
        self.client.post("/api/auth/users", json={"username": "dora", "password": "hunter2222"})
        for names in (["bob", "dora"], ["dora"], ["bob"]):
            changed = self.client.put("/api/auth/shares", json={"granteeUsernames": names})
            self.assertEqual((changed.status_code, changed.json()["sharedByMe"]), (200, names))
            self.assertEqual(self.client.get("/api/auth/shares").json()["sharedByMe"], names)
        self.client.post("/api/auth/logout")

        self.client.post("/api/auth/login", json={"username": "bob", "password": "hunter2222"})
        bob_shares = self.client.put("/api/auth/shares/declined", json={"username": "admin", "declined": False})
        self.assertEqual(bob_shares.json()["sharedWithMe"], ["admin"])
        self.client.post("/api/auth/logout")

        self.client.post(
            "/api/auth/login", json={"username": "admin", "password": "correct horse battery staple"}
        )
        revoke_resp = self.client.put("/api/auth/shares", json={"granteeUsernames": []})
        self.assertEqual(revoke_resp.json()["sharedByMe"], [])
        self.client.post("/api/auth/logout")

    # ------------------------------------------------------------------
    # API tokens (bearer auth, no cookie)
    # ------------------------------------------------------------------

    def test_12_api_token_authenticates_without_a_cookie(self):
        self.client.post("/api/auth/login", json={"username": "bob", "password": "hunter2222"})
        created = self.client.post("/api/auth/tokens", json={"label": "Extension"})
        self.assertEqual(created.status_code, 200, created.text)
        raw_token = created.json()["token"]
        token_id = created.json()["id"]
        self.client.post("/api/auth/logout")

        self.client.cookies.clear()
        me = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {raw_token}"})
        self.assertEqual(me.status_code, 200, me.text)
        self.assertEqual(me.json()["username"], "bob")

        garbage = self.client.get("/api/auth/me", headers={"Authorization": "Bearer not-a-real-token"})
        self.assertEqual(garbage.status_code, 401)

        self.client.post("/api/auth/login", json={"username": "bob", "password": "hunter2222"})
        self.client.delete(f"/api/auth/tokens/{token_id}")
        self.client.post("/api/auth/logout")

        self.client.cookies.clear()
        revoked = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {raw_token}"})
        self.assertEqual(revoked.status_code, 401)

    def test_13_token_login_issues_a_bearer_token_without_a_session_cookie(self):
        """The browser extension's options page logs in with username/password
        directly against this endpoint rather than pasting a token generated in
        the web UI - it must hand back a usable token and set no session cookie
        (that cookie would never survive the extension's cross-site fetches).
        """
        self.client.cookies.clear()
        resp = self.client.post(
            "/api/auth/token-login", json={"username": "bob", "password": "hunter2222", "label": "Browser Extension"}
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        data = resp.json()
        self.assertEqual(data["username"], "bob")
        self.assertTrue(data["token"])
        self.assertNotIn("neko_session", self.client.cookies)

        raw_token = data["token"]
        self.client.cookies.clear()
        me = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {raw_token}"})
        self.assertEqual(me.status_code, 200, me.text)
        self.assertEqual(me.json()["username"], "bob")

        bad = self.client.post("/api/auth/token-login", json={"username": "bob", "password": "wrong"})
        self.assertEqual(bad.status_code, 401)

    def test_14_a_client_that_logs_out_ends_its_own_token_only(self):
        credentials = {"username": "bob", "password": "hunter2222"}
        phone, other = (
            {"Authorization": f"Bearer {self.client.post('/api/auth/token-login', json=credentials).json()['token']}"}
            for _ in range(2)
        )

        def works(**who):
            return self.client.get("/api/auth/me", **who).status_code == 200

        # With a browser's session besides, which is not what logs out.
        self.client.post("/api/auth/login", json=credentials)
        self.assertEqual(self.client.delete("/api/auth/token", headers=phone).status_code, 200)
        self.assertTrue(works())
        for nobody in ({}, phone, {"Authorization": "Bearer "}, {"Authorization": "Bearer not-a-real-token"}):
            self.assertEqual(self.client.delete("/api/auth/token", headers=nobody).status_code, 401, nobody)
        self.assertTrue(works())

        self.client.cookies.clear()
        self.assertEqual([works(headers=phone), works(headers=other)], [False, True])


if __name__ == "__main__":
    unittest.main()
