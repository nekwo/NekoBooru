"""yt-dlp in a process of its own: what it is given, what it may use, and that nothing of it stays."""
import http.server
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import auto_tag_support as support
from media_files import MP4_START, read_as_a_video
from needed_tools import needs_ffmpeg

COOKIES = "# Netscape HTTP Cookie File\n127.0.0.1\tFALSE\t/\tFALSE\t0\tauth_token\tsecret-login\n"


class _Site(http.server.BaseHTTPRequestHandler):
    """/video wants a login, /hangs never answers, /endless is a video without end."""

    protocol_version = "HTTP/1.0"

    def do_HEAD(self):  # noqa: N802 - http.server naming
        self.send_error(404)  # or the file is fetched without yt-dlp

    def do_GET(self):  # noqa: N802 - http.server naming
        site = self.server
        by_ffmpeg = "Icy-MetaData" in self.headers
        site.asked.append((self.path, by_ffmpeg))
        if self.path == "/hangs":
            site.stop.wait(60)
            return
        if self.path == "/video" and "auth_token=secret-login" not in (self.headers.get("Cookie") or ""):
            self.send_error(403)
            return
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4" if self.path == "/video" else "video/mp2t")
        self.end_headers()
        if self.path == "/video":
            self.wfile.write(MP4_START)
            return
        try:
            while not site.stop.wait(0.02):
                self.wfile.write(site.video)
        except OSError:
            if by_ffmpeg:
                site.ffmpeg_gone.set()

    def log_message(self, *_args):
        pass


class YtdlpProcessTests(support.AutoTagApiTestCase):
    def setUp(self):
        self.site = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Site)
        self.site.asked, self.site.video = [], b""
        self.site.stop, self.site.ffmpeg_gone = threading.Event(), threading.Event()
        threading.Thread(target=self.site.serve_forever, daemon=True).start()
        self.addCleanup(self.site.server_close)
        self.addCleanup(self.site.shutdown)
        self.addCleanup(self.site.stop.set)
        allowed = patch("app.core.settings.allow_private_fetch", True)  # the site is on this machine
        allowed.start()
        self.addCleanup(allowed.stop)
        # Every process that is started for yt-dlp.
        self.started, start = [], subprocess.Popen

        def remember(*args, **kwargs):
            self.started.append((start(*args, **kwargs), args, kwargs))
            return self.started[-1][0]

        remembering = patch("app.uploads.ytdlp.subprocess.Popen", remember)
        remembering.start()
        self.addCleanup(remembering.stop)

    def _address(self, page):
        return f"http://127.0.0.1:{self.site.server_address[1]}/{page}"

    def _import(self, page, **body):
        return self.client.post("/api/uploads/from-ytdlp", json={"url": self._address(page), **body})

    def test_the_login_reaches_the_site_and_nobody_else(self):
        with read_as_a_video(), patch.dict(os.environ, NEKO_S3_SECRET="storage-key"):
            answer = self._import("video", cookies=COOKIES)
        self.assertEqual(answer.status_code, 200, answer.text)
        self.assertEqual(self.client.get(f"/api/uploads/{answer.json()['token']}/content").content, MP4_START)
        (_, args, options), = self.started
        for secret in ("secret-login", "storage-key"):
            self.assertNotIn(secret, repr((args, options)))

    def test_a_site_that_takes_too_long_is_given_up(self):
        # Loading yt-dlp counts too, and takes over 4 s on a busy computer.
        with patch("app.uploads.ytdlp.READ_SECONDS", 15):
            started = time.monotonic()
            answer = self._import("hangs")
        self.assertLess(time.monotonic() - started, 45)
        self.assertEqual(answer.status_code, 500, answer.text)
        self.assertIn("too long", answer.json()["detail"]["message"])
        self.assertIn("/hangs", [path for path, _ in self.site.asked])
        self.assertIsNotNone(self.started[0][0].poll())

    @unittest.skipUnless(sys.platform in ("win32", "linux"), "no memory limit on this system")
    def test_it_gets_no_more_memory_than_allowed(self):
        with patch("app.core.settings.ytdlp_memory_mb", 25):
            answer = self._import("video", cookies=COOKIES)
        self.assertEqual(answer.status_code, 500, answer.text)
        self.assertIn("memory", answer.json()["detail"]["message"])

    def test_without_ytdlp_the_import_says_so(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, PYTHONPATH=folder):
            (Path(folder) / "yt_dlp.py").write_text("raise ImportError('not here')")
            answer = self._import("video")
        self.assertEqual(answer.status_code, 500, answer.text)
        self.assertEqual(answer.json()["detail"], "yt-dlp is not installed. Run: pip install yt-dlp")

    def test_a_video_the_television_player_gets_protected_comes_from_another_player(self):
        # Loaded as Python starts: a YouTube whose pages are on this site.
        youtube = '''
from types import SimpleNamespace
from yt_dlp.extractor.youtube import YoutubeIE
from yt_dlp.utils import ExtractorError, _jsruntime
def read(self, url):
    if url.endswith("imagesonly"):
        raise ExtractorError("Requested format is not available", expected=True, video_id="x")
    if not self._configuration_arg("player_client"):
        self.report_drm("x")
    return {"id": "x", "title": "T", "ext": "mp4", "url": url.replace("locked", "video")}
YoutubeIE._VALID_URL = r"http://127[.]0[.]0[.]1:[0-9]+/(?P<id>locked|imagesonly)"
YoutubeIE.suitable = classmethod(lambda cls, url: cls._match_valid_url(url) is not None)
YoutubeIE._real_extract = read
# The Deno installed beside Python, so that only PATH says what there is.
_jsruntime.sysconfig = SimpleNamespace(get_path=lambda _: "", get_config_var=lambda _: "")
'''
        with tempfile.TemporaryDirectory() as folder, \
             patch.dict(os.environ, PYTHONPATH=folder, YTDLP_NO_LAZY_EXTRACTORS="1"):
            (Path(folder) / "sitecustomize.py").write_text(youtube)
            with read_as_a_video():
                answer = self._import("locked", cookies=COOKIES)
            self.assertEqual(answer.status_code, 200, answer.text)
            # Without a program for YouTube's JavaScript, that is what is missing.
            with patch.dict(os.environ, PATH=folder):
                answer = self._import("imagesonly")
            self.assertIn("YouTube needs JavaScript for this video", answer.json()["detail"]["message"])

    @needs_ffmpeg
    def test_cancelling_a_clip_also_stops_the_ffmpeg_that_ytdlp_started(self):
        from app.uploads.job_state import JobCancelled
        from app.uploads.video_download import download_section

        with tempfile.TemporaryDirectory() as raw:
            subprocess.run(
                ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x48:rate=10:duration=1", "-pix_fmt", "yuv420p",
                 "-f", "mpegts", str(Path(raw) / "a.ts")], check=True, timeout=60,
            )
            self.site.video = (Path(raw) / "a.ts").read_bytes()
            folder, cancel, ended = Path(raw) / "job", threading.Event(), []
            folder.mkdir()

            def clip():
                try:
                    download_section(self._address("endless"), folder, "sample-source", 1, 3000, 480, cancel, lambda *_: None)
                except Exception as exc:  # noqa: BLE001 - looked at below
                    ended.append(exc)

            working = threading.Thread(target=clip)
            working.start()
            deadline = time.monotonic() + 30
            while not any(by_ffmpeg for _, by_ffmpeg in self.site.asked) and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertTrue(working.is_alive(), ended)
            cancel.set()
            working.join(timeout=15)
            self.assertIsInstance(ended[0], JobCancelled)
            self.assertTrue(self.site.ffmpeg_gone.wait(5), "FFmpeg still downloads")
            for left in folder.iterdir():
                left.unlink()  # Windows refuses while anything has it open


if __name__ == "__main__":
    unittest.main()
