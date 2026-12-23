import asyncio
import gzip
import http.server
import io
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from media_files import MP4_START, picture, read_as_a_video


class _ImageHandler(http.server.BaseHTTPRequestHandler):
    body = b""

    def do_GET(self):  # noqa: N802 - http.server naming
        if self.path.startswith("/slow"):
            time.sleep(1.5)
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(self.body)))
        self.end_headers()
        self.wfile.write(self.body)

    def log_message(self, *_args):
        pass


class UrlUploadTests(unittest.TestCase):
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
        from PIL import Image
        from app.main import app
        from app.core.database import reset_engine_for_tests

        reset_engine_for_tests()
        cls.client = TestClient(app)
        cls.client.__enter__()
        boot = cls.client.post(
            "/api/auth/bootstrap-admin", json={"username": "test-admin", "password": "test-admin-password"}
        )
        assert boot.status_code == 200, boot.text

        image = io.BytesIO()
        Image.new("RGB", (300, 300), (12, 200, 90)).save(image, format="PNG")
        _ImageHandler.body = image.getvalue()
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _ImageHandler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        # The stand-in site is on this machine, which pasted links may not reach.
        cls.allow_private = mock.patch("app.core.settings.allow_private_fetch", True)
        cls.allow_private.start()
        cls.image_url = f"http://127.0.0.1:{cls.server.server_address[1]}/picture.png"

    @classmethod
    def tearDownClass(cls):
        cls.allow_private.stop()
        cls.server.shutdown()
        cls.client.__exit__(None, None, None)
        from app.core import get_engine

        asyncio.run(get_engine().dispose())
        for key, value in cls._previous_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        cls.tmp.cleanup()

    def test_download_streams_to_disk_and_reports_progress(self):
        progress_id = "test-progress-0001"
        upload = self.client.post("/api/uploads/from-url", json={"url": self.image_url, "progressId": progress_id})
        self.assertEqual(upload.status_code, 200, upload.text)
        self.assertEqual(upload.json()["size"], len(_ImageHandler.body))

        progress = self.client.get(f"/api/uploads/from-url/progress/{progress_id}")
        self.assertEqual(progress.status_code, 200, progress.text)
        self.assertEqual(
            progress.json(),
            {"received": len(_ImageHandler.body), "total": len(_ImageHandler.body), "done": True},
        )

        created = self.client.post(
            "/api/posts", json={"contentToken": upload.json()["token"], "tags": ["streamed"], "autoTag": False}
        )
        self.assertEqual(created.status_code, 200, created.text)
        self.assertEqual(created.json()["width"], 300)

    def _from_url(self, url, handler, **body):
        import httpx
        from unittest.mock import patch

        with patch("app.core.public_fetch._test_transport", httpx.MockTransport(handler)):
            return self.client.post("/api/uploads/from-url", json={"url": url, **body})

    def test_each_media_host_is_asked_the_way_it_accepts(self):
        import httpx

        seen = []

        def serve(request):
            seen.append(request)
            video = request.url.path.endswith(".mp4")
            return httpx.Response(200, content=MP4_START if video else picture(), headers={"content-type": "video/mp4" if video else "image/png"})

        chan = "https://chan.sankakucomplex.com/en/posts/e8M5Yy3XpMz"
        twimg = "https://pbs.twimg.com/media/HKSUfpEa0AALL8x"
        browser, honest = "Mozilla/5.0", "NekoBooru/"
        for url, page, fetched, referer, agent in (
            # X: the original file. webp has no orig variant (404); 4096x4096 is full size in any format.
            (f"{twimg}?format=jpg&name=900x900", None, f"{twimg}?format=jpg&name=orig", "https://pbs.twimg.com/", browser),
            (f"{twimg}.jpg", None, f"{twimg}.jpg?format=jpg&name=orig", "https://pbs.twimg.com/", browser),
            (f"{twimg}?format=webp&name=large", None, f"{twimg}?format=webp&name=4096x4096", "https://pbs.twimg.com/", browser),
            # Sankaku's CDN only serves its app's referer.
            ("https://v.sankakucomplex.com/a.mp4", chan, None, "https://sankaku.app/", browser),
            # Danbooru and e621 turn away anything posing as a browser.
            ("https://cdn.donmai.us/a.png", None, None, "https://cdn.donmai.us/", honest),
            ("https://static1.e621.net/a.png", None, None, "https://static1.e621.net/", honest),
            ("https://donmai.us.evil.example/a.png?name=900x900", chan, None, chan, browser),
        ):
            with self.subTest(url=url):
                seen.clear()
                with read_as_a_video():
                    response = self._from_url(url, serve, referer=page)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(str(seen[0].url), fetched or url)
                self.assertEqual(seen[0].headers["referer"], referer)
                self.assertTrue(seen[0].headers["user-agent"].startswith(agent), seen[0].headers["user-agent"])

    def test_a_refused_or_non_web_url_is_not_imported(self):
        import httpx

        asked = []

        def hotlink(request):
            asked.append(request.url)
            if request.url.path == "/redirect.png":
                return httpx.Response(200, content=b"placeholder", headers={"content-type": "image/png"})
            return httpx.Response(302, headers={"location": "https://chan.sankakucomplex.com/redirect.png?e=1&m=x"})

        refused = self._from_url("https://s.sankakucomplex.com/o/62/4e/abc.jpg", hotlink)
        self.assertEqual(refused.status_code, 400, refused.text)
        self.assertIn("hotlink placeholder", refused.json()["detail"])
        asked.clear()
        for url in ("file:///etc/passwd", "ftp://example.com/a.png", "https:///a.png", "not a url"):
            self.assertEqual(self._from_url(url, hotlink).status_code, 400, url)
        self.assertEqual(asked, [])

    def test_a_link_cannot_make_the_server_read_its_own_network(self):
        import socket

        port = self.server.server_address[1]
        resolve = socket.getaddrinfo
        lookups = []

        def rebinding(host, *args, **kwargs):
            # A public address when checked, this machine when connected to.
            if host not in ("rebind.test", b"rebind.test"):
                return resolve(host, *args, **kwargs)
            lookups.append(host)
            return resolve("93.184.215.14" if len(lookups) == 1 else "127.0.0.1", *args, **kwargs)

        asked = []
        real_get = _ImageHandler.do_GET
        with mock.patch("app.core.settings.allow_private_fetch", False), mock.patch("app.core.settings.managed", True), \
                mock.patch("socket.getaddrinfo", rebinding), \
                mock.patch.object(_ImageHandler, "do_GET", lambda handler: (asked.append(handler.path), real_get(handler))), \
                mock.patch.object(_ImageHandler, "do_HEAD", lambda handler: asked.append(handler.path), create=True):
            for route in ("from-url", "from-ytdlp"):
                for host in ("127.0.0.1", "localhost", "[::ffff:127.0.0.1]", "rebind.test", "168.63.129.16", "[fec0::1]", "198.18.0.1"):
                    if (route, host) == ("from-ytdlp", "rebind.test"):
                        continue  # its process asks the real name server: see below
                    with self.subTest(route=route, host=host):
                        lookups.clear()
                        response = self.client.post(f"/api/uploads/{route}", json={"url": f"http://{host}:{port}/a.png"})
                        self.assertIn(response.status_code, (400, 500), response.text)
                        self.assertIn("not a public address", response.text)
            lookups.clear()
            with self._youtube_dl({"quiet": True}) as ydl, self.assertRaisesRegex(Exception, "not a public address"):
                ydl.extract_info(f"http://rebind.test:{port}/a.png", download=False)
        self.assertEqual(asked, [])

    @staticmethod
    def _youtube_dl(options):
        """yt-dlp as its process sets it up, but in this one."""
        from app.media import SINGLE_FILE_ONLY
        from app.ytdlp.public import public_youtube_dl

        return public_youtube_dl(options, SINGLE_FILE_ONLY)

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is not installed")
    def test_a_playlist_sent_as_a_video_cannot_name_files_on_the_server(self):
        with tempfile.TemporaryDirectory() as raw, self._youtube_dl({"quiet": True}) as ydl:
            from yt_dlp.postprocessor.ffmpeg import FFmpegPostProcessor, FFmpegPostProcessorError

            folder = Path(raw)
            subprocess.run(
                ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x48:rate=10:duration=1", str(folder / "private.ts")],
                check=True, timeout=60,
            )
            fake = folder / "video.mp4"
            fake.write_text("ffconcat version 1.0\nfile private.ts\n")
            ffmpeg = FFmpegPostProcessor(ydl)
            with self.assertRaises(FFmpegPostProcessorError):
                ffmpeg.run_ffmpeg(str(fake), str(folder / "out.mp4"), ["-c", "copy"])
            ffmpeg.run_ffmpeg(str(folder / "private.ts"), str(folder / "joined.mp4"), ["-c", "copy"])
            self.assertEqual(len(ffmpeg.get_metadata_object(str(folder / "joined.mp4"))["streams"]), 1)

    def test_a_reddit_link_does_not_lead_into_the_servers_network(self):
        import socket

        asked = []

        class Inside(_ImageHandler):
            def do_HEAD(self):  # noqa: N802 - http.server naming
                asked.append(self.path)
                self.send_response(200)
                self.end_headers()

            do_GET = do_HEAD  # noqa: N815 - http.server naming

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Inside)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        resolve = socket.getaddrinfo

        def answered_by_an_attacker(host, *args, **kwargs):
            return resolve("127.0.0.1" if host in ("x.reddit.com", b"x.reddit.com") else host, *args, **kwargs)

        link = f"http://x.reddit.com:{server.server_address[1]}/r/videos/s/x"
        with mock.patch("app.core.settings.allow_private_fetch", False), mock.patch("socket.getaddrinfo", answered_by_an_attacker), \
                mock.patch("app.uploads.clip_jobs.check_ffmpeg_available", return_value=True), \
                mock.patch("app.uploads.clip_jobs.shutil.which", return_value="ffprobe"):
            job = self.client.post("/api/upload-jobs", json={"kind": "remote_clip", "sourceUrl": link}).json()
            deadline = time.monotonic() + 30
            while job["status"] != "failed" and time.monotonic() < deadline:
                time.sleep(0.02)
                job = self.client.get(f"/api/upload-jobs/{job['id']}").json()
        self.assertEqual(asked, [])
        self.assertIn("not a public address", job["error"]["message"])

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is not installed")
    def test_a_clip_cut_by_ffmpeg_cannot_read_the_servers_network(self):
        from app import public_addresses

        with tempfile.TemporaryDirectory() as raw:
            site, private = Path(raw) / "site", Path(raw) / "private"
            site.mkdir()
            private.mkdir()
            subprocess.run(
                ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x48:rate=10:duration=4", "-pix_fmt", "yuv420p",
                 "-g", "10", "-f", "hls", "-hls_time", "1", "-hls_list_size", "0", "-hls_segment_filename", "part%d.ts", "clean.m3u8"],
                check=True, timeout=60, cwd=site,
            )
            shutil.copy(site / "part1.ts", private / "part1.ts")
            asked = []

            class Private(http.server.SimpleHTTPRequestHandler):
                def __init__(self, *args):
                    super().__init__(*args, directory=str(private))

                def do_GET(self):  # noqa: N802 - http.server naming
                    asked.append(self.path)
                    super().do_GET()

                def log_message(self, *_args):
                    pass

            try:
                inside = http.server.ThreadingHTTPServer(("127.0.0.2", 0), Private)
            except OSError:
                self.skipTest("this machine has only one loopback address")
            secret = f"http://127.0.0.2:{inside.server_address[1]}/part1.ts"

            class Site(Private):
                def __init__(self, *args):
                    http.server.SimpleHTTPRequestHandler.__init__(self, *args, directory=str(site))

                def do_GET(self):  # noqa: N802 - http.server naming
                    if self.path == "/moved.ts":
                        self.send_response(302)
                        self.send_header("Location", secret)
                        self.end_headers()
                    else:
                        http.server.SimpleHTTPRequestHandler.do_GET(self)

            outside = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
            clean = (site / "clean.m3u8").read_text(encoding="utf-8")
            (site / "entry.m3u8").write_text(clean.replace("part1.ts", secret), encoding="utf-8")
            (site / "redirect.m3u8").write_text(clean.replace("part1.ts", "moved.ts"), encoding="utf-8")
            for server in (inside, outside):
                threading.Thread(target=server.serve_forever, daemon=True).start()
                self.addCleanup(server.server_close)
                self.addCleanup(server.shutdown)

            def clip(name):
                options = {
                    "quiet": True, "noprogress": True, "outtmpl": str(Path(raw) / f"{name}.%(ext)s"),
                    "force_keyframes_at_cuts": True, "download_ranges": lambda *_: [{"start_time": 0.5, "end_time": 2.5}],
                }
                try:
                    with self._youtube_dl(options) as ydl:
                        ydl.download([f"http://127.0.0.1:{outside.server_address[1]}/{name}.m3u8"])
                except Exception:  # noqa: BLE001 - a refused part may also just leave a hole
                    pass
                return [path for path in Path(raw).glob(f"{name}.*") if path.suffix != ".part" and path.stat().st_size]

            # 127.0.0.1 stands in for a public site, 127.0.0.2 for the server's own network.
            with mock.patch("app.core.settings.allow_private_fetch", False), \
                    mock.patch.object(public_addresses, "_is_public", lambda address: address == "127.0.0.1"), \
                    mock.patch.dict(os.environ, {"no_proxy": "127.0.0.2"}):
                self.assertTrue(clip("clean"), "a clip of a public stream was not saved")
                for name in ("entry", "redirect"):
                    with self.subTest(name):
                        clip(name)
                        self.assertEqual(asked, [])
                        asked.clear()

    def test_a_page_too_large_for_memory_is_not_read(self):
        import httpx

        page = b"<html><title>x</title>" + b" " * 9_000_000
        packed = gzip.compress(page)

        class Hostile(_ImageHandler):
            def do_GET(self):  # noqa: N802 - http.server naming
                moved, unsized = self.path == "/moved", self.path in ("/unsized", "/moved")
                body = packed if self.path == "/packed" else page
                self.send_response(302 if moved else 200)
                self.send_header("Content-Type", "text/html")
                if moved:
                    self.send_header("Location", "/small")
                if not unsized:
                    self.send_header("Content-Length", str(len(body)))
                if self.path == "/packed":
                    self.send_header("Content-Encoding", "gzip")
                self.end_headers()
                if self.command == "GET":
                    try:
                        self.wfile.write(body)
                    except OSError:
                        pass  # broken off

            do_HEAD = do_GET  # noqa: N815 - http.server naming

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hostile)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        for name in ("sized", "unsized", "packed", "moved"):
            with self.subTest(name):
                url = f"http://127.0.0.1:{server.server_address[1]}/{name}"
                answer = self.client.post("/api/uploads/from-ytdlp", json={"url": url})
                self.assertEqual(answer.status_code, 500, answer.text)
                self.assertIn("answer is larger than", answer.text)

        def instance(_request):
            return httpx.Response(200, content=iter_bytes(packed), headers={"content-encoding": "gzip"})

        async def iter_bytes(content):
            yield content

        with mock.patch("app.uploads.fediverse_import._MOST_BYTES", 100_000), \
                mock.patch("app.core.public_fetch._test_transport", httpx.MockTransport(instance)):
            answer = self.client.post("/api/uploads/from-fediverse", json={"url": "https://social.test/@neko/1"})
        self.assertEqual(answer.status_code, 400, answer.text)
        self.assertIn("the answer is too large", answer.text)

    def test_a_file_over_the_limit_is_refused_and_not_kept(self):
        import httpx
        from app.core import settings

        async def body():
            for _ in range(5):
                yield b"x" * 1000

        def serve(request):
            sized = {} if request.url.path == "/unsized.png" else {"content-length": "5000"}
            return httpx.Response(200, content=body(), headers={"content-type": "image/png", **sized})

        def chunked_upload():
            yield b'--edge\r\nContent-Disposition: form-data; name="content"; filename="a.png"\r\n\r\n'
            yield from (b"x" * 1000 for _ in range(5))
            yield b"\r\n--edge--\r\n"

        before = set(settings.uploads_dir.iterdir())
        with mock.patch("app.core.settings.max_direct_upload_size", 3000), \
                mock.patch("app.core.public_fetch._test_transport", httpx.MockTransport(serve)):
            answers = {
                "file": self.client.post("/api/uploads", files={"content": ("a.png", b"x" * 5000)}),
                "file without a length": self.client.post(
                    "/api/uploads", content=chunked_upload(), headers={"content-type": "multipart/form-data; boundary=edge"}
                ),
                **{
                    f"{route} {name}": self.client.post(f"/api/uploads/{route}", json={"url": f"https://img.test/{name}"})
                    for route in ("from-url", "from-ytdlp") for name in ("sized.png", "unsized.png")
                },
            }
            small = self.client.post("/api/uploads", files={"content": ("a.png", picture())})
        for name, answer in answers.items():
            with self.subTest(name):
                self.assertEqual(answer.status_code, 413, answer.text)
        self.assertEqual(small.status_code, 200, small.text)
        kept = {path.name.split(".")[0] for path in set(settings.uploads_dir.iterdir()) - before}
        self.assertEqual(kept, {small.json()["token"]})

    def test_a_video_over_the_limit_is_refused_by_ytdlp_and_not_kept(self):
        from app.core import settings

        class Site(_ImageHandler):
            def do_HEAD(self):  # noqa: N802 - http.server naming
                self.send_error(404)  # or the file is fetched without yt-dlp

            def do_GET(self):  # noqa: N802 - http.server naming
                self.send_response(200)
                self.send_header("Content-Type", "video/mp4")
                if self.path == "/sized.mp4":
                    self.send_header("Content-Length", str(50 * 65_536))
                self.end_headers()
                try:
                    for _ in range(50):
                        self.wfile.write(MP4_START.ljust(65_536, b"x"))
                except OSError:
                    pass  # broken off

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        before = set(settings.uploads_dir.iterdir())
        with mock.patch("app.core.settings.max_direct_upload_size", 300_000), read_as_a_video():
            for name in ("sized.mp4", "unsized.mp4"):
                with self.subTest(name):
                    url = f"http://127.0.0.1:{server.server_address[1]}/{name}"
                    answer = self.client.post("/api/uploads/from-ytdlp", json={"url": url})
                    self.assertEqual(answer.status_code, 413, answer.text)
        self.assertEqual(set(settings.uploads_dir.iterdir()), before)

    def test_the_same_file_cannot_download_twice_at_once(self):
        slow_url = self.image_url.replace("/picture.png", "/slow.png")
        first = {}
        worker = threading.Thread(
            target=lambda: first.update(response=self.client.post("/api/uploads/from-url", json={"url": slow_url}))
        )
        worker.start()
        time.sleep(0.5)
        second = self.client.post("/api/uploads/from-url", json={"url": slow_url})
        worker.join()

        self.assertEqual(second.status_code, 409, second.text)
        self.assertIn("already downloading", second.json()["detail"])
        self.assertEqual(first["response"].status_code, 200, first["response"].text)
        # Finished downloads release the file again.
        again = self.client.post("/api/uploads/from-url", json={"url": slow_url})
        self.assertEqual(again.status_code, 200, again.text)

    def test_a_slow_download_goes_on_after_the_answer_and_only_its_account_hears_of_it(self):
        from fastapi.testclient import TestClient

        login = {"username": "download-snoop", "password": "download-snoop-password"}
        self.assertEqual(self.client.post("/api/auth/users", json=login).status_code, 200)
        token = self.client.post("/api/auth/token-login", json=login).json()["token"]
        other = TestClient(self.client.app, headers={"Authorization": f"Bearer {token}"})
        other.portal = self.client.portal

        def outcome(url):
            answer = self.client.post("/api/uploads/from-url", json={"url": url, "mayAnswerLater": True})
            self.assertEqual(answer.status_code, 202, answer.text)
            where = f"/api/uploads/imports/{answer.json()['import']['id']}"
            self.assertEqual(self.client.get(where).json(), {"done": False})
            for _ in range(100):
                time.sleep(0.1)
                if (now := self.client.get(where).json())["done"]:
                    break
            self.assertEqual(other.get(where).status_code, 404)
            return now

        slow_url = self.image_url.replace("/picture.png", "/slow-later.png")
        with mock.patch("app.uploads.later._ANSWER_WITHIN_SECONDS", 0.2):
            fetched = outcome(slow_url)
            with mock.patch("app.core.settings.max_direct_upload_size", 10):
                refused = outcome(slow_url)
        self.assertEqual(refused["refusal"]["status"], 413)
        file = f"/api/uploads/{fetched['answer']['token']}/content"
        self.assertEqual(self.client.get(file).content, _ImageHandler.body)

    def test_signed_sankaku_links_to_one_file_count_as_the_same_download(self):
        from urllib.parse import urlparse
        from app.uploads.media_sites import download_key

        first = urlparse("https://v.sankakucomplex.com/data/ae/65/ae65.mp4?e=1&expires=1&m=a&token=x")
        second = urlparse("https://v.sankakucomplex.com/data/ae/65/ae65.mp4?e=2&expires=2&m=b&token=y")
        other = urlparse("https://example.com/a.mp4?v=1")
        self.assertEqual(download_key(first), download_key(second))
        self.assertNotEqual(download_key(other), download_key(urlparse("https://example.com/a.mp4?v=2")))

    def test_unknown_or_unfollowed_download_has_no_progress(self):
        self.assertEqual(self.client.get("/api/uploads/from-url/progress/not-a-real-id").status_code, 404)
        # A bad id is simply not followed; the download itself still works.
        upload = self.client.post("/api/uploads/from-url", json={"url": self.image_url, "progressId": "../x"})
        self.assertEqual(upload.status_code, 200, upload.text)
        self.assertEqual(self.client.get("/api/uploads/from-url/progress/..%2Fx").status_code, 404)


if __name__ == "__main__":
    unittest.main()
