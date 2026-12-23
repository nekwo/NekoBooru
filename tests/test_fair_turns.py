"""Heavy work is shared out between accounts, and whoever waits too long is told."""
import asyncio
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import httpx

import auto_tag_support as support
from media_files import MP4_START, picture, read_as_a_video


class FairTurnTests(support.AutoTagApiTestCase):
    def _other_account(self, username):
        from fastapi.testclient import TestClient

        login = {"username": username, "password": f"{username}-password1"}
        self.assertEqual(self.client.post("/api/auth/users", json=login).status_code, 200)
        token = self.client.post("/api/auth/token-login", json=login).json()["token"]
        other = TestClient(self.client.app, headers={"Authorization": f"Bearer {token}"})
        other.portal = self.client.portal  # one event loop for both, as on a server
        return other

    def test_one_account_cannot_take_every_slot_for_imports(self):
        from app.core import FairSlots

        go_on, asked = threading.Event(), []
        self.addCleanup(go_on.set)

        async def site(request):
            asked.append(request.url.path)
            if request.url.path == "/slow.png":
                await asyncio.to_thread(go_on.wait, 10)
            if request.url.path == "/missing.png":
                return httpx.Response(404)
            return httpx.Response(200, content=picture(), headers={"content-type": "image/png"})

        def fetch(client, name):
            return client.post("/api/uploads/from-url", json={"url": f"https://a.test/{name}.png"})

        other = self._other_account("importer")
        with patch("app.uploads.routes.imports.network_slots", FairSlots(2, each=1)), \
                patch("app.core.turns._REQUEST_WAIT_SECONDS", 0.3), \
                patch("app.core.public_fetch._test_transport", httpx.MockTransport(site)), \
                ThreadPoolExecutor() as pool:
            slow = pool.submit(fetch, self.client, "slow")
            while not asked:
                time.sleep(0.01)
            told = fetch(self.client, "second")
            self.assertEqual((told.status_code, told.json()["detail"]["code"]), (503, "server_busy"))
            self.assertIn("Retry-After", told.headers)
            self.assertEqual(fetch(other, "theirs").status_code, 200)
            self.assertEqual(asked, ["/slow.png", "/theirs.png"])
            go_on.set()
            self.assertEqual(slow.result().status_code, 200)
            # One that failed gives its slot back too.
            self.assertEqual(fetch(self.client, "missing").status_code, 400)
            self.assertEqual(fetch(self.client, "second").status_code, 200)

    def test_an_import_that_is_asked_for_later_waits_as_long_as_it_takes(self):
        from app.core import FairSlots

        go_on, asked = threading.Event(), []
        self.addCleanup(go_on.set)

        async def site(request):
            asked.append(request.url.path[1:-4])
            if not request.url.path.startswith("/quick"):
                await asyncio.to_thread(go_on.wait, 20)
            return httpx.Response(200, content=picture(), headers={"content-type": "image/png"})

        def fetch(client, name, **later):
            return client.post("/api/uploads/from-url", json={"url": f"https://a.test/{name}.png", **later})

        def later(client, name):
            answer = fetch(client, name, mayAnswerLater=True)
            self.assertEqual(answer.status_code, 202, answer.text)
            return client, f"/api/uploads/imports/{answer.json()['import']['id']}"

        def outcome(client, where):
            for _ in range(200):
                now = client.get(where).json()
                if now["done"]:
                    return now
                time.sleep(0.02)
            self.fail("It never ended")

        other = self._other_account("patient")
        other_id = other.get("/api/auth/me").json()["id"]
        with patch("app.uploads.routes.imports.network_slots", FairSlots(3, each=1)), \
                patch("app.core.turns._REQUEST_WAIT_SECONDS", 0.2), \
                patch("app.uploads.later._ANSWER_WITHIN_SECONDS", 0.3), \
                patch("app.core.public_fetch._test_transport", httpx.MockTransport(site)):
            mine = [later(self.client, name) for name in ("one", "two", "three")]
            self.assertEqual(asked, ["one", "two"])  # more than its share of an idle server, but not all of it
            self.assertEqual(fetch(other, "quick").status_code, 200)
            told = fetch(self.client, "at_once")
            self.assertEqual((told.status_code, told.json()["detail"]["code"]), (503, "server_busy"))
            self.assertEqual(self.client.get(mine[2][1]).json(), {"done": False})

            theirs = [later(other, name) for name in ("four", "five")]
            self.client.patch(f"/api/auth/users/{other_id}", json={"may": {"downloadLinks": False}})
            with patch("app.core.settings.max_unfinished_upload_jobs", 3):
                told = fetch(self.client, "too_many", mayAnswerLater=True)
            self.assertEqual((told.status_code, told.json()["detail"]["code"]), (429, "too_many_jobs"))
            go_on.set()
            for each in (*mine, theirs[0]):
                self.assertIn("token", outcome(*each).get("answer", {}))
            refused = outcome(*theirs[1])["refusal"]
            self.assertEqual((refused["status"], refused["detail"]["code"]), (403, "not_allowed"))
        self.assertEqual(sorted(asked), ["four", "one", "quick", "three", "two"])

    def test_a_pixiv_animation_waits_its_turn_to_be_converted(self):
        from app.core import FairSlots, settings

        go_on, converting = threading.Event(), []
        self.addCleanup(go_on.set)

        def convert(_archive, _frames, destination):
            converting.append(destination)
            go_on.wait(10)
            destination.write_bytes(MP4_START)

        def fetch(client, **later):
            frames = [{"file": "000000.jpg", "delay": 60}]
            body = {"url": "https://i.pximg.net/a.zip", "frames": frames, **later}
            return client.post("/api/uploads/from-pixiv-ugoira", json=body)

        other = self._other_account("animator")
        with patch("app.uploads.pixiv_ugoira.transcode_slots", FairSlots(2, each=1)), \
                patch("app.core.turns._REQUEST_WAIT_SECONDS", 0.3), \
                patch("app.uploads.later._ANSWER_WITHIN_SECONDS", 0.1), \
                patch("app.uploads.pixiv_ugoira.check_ffmpeg_available", return_value=True), \
                patch("app.uploads.pixiv_ugoira.convert_ugoira_zip_to_mp4", side_effect=convert), \
                patch("app.core.public_fetch._test_transport", httpx.MockTransport(lambda _: httpx.Response(200, content=b"zip"))), \
                read_as_a_video(), ThreadPoolExecutor() as pool:
            first = pool.submit(fetch, self.client)
            while not converting:
                time.sleep(0.01)
            theirs = pool.submit(fetch, other)
            waits = f"/api/uploads/imports/{fetch(self.client, mayAnswerLater=True).json()['import']['id']}"
            told = fetch(self.client)
            self.assertEqual((told.status_code, told.json()["detail"]["code"]), (503, "server_busy"))
            self.assertEqual(self.client.get(waits).json(), {"done": False})
            go_on.set()
            self.assertEqual((first.result().status_code, theirs.result().status_code), (200, 200))
            while not (waited := self.client.get(waits).json())["done"]:
                time.sleep(0.01)
            self.assertIn("token", waited["answer"])
        self.assertEqual(self.client.get(f"/api/uploads/{first.result().json()['token']}/content").content, MP4_START)
        self.assertEqual(len(converting), 3)
        self.assertEqual(list(settings.uploads_dir.glob("*.ugoira.zip")), [])

    def test_one_account_cannot_have_all_pictures_decoded_at_once(self):
        from app.core import FairSlots
        from app.media import create_thumbnail

        go_on, decoding = threading.Event(), []
        self.addCleanup(go_on.set)

        def decode(source, *more):
            decoding.append(source.read_bytes())
            go_on.wait(10)
            return create_thumbnail(source, *more)

        def add(client, content):
            token = client.post("/api/uploads", files={"content": ("a.png", content)}).json()["token"]
            return client.post("/api/posts", json={"contentToken": token})

        mine, theirs = [picture((90, 1, shade)) for shade in range(3)], picture((90, 2, 0))
        other = self._other_account("decoder")
        with patch("app.media.in_turn._pictures", FairSlots(2, each=1)), \
                patch("app.library.stored_files.create_thumbnail", decode), ThreadPoolExecutor() as pool:
            answers = [pool.submit(add, self.client, content) for content in mine]
            while not decoding:
                time.sleep(0.01)
            answers.append(pool.submit(add, other, theirs))
            while theirs not in decoding:
                time.sleep(0.01)
            time.sleep(0.3)
            self.assertEqual(len(decoding), 2)
            go_on.set()
            # The others waited, and none was refused.
            self.assertEqual([answer.result().status_code for answer in answers], [200] * 4)

    def test_a_long_list_to_optimize_lets_others_in_between(self):
        from app.core import FairSlots

        go_on, converting = threading.Event(), []
        self.addCleanup(go_on.set)

        def optimize(source, *_args, **_more):
            converting.append(source.stem)
            go_on.wait(10)
            return {"changed": False, "reason": "small enough"}

        def add(client, color):
            token = client.post("/api/uploads", files={"content": ("a.png", picture(color))}).json()["token"]
            return client.post("/api/posts", json={"contentToken": token, "autoTag": False}).json()

        def start(client, *posts):
            body = {"postIds": [post["id"] for post in posts], "imageMaxDimension": 4}
            return client.post("/api/posts/optimize-jobs", json=body).json()["id"]

        def until(client, job, **expected):
            for _ in range(500):
                now = client.get(f"/api/posts/optimize-jobs/{job}").json()
                if expected.items() <= now.items():
                    return
                time.sleep(0.02)
            self.fail(f"{now} never was {expected}")

        other = self._other_account("shrinker")
        mine = [add(self.client, (1, 1, shade)) for shade in (10, 90, 170)]
        theirs = add(other, (1, 200, 1))
        with patch("app.library.optimize.transcode_slots", FairSlots(1)), \
                patch("app.core.turns._REQUEST_WAIT_SECONDS", 0.3), \
                patch("app.library.optimize.optimize_media_to_temp", side_effect=optimize):
            long = start(self.client, *mine)
            while not converting:
                time.sleep(0.01)
            short = start(other, theirs)
            until(other, short, status="running", message=f"Post #{theirs['id']}: waiting for its turn")
            at_once = other.post("/api/posts/bulk-optimize", json={"postIds": [theirs["id"]], "imageMaxDimension": 4}).json()
            self.assertEqual((at_once["failed"], len(converting)), (1, 1))
            self.assertIn("The server is busy", at_once["results"][0]["message"])
            go_on.set()
            until(self.client, long, status="completed", skipped=3)
            until(other, short, status="completed", skipped=1)
        in_order = [post["sha256"] for post in (mine[0], theirs, *mine[1:])]
        self.assertEqual(converting, in_order)

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is not installed")
    def test_a_gif_copy_waits_its_turn(self):
        from app.core import FairSlots

        with tempfile.TemporaryDirectory() as folder:
            video = Path(folder) / "clip.mp4"
            source = ["-f", "lavfi", "-i", "testsrc=size=64x48:duration=1", "-pix_fmt", "yuv420p"]
            subprocess.run(["ffmpeg", "-v", "error", *source, str(video)], check=True, timeout=60)
            upload = self.client.post("/api/uploads", files={"content": ("clip.mp4", video.read_bytes())}).json()
        post = self.client.post("/api/posts", json={"contentToken": upload["token"], "autoTag": False}).json()
        gif = f"/api/media/posts/{post['sha256'][:2]}/{post['sha256']}.mp4?format=gif"
        slots = FairSlots(1)
        with patch("app.library.stored_files.transcode_slots", slots), patch("app.core.turns._REQUEST_WAIT_SECONDS", 0.2):
            with self.client.portal.wrap_async_context_manager(slots.turn(None)):
                told = self.client.get(gif)
                self.assertEqual((told.status_code, told.json()["detail"]["code"]), (503, "server_busy"))
            self.assertEqual(self.client.get(gif).status_code, 200)


if __name__ == "__main__":
    unittest.main()
