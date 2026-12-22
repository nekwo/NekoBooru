"""Heavy work is shared out between accounts, and whoever waits too long is told."""
import asyncio
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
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
                patch("app.uploads.public_fetch._test_transport", httpx.MockTransport(site)), \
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

    def test_a_pixiv_animation_waits_its_turn_to_be_converted(self):
        from app.core import FairSlots, settings

        go_on, converting = threading.Event(), []
        self.addCleanup(go_on.set)

        def convert(_archive, _frames, destination):
            converting.append(destination)
            go_on.wait(10)
            destination.write_bytes(MP4_START)

        def fetch(client):
            frames = [{"file": "000000.jpg", "delay": 60}]
            return client.post("/api/uploads/from-pixiv-ugoira", json={"url": "https://i.pximg.net/a.zip", "frames": frames})

        other = self._other_account("animator")
        with patch("app.uploads.pixiv_ugoira.transcode_slots", FairSlots(2, each=1)), \
                patch("app.core.turns._REQUEST_WAIT_SECONDS", 0.3), \
                patch("app.uploads.pixiv_ugoira.check_ffmpeg_available", return_value=True), \
                patch("app.uploads.pixiv_ugoira.convert_ugoira_zip_to_mp4", side_effect=convert), \
                patch("app.uploads.public_fetch._test_transport", httpx.MockTransport(lambda _: httpx.Response(200, content=b"zip"))), \
                read_as_a_video(), ThreadPoolExecutor() as pool:
            first = pool.submit(fetch, self.client)
            while not converting:
                time.sleep(0.01)
            theirs = pool.submit(fetch, other)
            told = fetch(self.client)
            self.assertEqual((told.status_code, told.json()["detail"]["code"]), (503, "server_busy"))
            go_on.set()
            self.assertEqual((first.result().status_code, theirs.result().status_code), (200, 200))
        self.assertEqual(len(converting), 2)
        self.assertEqual(list(settings.uploads_dir.glob("*.ugoira.zip")), [])


if __name__ == "__main__":
    unittest.main()
