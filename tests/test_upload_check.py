"""A file must be the picture or video its name says, whichever way it comes in."""
import io
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import auto_tag_support as support
from media_files import MP4_START, picture, read_as_a_video

PAGE = b"<!DOCTYPE html><html><script>alert(document.cookie)</script></html>"


class UploadCheckTests(support.AutoTagApiTestCase):
    def _stored(self):
        from app.core import settings

        roots = (settings.uploads_dir, settings.posts_dir, settings.cache_dir / "upload-jobs")
        return {path for root in roots if root.exists() for path in root.rglob("*") if path.is_file()}

    def _upload(self, content, name):
        return self.client.post("/api/uploads", files={"content": (name, content)})

    def _finished(self, job):
        deadline = time.monotonic() + 10
        while job["status"] not in {"content_ready", "failed"} and time.monotonic() < deadline:
            time.sleep(0.02)
            job = self.client.get(f"/api/upload-jobs/{job['id']}").json()
        return job

    def _bring_in(self, content, name, mime):
        """The file by every way in; for each, the reason it was refused or None."""
        import httpx

        def site(request):
            if request.url.path == "/api/v1/statuses/1":
                return httpx.Response(200, json={"media_attachments": [{"url": f"https://a.test/{name}"}]})
            if request.url.path.startswith(("/.well-known", "/watch")):
                return httpx.Response(404)
            return httpx.Response(200, content=content, headers={"content-type": mime})

        class FakeYoutubeDL:
            def __init__(self, opts):
                self.opts = opts

            __enter__ = lambda self: self  # noqa: E731
            __exit__ = lambda *_: False  # noqa: E731
            extract_info = lambda *_args, **_kwargs: {"title": "video"}  # noqa: E731

            def download(self, _urls):
                Path(self.opts["outtmpl"].replace(".%(ext)s", ".mp4")).write_bytes(content)

        def answer(response):
            return None if response.status_code == 200 else (response.status_code, str(response.json()["detail"]))

        def job_answer(job):
            return None if job["status"] == "content_ready" else (400, job["error"]["message"])

        ways = {"file": answer(self._upload(content, name))}
        local = self.client.post("/api/upload-jobs", json={"kind": "local", "filename": name, "mimeType": mime}).json()
        sent = self.client.put(f"/api/upload-jobs/{local['id']}/content", content=content)
        ways["file job"] = None if sent.status_code == 200 else (sent.status_code, sent.json()["detail"]["message"])
        with patch("app.core.public_fetch._test_transport", httpx.MockTransport(site)), \
                patch("app.uploads.ytdlp_download.public_youtube_dl", FakeYoutubeDL):
            ways["link"] = answer(self.client.post("/api/uploads/from-url", json={"url": f"https://a.test/{name}"}))
            ways["fediverse"] = answer(self.client.post("/api/uploads/from-fediverse", json={"url": "https://a.test/@neko/1"}))
            if name.endswith(".mp4"):
                ways["yt-dlp"] = answer(self.client.post("/api/uploads/from-ytdlp", json={"url": "https://a.test/watch"}))
            for kind, url in (("direct_url", f"https://a.test/{name}"), ("fediverse", "https://a.test/@neko/1")):
                job = self.client.post("/api/upload-jobs", json={"kind": kind, "sourceUrl": url}).json()
                ways[f"{kind} job"] = job_answer(self._finished(job))
        return ways

    def test_what_is_no_picture_or_video_is_refused_by_every_way_in(self):
        before = self._stored()
        for name, mime, content in (
            ("page.png", "image/png", PAGE),
            ("page.mp4", "video/mp4", PAGE),
            ("cut.jpg", "image/jpeg", b"\xff\xd8\xff" + PAGE),
            ("photo.jpg", "image/jpeg", b"\0\0\0\x18ftypheic" + PAGE),
            ("clip.png", "image/png", MP4_START),
        ):
            for way, refused in self._bring_in(content, name, mime).items():
                with self.subTest(name=name, way=way):
                    self.assertIsNotNone(refused, "it was taken in")
                    self.assertEqual(refused[0], 400, refused)
                    self.assertRegex(refused[1], "^This (file|picture|video) ")
        self.assertEqual(self._stored(), before)

    def test_a_token_from_before_the_check_makes_no_post(self):
        from app.core import settings
        from app.media import pending_uploads

        before = self.client.get("/api/posts").json()["total"]
        tokens = []
        for _ in range(2):
            token = self._upload(picture(), "a.png").json()["token"]
            (settings.uploads_dir / f"{token}.png").write_bytes(PAGE)
            tokens.append(token)
        pending_uploads.upload_tokens.clear()
        created = self.client.post("/api/posts", json={"contentToken": tokens[0], "autoTag": False})
        self.assertEqual(created.status_code, 400, created.text)
        push = {"changes": [{"type": "post", "op": "upsert", "contentToken": tokens[1]}]}
        self.assertEqual(self.client.post("/api/sync/push", json=push).json()["results"][0]["status"], "error")
        self.assertEqual(self.client.get("/api/posts").json()["total"], before)

    def test_a_picture_named_as_another_kind_gets_its_right_type(self):
        jpeg = picture((9, 60, 7), kind="JPEG")
        for way, refused in self._bring_in(jpeg, "really-a-jpeg.png", "image/png").items():
            self.assertIsNone(refused, way)
        token = self._upload(jpeg, "really-a-jpeg.png").json()["token"]
        self.assertEqual(self.client.get(f"/api/uploads/{token}/content").headers["content-type"], "image/jpeg")
        post = self.client.post("/api/posts", json={"contentToken": token, "autoTag": False}).json()
        self.assertEqual(self.client.get(post["contentUrl"]).headers["content-type"], "image/jpeg")

        # What the uploader says a file is does not decide how it is served either.
        job = self.client.post("/api/upload-jobs", json={"kind": "local", "filename": "a.png", "mimeType": "text/html"}).json()
        ready = self.client.put(f"/api/upload-jobs/{job['id']}/content", content=picture()).json()
        served = self.client.get(ready["artifacts"][0]["contentUrl"])
        self.assertEqual(served.headers["content-type"], "image/png")

    def test_a_file_past_a_limit_is_refused(self):
        from app.core import settings

        with patch.object(settings, "max_media_pixels", 10_000):
            self.assertEqual(self._upload(picture(size=(100, 100)), "fits.png").status_code, 200)
            for kind in ("PNG", "JPEG", "GIF", "WEBP"):
                refused = self._upload(picture(size=(101, 100), kind=kind), f"large.{kind.lower()}")
                self.assertEqual(refused.status_code, 400, kind)
                self.assertIn("megapixels", refused.json()["detail"])
        for info, reason in (
            ({"width": 100_000, "height": 100_000}, "megapixels"),
            ({"duration": settings.max_video_seconds + 1.0}, "hours"),
            ({"streams": settings.max_media_streams + 1}, "tracks"),
            ({"width": None}, "cannot be read"),
        ):
            with self.subTest(reason), read_as_a_video(**info), \
                    patch("app.media.upload_check.shutil.which", return_value="ffprobe"):
                refused = self._upload(MP4_START, "clip.mp4")
                self.assertEqual(refused.status_code, 400, refused.text)
                self.assertIn(reason, refused.json()["detail"])

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is not installed")
    def test_real_videos_are_still_taken(self):
        with tempfile.TemporaryDirectory() as raw:
            for name, codec in (("a.mp4", "libx264"), ("a.webm", "libvpx")):
                path = Path(raw) / name
                subprocess.run(
                    ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x48:duration=1", "-c:v", codec,
                     "-pix_fmt", "yuv420p", str(path)], check=True, timeout=60,
                )
                upload = self._upload(path.read_bytes(), name)
                self.assertEqual(upload.status_code, 200, upload.text)
                post = self.client.post("/api/posts", json={"contentToken": upload.json()["token"], "autoTag": False}).json()
                self.assertEqual((post["width"], post["extension"]), (64, path.suffix))
                self.assertEqual(self.client.get(post["thumbUrl"]).status_code, 200)

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is not installed")
    def test_the_picture_that_was_checked_is_the_one_that_is_decoded(self):
        from PIL import Image

        from app.core import settings
        from app.media import convert_video_to_gif, get_video_info, optimize_media_to_temp

        with tempfile.TemporaryDirectory() as raw:
            path = Path(raw) / "two.mp4"  # left to itself FFmpeg takes the second: it is larger, and the default
            subprocess.run(
                ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=128x96:duration=1", "-f", "lavfi", "-i",
                 "testsrc=size=360x480:duration=1", "-map", "0", "-map", "1", "-pix_fmt", "yuv420p", "-c:v", "libx264",
                 "-disposition:v:0", "0", "-disposition:v:1", "default", str(path)], check=True, timeout=60,
            )
            token = self._upload(path.read_bytes(), path.name).json()["token"]
            post = self.client.post("/api/posts", json={"contentToken": token, "autoTag": False}).json()
            self.assertEqual((post["width"], post["height"]), (128, 96))
            shapes = {"thumbnail": Image.open(io.BytesIO(self.client.get(post["thumbUrl"]).content)).size}
            self.assertTrue(convert_video_to_gif(path, Path(raw) / "a.gif"))
            with Image.open(Path(raw) / "a.gif") as gif:
                shapes["GIF"] = gif.size
            smaller = optimize_media_to_temp(path, ".mp4", video_max_dimension=64)
            shapes["smaller copy"] = (get_video_info(smaller["path"])["width"], get_video_info(smaller["path"])["height"])
            for name, (width, height) in shapes.items():
                self.assertAlmostEqual(width / height, 128 / 96, delta=0.05, msg=name)
            with patch.object(settings, "max_media_pixels", 128 * 96):
                refused = self._upload(path.read_bytes(), path.name)
        self.assertEqual(refused.status_code, 400, refused.text)
        self.assertIn("megapixels", refused.json()["detail"])


if __name__ == "__main__":
    unittest.main()
