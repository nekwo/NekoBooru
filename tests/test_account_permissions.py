"""What an admin allows an account, and that the server refuses the rest."""
from __future__ import annotations

import threading
import time
import unittest
from unittest.mock import patch

import auto_tag_support as support
from media_files import picture


class AccountPermissionTests(support.AutoTagApiTestCase):
    def _account(self, name: str):
        """Its client and its id."""
        from fastapi.testclient import TestClient

        login = {"username": name, "password": f"{name}-password"}
        made = self.client.post("/api/auth/users", json=login)
        self.assertEqual(made.status_code, 200, made.text)
        token = self.client.post("/api/auth/token-login", json=login).json()["token"]
        theirs = TestClient(self.client.app, headers={"Authorization": f"Bearer {token}"})
        theirs.portal = self.client.portal  # one event loop for both, as on a server
        return theirs, made.json()["id"]

    def _allow(self, user_id: int, **may) -> dict:
        changed = self.client.patch(f"/api/auth/users/{user_id}", json={"may": may})
        self.assertEqual(changed.status_code, 200, changed.text)
        return changed.json()["may"]

    def _upload(self, client, color=(1, 2, 3)):
        return client.post("/api/uploads", files={"content": ("a.png", picture(color), "image/png")}).json()["token"]

    def _assert_refused(self, client, code: str, *requests):
        for method, path, body in requests:
            answer = client.request(method, path, json=body)
            self.assertEqual(answer.status_code, 403, f"{path}: {answer.text}")
            self.assertEqual(answer.json()["detail"]["code"], code, path)

    def test_a_tick_is_the_admins_to_give_and_is_told_to_the_account(self):
        theirs, user_id = self._account("ticked")
        everything = {"browseBoorus": True, "downloadLinks": True, "useAi": True}
        self.assertEqual(self._allow(user_id), {**everything, "addToServerLibrary": False})
        self.assertEqual(theirs.patch(f"/api/auth/users/{user_id}", json={"may": everything}).status_code, 403)

        self.client.put("/api/settings/booru-search", json={"enabled": True})
        self.addCleanup(self.client.put, "/api/settings/booru-search", json={"enabled": False})
        self.assertEqual(theirs.get("/api/auth/me").json()["may"], {**everything, "addToServerLibrary": False})
        self._allow(user_id, browseBoorus=False)
        me = theirs.get("/api/auth/me").json()
        self.assertEqual((me["may"]["browseBoorus"], me["canBrowseBoorus"], me["may"]["useAi"]), (False, False, True))
        entry = self.client.get("/api/admin/log").json()["entries"][0]
        self.assertEqual((entry["action"], entry["about"]), ("account_may_changed", "ticked: browseBoorus not allowed"))

    def test_without_the_booru_tick_no_booru_is_asked(self):
        theirs, user_id = self._account("no-boorus")
        self.client.put("/api/settings/booru-search", json={"enabled": True})
        self.addCleanup(self.client.put, "/api/settings/booru-search", json={"enabled": False})
        self._allow(user_id, browseBoorus=False)
        self._assert_refused(
            theirs, "booru_search_disabled",
            ("GET", "/api/booru-search/safebooru", None),
            ("GET", "/api/site-imports/gelbooru/1", None),
            ("POST", "/api/site-imports/gelbooru-search", {}),
            ("POST", "/api/site-imports/danbooru-names", {}),
            ("POST", "/api/uploads/from-url", {"url": "https://cdn.donmai.us/original/a.png"}),
            ("POST", "/api/uploads/from-ytdlp", {"url": "https://chan.sankakucomplex.com/posts/1"}),
            ("POST", "/api/upload-jobs", {"kind": "direct_url", "sourceUrl": "https://img3.gelbooru.com/a.png"}),
            ("GET", "/api/posts/1/online-matches", None),
            ("POST", "/api/tag-aliases/danbooru-sync/preview", None),
        )
        # What is helped by a booru works without one.
        theirs.post("/api/tags", json={"name": "kokoro_(doa)"})
        with patch("app.tags.search.suggest_tags") as suggested, patch("app.tags.router.lookup_sankaku_name") as looked_up:
            tags = theirs.get("/api/tags/autocomplete?q=kokoro&includeRemote=true&forceRemote=true").json()
            name = theirs.post("/api/tags/kokoro_doa/sankaku-name").json()
        self.assertEqual(([tag["name"] for tag in tags["tags"]], name), (["kokoro_doa"], {"sankakuName": "kokoro_(doa)", "found": False}))
        suggested.assert_not_called()
        looked_up.assert_not_called()

    def test_without_the_link_tick_the_server_fetches_boorus_only(self):
        import httpx

        theirs, user_id = self._account("no-links")
        self._allow(user_id, downloadLinks=False)
        self._assert_refused(
            theirs, "not_allowed",
            ("POST", "/api/uploads/from-url", {"url": "https://img.test/a.png"}),
            ("POST", "/api/uploads/from-url", {"url": "https://cdn.donmai.us@img.test/a.png"}),
            ("POST", "/api/uploads/from-ytdlp", {"url": "https://youtu.be/a"}),
            ("POST", "/api/uploads/from-pixiv-ugoira", {"url": "https://i.pximg.net/a.zip", "frames": []}),
            ("POST", "/api/uploads/from-fediverse", {"url": "https://social.test/1"}),
            ("POST", "/api/upload-jobs", {"kind": "direct_url", "sourceUrl": "https://img.test/a.png"}),
            ("POST", "/api/upload-jobs", {"kind": "fediverse", "sourceUrl": "https://social.test/1"}),
            ("POST", "/api/upload-jobs", {"kind": "remote_clip", "sourceUrl": "https://youtu.be/a"}),
        )
        site = httpx.MockTransport(lambda _: httpx.Response(200, content=picture(), headers={"content-type": "image/png"}))
        with patch("app.core.public_fetch._test_transport", site):
            imported = theirs.post("/api/uploads/from-url", json={"url": "https://cdn.donmai.us/original/a.png"})
        self.assertEqual(imported.status_code, 200, imported.text)
        self.assertEqual(theirs.post("/api/upload-jobs", json={"kind": "local", "filename": "a.png"}).status_code, 202)

    def test_a_download_still_waiting_when_the_tick_goes_does_not_start(self):
        import asyncio

        import httpx
        from app.core import FairSlots

        theirs, user_id = self._account("waits-for-a-slot")
        go_on, asked = threading.Event(), []
        self.addCleanup(go_on.set)

        async def site(request):
            asked.append(request.url.path)
            await asyncio.to_thread(go_on.wait, 10)
            return httpx.Response(200, content=picture(), headers={"content-type": "image/png"})

        with patch("app.uploads.file_jobs.network_slots", FairSlots(1)), \
                patch("app.core.public_fetch._test_transport", httpx.MockTransport(site)):
            jobs = []
            for name in ("first", "second"):
                job = theirs.post("/api/upload-jobs", json={"kind": "direct_url", "sourceUrl": f"https://a.test/{name}.png"})
                jobs.append(job.json()["id"])
                self._until(lambda: asked)
            self._allow(user_id, downloadLinks=False)
            go_on.set()
            ended = self._until(lambda: (job := theirs.get(f"/api/upload-jobs/{jobs[1]}").json())["status"] == "failed" and job)
            self.assertEqual(ended["error"]["code"], "not_allowed")
        self.assertEqual(asked, ["/first.png"])

    def _until(self, found):
        for _ in range(250):
            if answer := found():
                return answer
            time.sleep(0.02)
        self.fail("it did not happen")

    def test_without_the_ai_tick_no_model_runs(self):
        self._enable_auto_tags()
        theirs, user_id = self._account("no-ai")
        token = self._upload(theirs)
        post = theirs.post("/api/posts", json={"contentToken": self._upload(theirs, (9, 9, 9))}).json()
        self._allow(user_id, useAi=False)
        with patch("app.ai.post_tagging.tag_media", side_effect=AssertionError("a model ran")):
            self._assert_refused(
                theirs, "not_allowed",
                ("GET", f"/api/uploads/{token}/auto-tags", None),
                ("POST", f"/api/uploads/{token}/auto-tags/preview", {}),
                ("POST", f"/api/uploads/{token}/auto-tags/preview/start", {}),
                ("POST", f"/api/posts/{post['id']}/auto-tags/preview", {}),
                ("POST", f"/api/posts/{post['id']}/auto-tags/apply", {}),
                ("POST", "/api/auto-tags/jobs", {"mode": "all"}),
            )
            made = theirs.post("/api/posts", json={"contentToken": token, "tags": ["mine"], "autoTag": True})
        self.assertEqual((made.status_code, made.json()["tags"]), (200, ["mine"]), made.text)
        self.assertIn("not allowed", made.json()["autoTagWarning"])

    def test_a_tagging_job_still_waiting_when_the_tick_goes_does_not_start(self):
        self._enable_auto_tags()
        theirs, user_id = self._account("waits-for-the-ai")
        mine = self._upload_image_post()
        waiting = theirs.post("/api/posts", json={"contentToken": self._upload(theirs, (7, 7, 7))}).json()
        go_on, tagged = threading.Event(), []
        self.addCleanup(go_on.set)

        def tag(path, _opts):
            tagged.append(path.stem)
            go_on.wait(10)
            return self._fake_result()

        with patch("app.ai.post_tagging.tag_media", side_effect=tag), patch("app.ai.jobs._model_unready", return_value=None):
            for client, post in ((self.client, mine), (theirs, waiting)):
                job = client.post("/api/auto-tags/jobs", json={"mode": "selected", "postIds": [post["id"]]})
                self.assertEqual(job.status_code, 200, job.text)
                self._until(lambda: tagged)
            self._allow(user_id, useAi=False)
            go_on.set()
            ended = self._until(lambda: (row := theirs.get(f"/api/auto-tags/jobs/{job.json()['id']}").json())["finishedAt"] and row)
        self.assertEqual((ended["status"], tagged), ("failed", [mine["sha256"]]))

    def test_work_under_way_ends_when_its_account_is_deactivated(self):
        import asyncio
        from concurrent.futures import ThreadPoolExecutor

        from app.library import create_post
        from app.uploads.job_state import _subscribers

        self._enable_auto_tags()

        def deactivate(user_id):
            changed = self.client.patch(f"/api/auth/users/{user_id}", json={"isActive": False})
            self.assertEqual(changed.status_code, 200, changed.text)

        def begin(name):
            theirs, user_id = self._account(name)
            files = [{"content": ("a.png", picture((user_id, shade, 5), (300, 300)))} for shade in (1, 90)]
            tokens = [theirs.post("/api/uploads", files=file).json()["token"] for file in files]
            posts = [theirs.post("/api/posts", json={"contentToken": token}).json() for token in tokens]
            return theirs, user_id, [post["id"] for post in posts], [post["sha256"] for post in posts]

        with self.subTest("tagging"):
            theirs, user_id, ids, hashes = begin("leaves-the-ai")
            tagged = []

            def tag(path, _opts):
                tagged.append(path.stem)
                deactivate(user_id)
                return self._fake_result()

            with patch("app.ai.post_tagging.tag_media", side_effect=tag), \
                    patch("app.ai.jobs._model_unready", return_value=None):
                job = theirs.post("/api/auto-tags/jobs", json={"mode": "selected", "postIds": ids}).json()["id"]
                self._until(lambda: not self._stored("SELECT 1 FROM auto_tag_jobs WHERE id = ? AND finished_at IS NULL", job))
            self.assertEqual(tagged, hashes[:1])

        with self.subTest("optimizing"):
            from app.library.optimize import _tasks
            from app.media import optimize_media_to_temp

            theirs, user_id, ids, hashes = begin("leaves-the-optimiser")
            asked = []

            def smaller(source, *args, **more):
                asked.append(source.stem)
                deactivate(user_id)
                return optimize_media_to_temp(source, *args, **more)

            with patch("app.library.optimize.optimize_media_to_temp", side_effect=smaller):
                theirs.post("/api/posts/optimize-jobs", json={"postIds": ids, "imageMaxDimension": 100})
                self._until(lambda: asked and not _tasks)
            files = [sha256 for (sha256,) in self._stored("SELECT sha256 FROM posts WHERE owner_id = ? ORDER BY id", user_id)]
            self.assertEqual((asked, files), (hashes[:1], hashes))

        with self.subTest("uploading"):
            theirs, user_id, *_ = begin("leaves-an-upload")
            content = picture((user_id, 200, 5))
            made = theirs.post("/api/upload-jobs", json={"kind": "local", "filename": "a.png", "size": len(content)}).json()
            path = f"/api/upload-jobs/{made['id']}"
            ready = theirs.put(f"{path}/content", content=content).json()

            async def once_it_is_deactivated(*args):
                await asyncio.to_thread(deactivate, user_id)
                return await create_post(*args)

            with ThreadPoolExecutor(1) as pool, patch("app.uploads.publish.create_post", once_it_is_deactivated):
                listening = pool.submit(theirs.get, f"{path}/events")
                self._until(lambda: _subscribers)
                body = {"artifactId": ready["artifacts"][0]["id"], "revision": ready["revision"]}
                self.assertEqual(theirs.post(f"{path}/publish", json=body).status_code, 202)
                ended = self._until(lambda: self._stored("SELECT status, error_json FROM upload_jobs WHERE id = ? AND status = 'failed'", made["id"]))
                self.assertIn("not_allowed", ended[0][1])
                self.assertNotIn("not_allowed", listening.result(10).text)
            self.assertEqual(len(self._stored("SELECT 1 FROM posts WHERE owner_id = ?", user_id)), 2)

    def _stored(self, query, *values):
        import sqlite3
        from contextlib import closing

        from app.core import settings

        with closing(sqlite3.connect(settings.database_path)) as database:
            return database.execute(query, values).fetchall()

    def _limit(self, user_id: int, limit: int | None) -> dict:
        changed = self.client.patch(f"/api/auth/users/{user_id}", json={"storageLimit": limit})
        self.assertEqual(changed.status_code, 200, changed.text)
        return changed.json()

    def _refusal(self, answer) -> tuple[int, str]:
        return answer.status_code, answer.json()["detail"]["code"]

    def test_a_storage_limit_stops_what_comes_after_it_is_reached(self):
        from app.core import settings

        theirs, user_id = self._account("limited")
        first, second, third = picture((1, 1, 1)), picture((2, 2, 2), (50, 50)), picture((3, 3, 3))

        def add(content):
            token = theirs.post("/api/uploads", files={"content": ("a.png", content, "image/png")}).json()["token"]
            return theirs.post("/api/posts", json={"contentToken": token})

        larger = theirs.post("/api/uploads", files={"content": ("a.png", second, "image/png")}).json()["token"]
        waiting = theirs.post("/api/uploads", files={"content": ("a.png", third, "image/png")}).json()["token"]
        post = add(first).json()
        shown = self._limit(user_id, len(first) + len(second) - 1)
        self.assertEqual((shown["storageUsed"], shown["storageLimit"]), (len(first), len(first) + len(second) - 1))
        self.assertEqual(self._refusal(theirs.post("/api/posts", json={"contentToken": larger})), (403, "storage_limit_reached"))
        kept = [path for path in settings.posts_dir.rglob("*.png") if path.read_bytes() == second]
        self.assertEqual(kept, [])

        # Below what is used: nothing goes, nothing comes, by any door.
        self._limit(user_id, 10)
        self.assertEqual(theirs.get("/api/account/storage").json(), {"used": len(first), "limit": 10, "deleted": 0})
        self.assertEqual(theirs.get(f"/api/posts/{post['id']}").status_code, 200)
        for answer in (
            theirs.post("/api/posts", json={"contentToken": waiting}),
            theirs.post("/api/uploads", files={"content": ("a.png", third, "image/png")}),
            theirs.post("/api/uploads/from-url", json={"url": "https://img.test/a.png"}),
            theirs.post("/api/upload-jobs", json={"kind": "local", "filename": "a.png"}),
        ):
            self.assertEqual(self._refusal(answer), (403, "storage_limit_reached"))
        # A deleted post still has its file, so it takes the same room whether it is restored or not.
        theirs.delete(f"/api/posts/{post['id']}")
        self.assertEqual(theirs.get("/api/account/storage").json()["used"], len(first))
        self.assertEqual(theirs.post(f"/api/posts/{post['id']}/restore").status_code, 200)
        self.assertEqual(theirs.patch(f"/api/auth/users/{user_id}", json={"storageLimit": None}).status_code, 403)

    def test_what_waits_to_become_a_post_takes_room_once(self):
        import httpx

        from app.core import settings

        def files():
            return {path for root in (settings.uploads_dir, settings.cache_dir) for path in root.rglob("*") if path.is_file()}

        def site(request):
            if request.url.path == "/api/v1/statuses/1":
                attached = [{"url": f"https://img.test/{name}.png"} for name in range(6)]
                return httpx.Response(200, json={"media_attachments": attached})
            if request.method == "HEAD" or request.url.host == "social.test":
                return httpx.Response(404)
            content = [picture((8, 8, 8))]  # of a size it does not say

            async def body():
                yield content[0]
            return httpx.Response(200, content=body(), headers={"content-type": "image/png"})

        theirs, user_id = self._account("many-waiting")
        size = len(picture((8, 8, 9)))  # as all of these are
        self._limit(user_id, 5 * size - 1)
        token = self._upload(theirs, (8, 8, 9))
        job = theirs.post("/api/upload-jobs", json={"kind": "local", "filename": "a.png"}).json()
        in_job = theirs.put(f"/api/upload-jobs/{job['id']}/content", content=picture((8, 8, 3))).json()
        pieces = theirs.post("/api/uploads/pieces", json={"name": "a.png", "size": size}).json()["id"]
        theirs.put(f"/api/uploads/pieces/{pieces}?offset=0", content=picture((8, 8, 4)))
        last = theirs.post("/api/uploads/pieces", json={"name": "a.png", "size": size})

        def refused_everywhere():
            before = files()
            empty = theirs.post("/api/upload-jobs", json={"kind": "local", "filename": "a.png"}).json()
            with patch("app.core.public_fetch._test_transport", httpx.MockTransport(site)):
                answers = [
                    theirs.post("/api/uploads", files={"content": ("a.png", picture((8, 8, 5)))}),
                    theirs.post("/api/uploads/from-url", json={"url": "https://img.test/a.png"}),
                    theirs.post("/api/uploads/from-fediverse", json={"url": "https://social.test/@neko/1"}),
                    theirs.put(f"/api/upload-jobs/{empty['id']}/content", content=iter([picture((8, 8, 6))])),
                    theirs.post("/api/uploads/pieces", json={"name": "a.png", "size": size}),
                ]
            theirs.delete(f"/api/upload-jobs/{empty['id']}")
            self.assertEqual([self._refusal(answer) for answer in answers], [(403, "storage_limit_reached")] * 5)
            self.assertEqual(files(), before)

        self.assertEqual(last.status_code, 200, last.text)
        refused_everywhere()
        # Finished, published by the job that still has the file, or made into a post: the room is the same.
        self.assertEqual(theirs.post(f"/api/uploads/pieces/{pieces}/finish").status_code, 200)
        publish = {"artifactId": in_job["artifacts"][0]["id"], "revision": in_job["revision"]}
        theirs.post(f"/api/upload-jobs/{job['id']}/publish", json=publish)
        ended = self._until(lambda: (now := theirs.get(f"/api/upload-jobs/{job['id']}").json())["status"] == "completed" and now)
        self.assertEqual(theirs.post("/api/posts", json={"contentToken": token}).status_code, 200)
        self.assertEqual(theirs.get("/api/account/storage").json()["used"], 2 * size, ended)
        refused_everywhere()
        theirs.delete(f"/api/uploads/pieces/{last.json()['id']}")
        self.assertEqual(theirs.post("/api/uploads", files={"content": ("a.png", picture((8, 8, 7)))}).status_code, 200)

    def test_two_uploads_at_once_do_not_both_take_the_last_room(self):
        from concurrent.futures import ThreadPoolExecutor

        from app.library import stored_files

        theirs, user_id = self._account("two-at-once")
        files = [picture((9, 1, shade)) for shade in (1, 2)]
        tokens = [self._upload(theirs, (9, 1, shade)) for shade in (1, 2)]
        self._limit(user_id, max(map(len, files)))
        both_checked, make_thumbnail = threading.Barrier(2), stored_files.make_thumbnail

        def thumbnail_once_both_are_here(*args):
            both_checked.wait(10)
            return make_thumbnail(*args)

        with patch("app.library.stored_files.make_thumbnail", thumbnail_once_both_are_here), ThreadPoolExecutor(2) as pool:
            answers = list(pool.map(lambda token: theirs.post("/api/posts", json={"contentToken": token}), tokens))
        self.assertEqual(sorted(answer.status_code for answer in answers), [200, 403], [a.text for a in answers])


if __name__ == "__main__":
    unittest.main()
