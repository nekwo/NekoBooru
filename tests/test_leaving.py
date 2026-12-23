"""Deleting an account: all of it goes, nothing of anybody else's, and only when it may."""
from __future__ import annotations

import sqlite3
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from unittest.mock import patch

import auto_tag_support as support
from media_files import picture

SHARED, OWN, THIRD = (200, 1, 1), (1, 200, 1), (1, 1, 200)


class LeavingTests(support.AutoTagApiTestCase):
    def _account(self, name: str, **more):
        """Its client and its id."""
        from fastapi.testclient import TestClient

        login = {"username": name, "password": f"{name}-password"}
        made = self.client.post("/api/auth/users", json={**login, **more})
        self.assertEqual(made.status_code, 200, made.text)
        theirs = TestClient(self.client.app)
        theirs.portal = self.client.portal  # one event loop for both, as on a server
        self.assertEqual(theirs.post("/api/auth/login", json=login).status_code, 200)
        return theirs, made.json()["id"]

    def _upload(self, client, color) -> str:
        return client.post("/api/uploads", files={"content": ("a.png", picture(color), "image/png")}).json()["token"]

    def _add(self, client, color, **more) -> dict:
        added = client.post("/api/posts", json={"contentToken": self._upload(client, color), **more})
        self.assertEqual(added.status_code, 200, added.text)
        return added.json()

    def _files(self) -> set[str]:
        from app.core import settings

        folders = (settings.posts_dir, settings.thumbs_dir, settings.uploads_dir, settings.cache_dir)
        return {path.name for folder in folders for path in folder.rglob("*") if path.is_file()}

    def _traces(self, user_id: int) -> set[str]:
        """The tables that still name the account."""
        from app.core import settings
        from app.models import SyncLog, User

        named = {("sync_log", SyncLog.user_id.key), ("users", "id")}
        for table in User.metadata.tables.values():
            named |= {(table.name, key.parent.name) for key in table.foreign_keys if key.column.table.name == "users"}
        with closing(sqlite3.connect(settings.database_path)) as database:
            return {
                table for table, column in named
                if database.execute(f"SELECT 1 FROM {table} WHERE {column} = ? LIMIT 1", (user_id,)).fetchone()
            }

    def _until_gone(self, user_id: int) -> None:
        for _ in range(300):
            if not (left := self._traces(user_id)):
                return
            time.sleep(0.02)
        self.fail(f"still there: {left}")

    def _refusal(self, answer) -> tuple[int, str]:
        return answer.status_code, answer.json()["detail"]["code"]

    def test_an_account_goes_with_all_it_owns_and_nothing_else(self):
        before = self._files()
        theirs, user_id = self._account("leaver")
        mine = self._add(self.client, SHARED, tags=["kept"])
        self.client.put("/api/auth/shares", json={"granteeUsernames": ["leaver"]})
        theirs.put("/api/auth/shares/declined", json={"username": "test-admin", "declined": False})
        kept = self._files() - before

        same = self._add(theirs, SHARED, tags=["going"])
        deleted = self._add(theirs, OWN, tags=["going", "also_going"])
        theirs.delete(f"/api/posts/{deleted['id']}")
        theirs.post(f"/api/posts/{same['id']}/notes", json={"x": 1, "y": 1, "width": 5, "height": 5, "text": "note"})
        theirs.post(f"/api/posts/{same['id']}/ai-analysis/manual", json={"description": "words"})
        pool = theirs.post("/api/pools", json={"name": "pool"}).json()
        theirs.post(f"/api/pools/{pool['id']}/posts", json={"postIds": [same["id"], mine["id"]]})
        theirs.post(f"/api/posts/{mine['id']}/favorite")
        theirs.put("/api/auth/shares", json={"granteeUsernames": ["test-admin"]})
        self.client.put("/api/auth/shares/declined", json={"username": "leaver", "declined": False})
        token = theirs.post("/api/auth/tokens", json={}).json()["token"]
        self._upload(theirs, THIRD)
        self.assertEqual(theirs.post("/api/uploads/pieces", json={"name": "a.png", "size": 9}).status_code, 200)
        job = theirs.post("/api/upload-jobs", json={"kind": "local", "filename": "b.png"}).json()
        theirs.put(f"/api/upload-jobs/{job['id']}/content", content=picture(THIRD))

        self.assertEqual(self._refusal(theirs.post("/api/account/delete", json={"password": "a guess"})), (403, "wrong_password"))
        self.assertEqual(theirs.get("/api/auth/me").status_code, 200)

        self.assertEqual(theirs.post("/api/account/delete", json={"password": "leaver-password"}).status_code, 200)
        self.assertEqual(theirs.get("/api/auth/me").status_code, 401)
        self.assertEqual(theirs.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code, 401)
        self.assertNotIn("leaver", [user["username"] for user in self.client.get("/api/auth/users").json()])
        self._until_gone(user_id)

        self.assertEqual(self._files() - before, kept)
        still = self.client.get(f"/api/posts/{mine['id']}").json()
        self.assertEqual((still["tags"], self.client.get(still["contentUrl"]).status_code), (["kept"], 200))
        self.assertEqual([post["id"] for post in self.client.get("/api/posts?q=going").json()["results"]], [])
        self._account("leaver")

    def test_the_library_can_be_taken_along_and_only_ones_own(self):
        import io
        import json
        from zipfile import ZipFile

        from app.core import settings

        theirs, _ = self._account("packer")
        self._add(self.client, (5, 5, 5), tags=["not_theirs"])
        self.client.put("/api/auth/shares", json={"granteeUsernames": ["packer"]})
        theirs.put("/api/auth/shares/declined", json={"username": "test-admin", "declined": False})
        post = self._add(
            theirs, OWN, tags=["someone"], tagCategories={"someone": "character"},
            safety="sketchy", source="https://a.test/1",
        )
        with closing(sqlite3.connect(settings.database_path)) as database:  # names an older version kept
            database.execute("UPDATE posts SET filename = ? WHERE id = ?", ('../..\\CON: "caf\u00e9"?\n.png', post["id"]))
            database.commit()
        theirs.post(f"/api/posts/{post['id']}/notes", json={"x": 1, "y": 2, "width": 3, "height": 4, "text": "a \u201cnote\u201d"})
        theirs.post(f"/api/posts/{post['id']}/favorite")
        pool = theirs.post("/api/pools", json={"name": "best"}).json()
        theirs.post(f"/api/pools/{pool['id']}/posts", json={"postIds": [post["id"]]})
        deleted = self._add(theirs, THIRD)
        theirs.delete(f"/api/posts/{deleted['id']}")

        with ZipFile(io.BytesIO(theirs.get("/api/account/export").content)) as archive:
            self.assertIsNone(archive.testzip())
            file, about = archive.namelist()
            self.assertEqual((archive.read(file), about), (picture(OWN), "library.json"))
            library = json.loads(archive.read(about))
        self.assertRegex(file, r'^files/[^<>:"/\\|?*]+\.png$')
        [described] = library["posts"]
        self.assertEqual(
            {key: described[key] for key in ("file", "tags", "rating", "source", "favorite")},
            {"file": file, "tags": [{"name": "someone", "category": "character"}], "rating": "sketchy",
             "source": "https://a.test/1", "favorite": True},
        )
        self.assertEqual(
            described["notes"],
            [{"x": 1, "y": 2, "width": 3, "height": 4, "text": "a \u201cnote\u201d", "author": "packer"}],
        )
        self.assertEqual(library["pools"], [{"name": "best", "description": None, "files": [file]}])

        from fastapi.testclient import TestClient

        self.assertEqual(TestClient(self.client.app).get("/api/account/export").status_code, 401)

    def test_only_an_admin_deletes_others_and_never_the_last_admin(self):
        theirs, user_id = self._account("stays")
        admin_id = self.client.get("/api/auth/me").json()["id"]
        self.assertEqual(theirs.delete(f"/api/admin/users/{admin_id}").status_code, 403)
        own = self.client.delete(f"/api/admin/users/{admin_id}")
        self.assertEqual(self._refusal(own), (400, "own_account"))
        last = self.client.post("/api/account/delete", json={"password": "test-admin-password"})
        self.assertEqual(self._refusal(last), (409, "last_admin"))
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)

        self.assertEqual(self.client.delete(f"/api/admin/users/{user_id}").status_code, 200)
        entry = self.client.get("/api/admin/log").json()["entries"][0]
        self.assertEqual((entry["action"], entry["about"]), ("account_deleted", "stays"))
        # Neither twice nor back.
        self.assertEqual(theirs.get("/api/auth/me").status_code, 401)
        self._until_gone(user_id)
        self.assertEqual(self.client.delete(f"/api/admin/users/{user_id}").status_code, 404)

    def test_the_last_two_admins_do_not_both_go(self):
        first, second = self._account("admin-1", isAdmin=True), self._account("admin-2", isAdmin=True)
        me = self.client.get("/api/auth/me").json()["id"]
        self.assertEqual(first[0].patch(f"/api/auth/users/{me}", json={"isAdmin": False}).status_code, 200)

        def leave(name_and_client):
            name, client = name_and_client
            return client.post("/api/account/delete", json={"password": f"{name}-password"}).status_code

        with ThreadPoolExecutor(2) as both:
            answers = list(both.map(leave, (("admin-1", first[0]), ("admin-2", second[0]))))
        self.assertEqual(sorted(answers), [200, 409])
        stayed = (first, second)[answers.index(409)][0]
        self.assertEqual(stayed.patch(f"/api/auth/users/{me}", json={"isAdmin": True}).status_code, 200)

    def test_what_a_restart_cut_off_is_finished_after_it(self):
        from app.library import leaving, run_backfill

        before = self._files()
        theirs, user_id = self._account("cut-off")
        for color in ((90, 1, 1), (90, 2, 2)):  # files that only this library has
            self._add(theirs, color)
        remove_file, removed = leaving.remove_file, []

        def power_cut(*args, **more):
            if removed:
                raise OSError("power cut")
            removed.append(args)
            remove_file(*args, **more)

        with patch.object(leaving, "_PORTION", 1), patch.object(leaving, "remove_file", power_cut), self.assertLogs("app.core.background"):
            self.client.delete(f"/api/admin/users/{user_id}")
            for _ in range(200):
                if any("deleted account" in failure["what"] for failure in self.client.get("/api/runtime/status").json()["backgroundFailures"]):
                    break
                time.sleep(0.02)
        self.assertIn("posts", self._traces(user_id))

        self.client.portal.call(run_backfill)
        self.assertEqual((self._traces(user_id), self._files() - before), (set(), set()))

    def test_the_tagging_job_ends_before_its_posts_go(self):
        self._enable_auto_tags()
        theirs, user_id = self._account("still-tagging")
        post = self._add(theirs, OWN)
        go_on, running = threading.Event(), threading.Event()
        self.addCleanup(go_on.set)

        def tag(path, _opts):
            running.set()
            go_on.wait(10)
            self.assertTrue(path.exists())
            return self._fake_result()

        with patch("app.ai.post_tagging.tag_media", side_effect=tag), patch("app.ai.jobs._model_unready", return_value=None):
            started = theirs.post("/api/auto-tags/jobs", json={"mode": "selected", "dryRun": False, "postIds": [post["id"]]})
            self.assertEqual(started.status_code, 200, started.text)
            self.assertTrue(running.wait(5))
            self.assertEqual(self.client.delete(f"/api/admin/users/{user_id}").status_code, 200)
            time.sleep(0.5)
            self.assertIn("posts", self._traces(user_id))
            go_on.set()
            self._until_gone(user_id)


if __name__ == "__main__":
    unittest.main()
