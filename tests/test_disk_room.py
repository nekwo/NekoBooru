"""A disk that is nearly full takes nothing new, and the admin is told in time."""
import unittest
from collections import namedtuple
from unittest.mock import patch

import auto_tag_support as support
from media_files import picture

GB = 1024**3
Usage = namedtuple("Usage", "total used free")


def disk_with(free: int):
    return patch("app.core.disk_room.shutil.disk_usage", return_value=Usage(100 * GB, 100 * GB - free, free))


class DiskRoomTests(support.AutoTagApiTestCase):
    def _disk(self):
        return self.client.get("/api/runtime/status").json()["disk"]

    def _upload(self):
        return self.client.post("/api/uploads", files={"content": ("a.png", picture())})

    def test_a_full_disk_refuses_everything_new_and_says_why(self):
        import httpx
        from app.core import settings

        asked = []
        site = httpx.MockTransport(lambda request: asked.append(request.url) or httpx.Response(200))
        waiting = self.client.post("/api/upload-jobs", json={"kind": "local", "filename": "a.png"}).json()
        before = set(settings.uploads_dir.iterdir())
        frames = {"url": "https://i.pximg.net/a.zip", "frames": [{"file": "0.jpg", "delay": 60}]}
        with disk_with(GB - 1), patch("app.uploads.public_fetch._test_transport", site):
            answers = {
                "file": self._upload(),
                "waiting job": self.client.put(f"/api/upload-jobs/{waiting['id']}/content", content=picture()),
                "from-pixiv-ugoira": self.client.post("/api/uploads/from-pixiv-ugoira", json=frames),
                **{route: self.client.post(f"/api/uploads/{route}", json={"url": "https://a.test/1"})
                   for route in ("from-url", "from-ytdlp", "from-fediverse")},
                **{kind: self.client.post("/api/upload-jobs", json={
                    "kind": kind, "filename": "a.png", "sourceUrl": "https://youtu.be/test",
                }) for kind in ("local", "direct_url", "fediverse", "remote_clip")},
            }
        for way, answer in answers.items():
            with self.subTest(way):
                self.assertEqual(answer.status_code, 507, answer.text)
                self.assertIn("out of disk space", answer.text)
        self.assertEqual(asked, [])
        self.assertEqual(set(settings.uploads_dir.iterdir()), before)
        self.assertEqual(self._upload().status_code, 200)

    def test_a_download_stops_when_the_disk_fills_up(self):
        import httpx
        from app.core import settings

        frees = iter([Usage(100 * GB, 0, 2 * GB)] * 4)

        async def body():
            for _ in range(20):
                yield b"x" * 300_000

        site = httpx.MockTransport(lambda _request: httpx.Response(200, content=body(), headers={"content-type": "image/png"}))
        before = set(settings.uploads_dir.iterdir())
        with patch("app.uploads.public_fetch._test_transport", site), \
                patch("app.core.disk_room.shutil.disk_usage", side_effect=lambda _folder: next(frees, Usage(100 * GB, 0, 0))):
            answer = self.client.post("/api/uploads/from-url", json={"url": "https://a.test/a.png"})
        self.assertEqual(answer.status_code, 507, answer.text)
        self.assertEqual(set(settings.uploads_dir.iterdir()), before)

    def test_diagnostics_show_the_room_left_and_warn_before_uploads_are_refused(self):
        self.assertGreater(self._disk()["totalBytes"], 0)  # the real one
        for free, warning in ((50 * GB, None), (2 * GB, "nearly full"), (GB // 2, "refused")):
            with disk_with(free):
                disk = self._disk()
                self.assertEqual(disk["freeBytes"], free)
                self.assertIn(warning or "None", str(disk["warning"]))
                self.assertEqual(self._upload().status_code, 507 if free < GB else 200)


if __name__ == "__main__":
    unittest.main()
