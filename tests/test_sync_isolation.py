import asyncio
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path


class SyncIsolationTests(unittest.TestCase):
    """Phase 4: the Android/offline sync endpoints only
    ever see or touch the calling user's own library - tags included, since
    tags are private per library now, same as posts.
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

        reset_engine_for_tests()

        cls.client = TestClient(app)
        cls.client.__enter__()

        boot = cls.client.post("/api/auth/bootstrap-admin", json={"username": "root", "password": "rootpassword1"})
        assert boot.status_code == 200, boot.text
        created = cls.client.post("/api/auth/users", json={"username": "alice", "password": "alicepassword1"})
        assert created.status_code == 200, created.text
        created = cls.client.post("/api/auth/users", json={"username": "bob", "password": "bobpassword1"})
        assert created.status_code == 200, created.text
        cls.client.post("/api/auth/logout")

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

    def _login(self, username, password):
        resp = self.client.post("/api/auth/login", json={"username": username, "password": password})
        self.assertEqual(resp.status_code, 200, resp.text)

    def _logout(self):
        self.client.post("/api/auth/logout")

    def _upload_token(self, color):
        from PIL import Image

        stamp = time.time_ns()
        image_path = Path(self.tmp.name) / f"sync-{stamp}.png"
        Image.new("RGB", (16, 16), color).save(image_path)
        with image_path.open("rb") as fh:
            upload = self.client.post("/api/uploads", files={"content": (image_path.name, fh, "image/png")})
        self.assertEqual(upload.status_code, 200, upload.text)
        return upload.json()["token"]

    def test_01_push_creates_a_post_owned_by_the_pushing_user(self):
        self._login("alice", "alicepassword1")
        token = self._upload_token((1, 2, 3))
        push = self.client.post(
            "/api/sync/push",
            json={"changes": [{"type": "post", "op": "upsert", "contentToken": token, "tags": ["a_tag"]}]},
        )
        self.assertEqual(push.status_code, 200, push.text)
        result = push.json()["results"][0]
        self.assertEqual(result["status"], "created")
        self.__class__.alice_sha = result["sha256"]
        self._logout()

    def test_02_pull_only_returns_the_caller_own_posts(self):
        self._login("bob", "bobpassword1")
        changes = self.client.get("/api/sync/changes")
        self.assertEqual(changes.status_code, 200, changes.text)
        shas = [c["key"] for c in changes.json()["changes"] if c["type"] == "post"]
        self.assertNotIn(self.alice_sha, shas)
        self._logout()

        self._login("alice", "alicepassword1")
        changes = self.client.get("/api/sync/changes")
        shas = [c["key"] for c in changes.json()["changes"] if c["type"] == "post"]
        self.assertIn(self.alice_sha, shas)
        self._logout()

    def test_03_tags_are_private_like_posts(self):
        # Bob never tagged anything with "a_tag" (alice did, in her own
        # library) - it must not appear in his sync feed.
        self._login("bob", "bobpassword1")
        changes = self.client.get("/api/sync/changes")
        tag_keys = [c["key"] for c in changes.json()["changes"] if c["type"] == "tag"]
        self.assertNotIn("a_tag", tag_keys)
        self._logout()

        self._login("alice", "alicepassword1")
        changes = self.client.get("/api/sync/changes")
        tag_keys = [c["key"] for c in changes.json()["changes"] if c["type"] == "tag"]
        self.assertIn("a_tag", tag_keys)
        self._logout()

    def test_04_push_cannot_edit_another_user_post_by_sha(self):
        self._login("bob", "bobpassword1")
        push = self.client.post(
            "/api/sync/push",
            json={"changes": [{"type": "post", "op": "upsert", "sha256": self.alice_sha, "safety": "unsafe"}]},
        )
        self.assertEqual(push.status_code, 200, push.text)
        result = push.json()["results"][0]
        self.assertEqual((result["status"], result["code"]), ("error", "post_gone"))
        self._logout()

        # Confirm alice's post was not actually touched.
        self._login("alice", "alicepassword1")
        listing = self.client.get("/api/posts")
        post = next(p for p in listing.json()["results"] if p["sha256"] == self.alice_sha)
        self.assertEqual(post["safety"], "safe")
        self._logout()

    def test_05_a_file_another_library_has_can_be_pushed_and_stays_apart(self):
        self._login("alice", "alicepassword1")
        shared_sha = self._push(contentToken=self._upload_token((3, 2, 1)))["sha256"]
        self._logout()
        self._login("bob", "bobpassword1")
        token = self._upload_token((3, 2, 1))
        push = self.client.post(
            "/api/sync/push",
            json={"changes": [{"type": "post", "op": "upsert", "contentToken": token, "tags": []}]},
        )
        self.assertEqual(push.status_code, 200, push.text)
        result = push.json()["results"][0]
        self.assertEqual((result["status"], result["sha256"]), ("created", shared_sha))
        self.client.post(
            "/api/sync/push", json={"changes": [{"type": "post", "op": "upsert", "sha256": shared_sha, "safety": "unsafe"}]}
        )
        self._assert_synced_safety(shared_sha, "unsafe")
        self.client.post("/api/sync/push", json={"changes": [{"type": "post", "op": "delete", "sha256": shared_sha}]})
        self._logout()
        self._login("alice", "alicepassword1")
        self._assert_synced_safety(shared_sha, "safe")
        self._logout()

    def _assert_synced_safety(self, sha256, safety):
        changes = self.client.get("/api/sync/changes").json()["changes"]
        post = next(change["data"] for change in changes if change["key"] == sha256 and change["type"] == "post")
        self.assertEqual((post["safety"], post["deletedAt"]), (safety, None))

    def test_06_favorite_push_and_pull_are_per_user(self):
        self._login("alice", "alicepassword1")
        push = self.client.post(
            "/api/sync/push",
            json={"changes": [{"type": "favorite", "op": "upsert", "sha256": self.alice_sha}]},
        )
        self.assertEqual(push.json()["results"][0]["status"], "favorited")
        changes = self.client.get("/api/sync/changes")
        fav = next(c for c in changes.json()["changes"] if c["type"] == "favorite" and c["key"] == self.alice_sha)
        self.assertEqual(fav["op"], "upsert")
        self._logout()

        # Bob can't even see alice's post, let alone its favorite state.
        self._login("bob", "bobpassword1")
        push = self.client.post(
            "/api/sync/push",
            json={"changes": [{"type": "favorite", "op": "upsert", "sha256": self.alice_sha}]},
        )
        result = push.json()["results"][0]
        self.assertEqual((result["status"], result["code"]), ("error", "post_gone"))
        self._logout()

    def _push(self, **change):
        push = self.client.post("/api/sync/push", json={"changes": [{"type": "post", "op": "upsert", **change}]})
        self.assertEqual(push.status_code, 200, push.text)
        return push.json()["results"][0]

    def test_07_editing_tags_through_sync_keeps_usage_counts_right(self):
        self._login("alice", "alicepassword1")
        created = self._push(contentToken=self._upload_token((40, 50, 60)), tags=["count_kept", "count_dropped"])
        self.assertEqual(created["status"], "created")
        edited = self._push(sha256=created["sha256"], tags=["count_kept", "count_added"])
        self.assertEqual(edited["status"], "updated")
        expected = {"count_kept": 1, "count_dropped": 0, "count_added": 1}
        counts = {name: self.client.get(f"/api/tags/{name}").json()["usageCount"] for name in expected}
        self.assertEqual(counts, expected)
        self._logout()

    def test_08_synced_posts_are_found_by_similar_search(self):
        self._login("alice", "alicepassword1")
        first, second = (self._push(contentToken=self._upload_token(color), tags=[]) for color in [(90, 0, 0), (0, 90, 0)])
        similar = self.client.get(f"/api/posts/{first['serverId']}/similar")
        self.assertEqual(similar.status_code, 200, similar.text)
        # Flat images all hash alike, so the second must be a match.
        self.assertIn(second["serverId"], [item["post"]["id"] for item in similar.json()["results"]])
        self._logout()

    def test_09_a_replaced_file_takes_the_old_post_off_the_phone(self):
        import io

        from PIL import Image

        self._login("alice", "alicepassword1")
        noise = io.BytesIO()
        Image.effect_noise((400, 400), 80).convert("RGB").save(noise, "JPEG", quality=95)
        token = self.client.post("/api/uploads", files={"content": ("n.jpg", noise.getvalue())}).json()["token"]
        old = self.client.post("/api/posts", json={"contentToken": token, "autoTag": False}).json()
        pool = self.client.post("/api/pools", json={"name": "album"}).json()
        self.client.post(f"/api/pools/{pool['id']}/posts", json={"postIds": [old["id"]]})
        cursor = self.client.get("/api/sync/changes", params={"limit": 2000}).json()["cursor"]

        self.client.post("/api/posts/bulk-optimize", json={"postIds": [old["id"]], "imageMaxDimension": 100})
        new = self.client.get(f"/api/posts/{old['id']}").json()
        self.assertNotEqual(new["sha256"], old["sha256"])
        changes = self.client.get("/api/sync/changes", params={"since": cursor}).json()["changes"]
        self.assertEqual(
            {change["key"]: change["op"] for change in changes if change["type"] == "post"},
            {old["sha256"]: "delete", new["sha256"]: "upsert"},
        )
        # The phone knows a pool's posts by their files, and sends that list back.
        pools = [change["data"]["postSha256s"] for change in changes if change["type"] == "pool"]
        self.assertEqual(pools, [[new["sha256"]]])
        self._logout()


    def test_10_history_from_before_accounts_goes_to_the_first_account_only(self):
        self._login("root", "rootpassword1")
        sha = self.client.post("/api/sync/push", json={"changes": [
            {"type": "post", "contentToken": self._upload_token((90, 91, 92)), "tags": ["roots_tag"]},
        ]}).json()["results"][0]["sha256"]
        self.client.post("/api/sync/push", json={"changes": [
            {"type": "pool", "uuid": "root-pool", "name": "Private", "postSha256s": [sha]},
            {"type": "comment", "uuid": "root-comment", "postSha256": sha, "text": "private"},
            {"type": "note", "uuid": "root-note", "postSha256": sha, "text": "private"},
        ]})

        async def forget_who_changed_it():
            from sqlalchemy import update
            from app.core import async_session
            from app.models import SyncLog, create_schema

            async with async_session() as session:
                await session.execute(update(SyncLog).where(SyncLog.user_id == 1).values(user_id=None))
                await session.commit()
            await create_schema()  # as the next start does

        self.client.portal.call(forget_who_changed_it)
        kinds = {change["type"] for change in self.client.get("/api/sync/changes").json()["changes"] if change["op"] == "upsert"}
        self.assertLessEqual({"post", "tag", "pool", "note", "comment"}, kinds)
        self._logout()

        self._login("bob", "bobpassword1")
        body = self.client.get("/api/sync/changes").text
        self._logout()
        for secret in ("root-pool", "root-comment", "root-note", "roots_tag", sha):
            self.assertNotIn(secret, body)


if __name__ == "__main__":
    unittest.main()
