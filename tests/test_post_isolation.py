import asyncio
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

from media_files import picture


class PostIsolationTests(unittest.TestCase):
    """Phase 3: posts/favorites are private per-owner unless shared.

    Exercises the owner_id scoping added to library/routes/posts.py and
    library/search.py - a second user must not be able to see, edit, or
    favorite-as-someone-else another user's content, and sharing a library
    only grants read access.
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

    def _upload_image_post(self, color=(1, 2, 3)):
        from PIL import Image

        stamp = time.time_ns()
        image_path = Path(self.tmp.name) / f"sample-{stamp}.png"
        Image.new("RGB", (16, 16), color).save(image_path)
        with image_path.open("rb") as fh:
            upload = self.client.post("/api/uploads", files={"content": (image_path.name, fh, "image/png")})
        self.assertEqual(upload.status_code, 200, upload.text)
        token = upload.json()["token"]
        created = self.client.post(
            "/api/posts",
            json={"contentToken": token, "tags": [], "safety": "safe", "autoTag": False},
        )
        self.assertEqual(created.status_code, 200, created.text)
        return created.json()

    def test_01_post_is_private_to_its_owner(self):
        self._login("alice", "alicepassword1")
        post = self._upload_image_post(color=(10, 20, 30))
        self.__class__.alice_post = post
        self._logout()

        self._login("bob", "bobpassword1")
        listing = self.client.get("/api/posts")
        self.assertEqual(listing.status_code, 200)
        ids = [p["id"] for p in listing.json()["results"]]
        self.assertNotIn(post["id"], ids)

        direct = self.client.get(f"/api/posts/{post['id']}")
        self.assertEqual(direct.status_code, 404)

        media = self.client.get(post["contentUrl"])
        self.assertEqual(media.status_code, 404)
        thumb = self.client.get(post["thumbUrl"])
        self.assertEqual(thumb.status_code, 404)
        self._logout()

    def test_02_owner_can_see_and_edit_their_own_post(self):
        self._login("alice", "alicepassword1")
        post = self.alice_post
        direct = self.client.get(f"/api/posts/{post['id']}")
        self.assertEqual(direct.status_code, 200)

        refused = self.client.put(f"/api/posts/{post['id']}", json={"safety": "whatever"})
        self.assertEqual(refused.status_code, 400, refused.text)
        updated = self.client.put(f"/api/posts/{post['id']}", json={"source": "https://example.test/mine"})
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["source"], "https://example.test/mine")
        self._logout()

    def test_03_non_owner_cannot_mutate_even_if_they_learn_the_id(self):
        self._login("bob", "bobpassword1")
        post = self.alice_post
        # Not visible, so mutations 404 (not leaking that it exists).
        resp = self.client.put(f"/api/posts/{post['id']}", json={"source": "https://evil.test"})
        self.assertEqual(resp.status_code, 404)
        resp = self.client.delete(f"/api/posts/{post['id']}")
        self.assertEqual(resp.status_code, 404)
        for path, answer in (("bulk-delete", {"deleted": 0}), ("bulk-update", {"updated": 0})):
            body = {"postIds": [post["id"]], "safety": "unsafe", "tagMode": "clear"}
            self.assertEqual(self.client.post(f"/api/posts/{path}", json=body).json(), answer)
        self._logout()

    def test_04_a_file_another_library_has_is_added_like_any_other(self):
        self._login("alice", "alicepassword1")
        hers = self._upload_image_post(color=(10, 20, 31))
        self._logout()
        self._login("bob", "bobpassword1")
        copy = self._upload_image_post(color=(10, 20, 31))
        new = self._upload_image_post(color=(10, 20, 32))
        self.assertEqual(copy["sha256"], hers["sha256"])
        self.assertEqual(copy.keys(), new.keys())
        self.assertNotIn("alice", str(copy))
        self.assertEqual([self.client.get(copy[url]).status_code for url in ("contentUrl", "thumbUrl")], [200, 200])

        # In your own library it is still refused, and the answer names your post.
        with self.assertRaises(AssertionError) as again:
            self._upload_image_post(color=(10, 20, 31))
        self.assertIn(f"/post/{copy['id']}", str(again.exception))

        # Deleting it takes neither the other library's post nor her access to the file.
        self.client.post("/api/posts/bulk-delete", json={"postIds": [copy["id"], new["id"]]})
        self._logout()
        self._login("alice", "alicepassword1")
        self.assertEqual(self.client.get(f"/api/posts/{hers['id']}").json()["deletedAt"], None)
        self.assertEqual(self.client.get(hers["contentUrl"]).status_code, 200)
        self._logout()

    def test_05_sharing_grants_read_only_access(self):
        self._login("alice", "alicepassword1")
        shares = self.client.put("/api/auth/shares", json={"granteeUsernames": ["bob"]})
        self.assertEqual(shares.status_code, 200, shares.text)
        self._logout()

        self._login("bob", "bobpassword1")
        self.client.put("/api/auth/shares/declined", json={"username": "alice", "declined": False})
        post = self.alice_post
        direct = self.client.get(f"/api/posts/{post['id']}")
        self.assertEqual(direct.status_code, 200, direct.text)

        listing = self.client.get("/api/posts")
        ids = [p["id"] for p in listing.json()["results"]]
        self.assertIn(post["id"], ids)

        # Read access does not imply write access.
        resp = self.client.put(f"/api/posts/{post['id']}", json={"source": "https://evil.test"})
        self.assertNotEqual(resp.status_code, 200)
        self._logout()

    def test_05_the_copy_a_browser_kept_is_confirmed_only_to_who_may_see_it(self):
        urls = [self.alice_post["contentUrl"], self.alice_post["thumbUrl"]]

        def ask_again():
            return [self.client.get(url, headers={"If-None-Match": etag}).status_code for url, etag in zip(urls, etags)]

        self._login("bob", "bobpassword1")
        answers = [self.client.get(url) for url in urls]
        for answer in answers:
            self.assertEqual(answer.status_code, 200)
            self.assertIn("private", answer.headers["cache-control"])
            self.assertIn("max-age", answer.headers["cache-control"])
        etags = [answer.headers["etag"] for answer in answers]
        self.assertEqual(ask_again(), [304, 304])

        bob_session = self.client.cookies["neko_session"]
        self._logout()
        self.client.cookies.set("neko_session", bob_session)
        self.assertEqual(ask_again(), [401, 401])
        self.client.cookies.clear()

        for shared_with, expected in ([], [404, 404]), (["bob"], [304, 304]):
            self._login("alice", "alicepassword1")
            self.client.put("/api/auth/shares", json={"granteeUsernames": shared_with})
            self._logout()
            self._login("bob", "bobpassword1")
            self.client.put("/api/auth/shares/declined", json={"username": "alice", "declined": False})
            self.assertEqual(ask_again(), expected)
            self._logout()

    def test_06_favorites_are_per_user(self):
        post = self.alice_post

        self._login("bob", "bobpassword1")
        fav = self.client.post(f"/api/posts/{post['id']}/favorite")
        self.assertEqual(fav.status_code, 200, fav.text)
        self.assertTrue(fav.json()["isFavorited"])
        bob_view = self.client.get(f"/api/posts/{post['id']}")
        self.assertTrue(bob_view.json()["isFavorited"])
        self._logout()

        self._login("alice", "alicepassword1")
        alice_view = self.client.get(f"/api/posts/{post['id']}")
        self.assertFalse(alice_view.json()["isFavorited"])

        # Revoke the share; bob should lose visibility again.
        self.client.put("/api/auth/shares", json={"granteeUsernames": []})
        self._logout()

        self._login("bob", "bobpassword1")
        after_revoke = self.client.get(f"/api/posts/{post['id']}")
        self.assertEqual(after_revoke.status_code, 404)
        self._logout()

    def test_07_dashboard_does_not_count_other_users_posts(self):
        # Sharing was revoked in test_06, so bob (0 posts of his own) must not
        # see alice's post reflected in any aggregate count.
        self._login("bob", "bobpassword1")
        dashboard = self.client.get("/api/settings/dashboard")
        self.assertEqual(dashboard.status_code, 200, dashboard.text)
        self.assertEqual(dashboard.json()["totals"]["posts"], 0)
        self._logout()

        self._login("alice", "alicepassword1")
        self.assertGreaterEqual(self.client.get("/api/settings/dashboard").json()["totals"]["posts"], 1)
        self._logout()

    def test_08_find_similar_only_matches_posts_the_caller_can_see(self):
        # Flat images all hash alike, so these are near-duplicates of
        # alice_post (and of each other) without being byte-identical.
        self._login("alice", "alicepassword1")
        alice_twin = self._upload_image_post(color=(11, 20, 30))
        similar = self.client.get(f"/api/posts/{self.alice_post['id']}/similar")
        self.assertEqual(similar.status_code, 200, similar.text)
        found = [item["post"]["id"] for item in similar.json()["results"]]
        self.assertIn(alice_twin["id"], found)
        self._logout()

        self._login("bob", "bobpassword1")
        bob_post = self._upload_image_post(color=(12, 20, 30))
        own = self.client.get(f"/api/posts/{bob_post['id']}/similar")
        self.assertEqual(own.status_code, 200, own.text)
        found = [item["post"]["id"] for item in own.json()["results"]]
        self.assertNotIn(self.alice_post["id"], found)
        self.assertNotIn(alice_twin["id"], found)

        # Someone else's post id gives nothing, not their library's matches.
        theirs = self.client.get(f"/api/posts/{self.alice_post['id']}/similar")
        self.assertEqual(theirs.status_code, 200, theirs.text)
        self.assertEqual(theirs.json()["results"], [])
        self._logout()

    def test_09_optimize_preview_is_only_served_to_the_post_owner(self):
        import io

        from PIL import Image

        self._login("alice", "alicepassword1")
        noise = io.BytesIO()
        Image.effect_noise((400, 400), 80).convert("RGB").save(noise, "JPEG", quality=95)
        token = self.client.post("/api/uploads", files={"content": ("noise.jpg", noise.getvalue(), "image/jpeg")}).json()["token"]
        post = self.client.post("/api/posts", json={"contentToken": token, "autoTag": False}).json()
        preview = self.client.post(
            "/api/posts/bulk-optimize", json={"postIds": [post["id"]], "imageMaxDimension": 100, "preview": True}
        ).json()["results"][0]
        self.assertEqual(preview["status"], "preview", preview)
        # The session cookie alone is enough: the page loads this as an <img>/<video> src.
        own = self.client.get(preview["previewUrl"])
        self.assertEqual(own.status_code, 200)
        self.assertEqual(own.headers["content-type"], "image/jpeg")
        self._logout()

        self.assertEqual(self.client.get(preview["previewUrl"]).status_code, 401)
        self._login("bob", "bobpassword1")
        self.assertEqual(self.client.get(preview["previewUrl"]).status_code, 404)
        self._logout()

    def _post_file(self, content, name="n.jpg"):
        token = self.client.post("/api/uploads", files={"content": (name, content)}).json()["token"]
        return self.client.post("/api/posts", json={"contentToken": token, "autoTag": False})

    def test_10_a_shared_file_is_removed_with_the_last_post_that_has_it(self):
        import io

        from PIL import Image
        from app.core import settings

        noise = io.BytesIO()
        Image.effect_noise((400, 400), 80).convert("RGB").save(noise, "JPEG", quality=95)
        posts = {}
        for name in ("alice", "bob"):
            self._login(name, f"{name}password1")
            posts[name] = self._post_file(noise.getvalue()).json()
            self._logout()
        stored = settings.posts_dir / posts["bob"]["contentUrl"].removeprefix("/api/media/posts/")

        def make_smaller(name):
            """Both get the same smaller file, so the second one finds it in storage."""
            self._login(name, f"{name}password1")
            body = {"postIds": [posts[name]["id"]], "imageMaxDimension": 100}
            result = self.client.post("/api/posts/bulk-optimize", json=body).json()["results"][0]
            self.assertEqual(result["status"], "optimized", result)
            smaller = self.client.get(f"/api/posts/{posts[name]['id']}").json()
            self.assertEqual(self.client.get(smaller["contentUrl"]).status_code, 200)
            self.assertEqual(self.client.get(smaller["thumbUrl"]).status_code, 200)
            self._logout()

        self._login("alice", "alicepassword1")
        self.client.delete(f"/api/posts/{posts['alice']['id']}")
        self._logout()
        make_smaller("bob")
        self._login("alice", "alicepassword1")  # hers was deleted, but can be restored
        self.client.post(f"/api/posts/{posts['alice']['id']}/restore")
        self.assertEqual(self.client.get(posts["alice"]["contentUrl"]).content, noise.getvalue())
        self._logout()
        make_smaller("alice")
        self.assertFalse(stored.exists())

    def test_10_two_libraries_can_add_the_same_file_at_once(self):
        import io
        import threading
        from concurrent.futures import ThreadPoolExecutor
        from unittest.mock import patch

        from PIL import Image
        from app.media import create_thumbnail

        content = io.BytesIO()
        Image.new("RGB", (40, 40), (9, 9, 9)).save(content, "PNG")
        both_past_the_check = threading.Barrier(2, timeout=10)

        def thumbnail(*args):
            both_past_the_check.wait()
            return create_thumbnail(*args)

        uploads = []
        for name in ("alice", "bob"):
            self._login(name, f"{name}password1")
            token = self.client.post("/api/uploads", files={"content": ("same.png", content.getvalue())}).json()["token"]
            uploads.append(({"cookie": f"neko_session={self.client.cookies['neko_session']}"}, token))
            self.client.cookies.clear()  # signed in still
        with patch("app.library.stored_files.create_thumbnail", side_effect=thumbnail), ThreadPoolExecutor(2) as pool:
            answers = list(pool.map(lambda upload: self.client.post(
                "/api/posts", headers=upload[0], json={"contentToken": upload[1], "autoTag": False}
            ), uploads))
        self.assertEqual([answer.status_code for answer in answers], [200, 200])
        for (headers, _), answer in zip(uploads, answers):
            self.assertEqual(self.client.get(answer.json()["contentUrl"], headers=headers).content, content.getvalue())

    def test_10_a_thumbnail_made_again_is_new_in_every_library(self):
        import io

        from PIL import Image
        from sqlalchemy import text

        from app.core import async_session, settings
        from app.library import run_backfill

        exif = Image.Exif()
        exif[0x0112] = 6
        photo = io.BytesIO()
        Image.new("RGB", (400, 200), (0, 99, 0)).save(photo, "JPEG", exif=exif)
        posts = {}
        for name in ("alice", "bob"):
            self._login(name, f"{name}password1")
            posts[name] = self._post_file(photo.getvalue()).json()
            self._logout()
        thumb = settings.thumbs_dir / posts["bob"]["thumbUrl"].removeprefix("/api/media/thumbs/")
        Image.new("RGB", (300, 150), (0, 200, 0)).save(thumb)

        async def as_an_older_version_left_them():
            async with async_session() as session:
                await session.execute(
                    text("UPDATE posts SET width = 400, height = 200 WHERE sha256 = :sha"), {"sha": posts["bob"]["sha256"]}
                )
                await session.execute(text("PRAGMA user_version = 1"))
                await session.commit()

        asyncio.run(as_an_older_version_left_them())
        asyncio.run(run_backfill())
        for name, before in posts.items():
            self._login(name, f"{name}password1")
            now = self.client.get(f"/api/posts/{before['id']}").json()
            self.assertEqual((now["width"], now["height"]), (200, 400), name)
            self.assertNotEqual(now["thumbUrl"], before["thumbUrl"], name)
            self._logout()

    def test_10_a_copy_in_a_shared_library_is_no_duplicate_of_yours(self):
        for name in ("alice", "bob"):
            self._login(name, f"{name}password1")
            self.client.put("/api/auth/shares", json={"granteeUsernames": ["bob"] if name == "alice" else []})
            mine = self._upload_image_post(color=(77, 0, 0))
            self._logout()
        self._login("bob", "bobpassword1")
        self.client.put("/api/auth/shares/declined", json={"username": "alice", "declined": False})
        groups = self.client.get("/api/posts/duplicates").json()["groups"]
        self.assertTrue(groups)  # flat pictures all look alike
        for group in groups:
            files = [post["sha256"] for post in group["posts"]]
            self.assertEqual(len(files), len(set(files)))
        similar = self.client.get(f"/api/posts/{mine['id']}/similar", params={"limit": 100}).json()["results"]
        self.assertNotIn(mine["sha256"], [row["post"]["sha256"] for row in similar])
        self._logout()
        self._login("alice", "alicepassword1")
        self.client.put("/api/auth/shares", json={"granteeUsernames": []})
        self._logout()

    def test_11_an_upload_token_works_only_for_the_account_that_uploaded(self):
        from app.core import settings
        from app.media import pending_uploads

        self._login("alice", "alicepassword1")
        content = picture()
        token = self.client.post("/api/uploads", files={"content": ("a.png", content)}).json()["token"]
        started = self.client.post(f"/api/uploads/{token}/auto-tags/preview/start", json={}).json()
        poll = f"/api/uploads/auto-tags/preview-jobs/{started['jobId']}"
        self.assertEqual(self.client.get(poll).status_code, 200)
        self._logout()

        uses = [
            ("GET", f"/api/uploads/{token}/content", None),
            ("GET", f"/api/uploads/{token}/auto-tags", None),
            ("POST", f"/api/uploads/{token}/auto-tags/preview", {}),
            ("POST", f"/api/uploads/{token}/auto-tags/preview/start", {}),
            ("GET", poll, None),
            ("POST", "/api/posts", {"contentToken": token, "autoTag": False}),
        ]
        push = {"changes": [{"type": "post", "op": "upsert", "contentToken": token}]}
        self._login("bob", "bobpassword1")
        for restarted in (False, True):
            if restarted:
                pending_uploads.upload_tokens.clear()
            for method, path, body in uses:
                with self.subTest(restarted=restarted, method=method, path=path):
                    self.assertEqual(self.client.request(method, path, json=body).status_code, 404)
            self.assertEqual(self.client.post("/api/sync/push", json=push).json()["results"][0]["status"], "error")
        self._logout()

        self._login("alice", "alicepassword1")
        uploaded = f"/api/uploads/{token}/content"
        pending_uploads.upload_tokens.clear()
        self.assertEqual(self.client.get(uploaded).content, content)
        # A file whose uploader is not on record is nobody's.
        pending_uploads.upload_tokens.clear()
        for path in settings.uploads_dir.glob(f"{token}.*"):
            if path.suffix != ".png":
                path.unlink()
        self.assertEqual(self.client.get(uploaded).status_code, 404)
        self._logout()


if __name__ == "__main__":
    unittest.main()
