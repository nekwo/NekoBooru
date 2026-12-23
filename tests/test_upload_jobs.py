import asyncio
import errno
import io
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from PIL import Image

from media_files import MP4_START, picture, read_as_a_video
from needed_tools import needs_ffmpeg


class UploadJobApiTests(unittest.TestCase):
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
        root = Path(cls.tmp.name)
        os.environ.update({
            "NEKO_CONFIG_DIR": str(root / "config"),
            "NEKO_CONFIG_FILE": str(root / "config" / "settings.json"),
            "NEKO_DATA_DIR": str(root / "data"),
            "NEKO_LOGS_DIR": str(root / "logs"),
            "NEKO_MODELS_DIR": str(root / "models"),
            "NEKO_RUNTIMES_DIR": str(root / "runtimes"),
            "NEKO_CACHE_DIR": str(root / "cache"),
        })
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
        from fastapi.testclient import TestClient
        from app.main import app
        from app.core.database import reset_engine_for_tests

        # app.core.database's engine is a module-level singleton fixed at first
        # import; under `unittest discover` every test class in the process
        # would otherwise share whichever class's database happened to be
        # created first, regardless of this class's own NEKO_DATA_DIR above.
        reset_engine_for_tests()

        cls.client_context = TestClient(app)
        cls.client = cls.client_context.__enter__()

        boot = cls.client.post(
            "/api/auth/bootstrap-admin", json={"username": "test-admin", "password": "test-admin-password"}
        )
        assert boot.status_code == 200, boot.text

    @classmethod
    def tearDownClass(cls):
        cls.client_context.__exit__(None, None, None)
        import asyncio
        from app.core import get_engine

        asyncio.run(get_engine().dispose())
        sys.path.pop(0)
        for key, value in cls._previous_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        cls.tmp.cleanup()

    def _metadata(self):
        return {
            "provider": "youtube",
            "extractor": "youtube",
            "canonicalUrl": "https://www.youtube.com/watch?v=test",
            "title": "Test video",
            "uploader": "Test channel",
            "duration": 300.0,
            "durationMs": 300_000,
            "thumbnail": None,
            "width": 1920,
            "height": 1080,
        }

    def _wait_for(self, job_id, expected):
        body, deadline = None, time.monotonic() + 30
        while time.monotonic() < deadline:
            response = self.client.get(f"/api/upload-jobs/{job_id}")
            self.assertEqual(response.status_code, 200, response.text)
            body = response.json()
            if body["status"] in expected:
                return body
            time.sleep(0.02)
        self.fail(f"job did not reach {expected}: {body}")

    def test_rejects_unsupported_provider_before_job_creation(self):
        response = self.client.post(
            "/api/upload-jobs",
            json={"kind": "remote_clip", "sourceUrl": "https://example.com/video", "profile": "x-standard"},
        )
        self.assertEqual(response.status_code, 400, response.text)
        self.assertEqual(response.json()["detail"]["code"], "unsupported_provider")

    def test_rejects_playlist_parameters(self):
        response = self.client.post(
            "/api/upload-jobs",
            json={"kind": "remote_clip", "sourceUrl": "https://youtube.com/watch?v=test&list=PL123", "profile": "x-standard"},
        )
        self.assertEqual(response.status_code, 400, response.text)
        self.assertEqual(response.json()["detail"]["code"], "playlist_not_supported")

    def test_probe_job_is_durable_and_reports_completed_stages(self):
        with patch("app.uploads.clip_jobs.probe_source", return_value=self._metadata()), \
             patch("app.uploads.clip_jobs.check_ffmpeg_available", return_value=True), \
             patch("app.uploads.clip_jobs.shutil.which", return_value="ffprobe"):
            response = self.client.post(
                "/api/upload-jobs",
                headers={"Idempotency-Key": "probe-test"},
                json={"kind": "remote_clip", "sourceUrl": "https://youtu.be/test", "profile": "x-standard"},
            )
            self.assertEqual(response.status_code, 202, response.text)
            first = response.json()
            completed = self._wait_for(first["id"], {"awaiting_selection", "failed"})

            self.assertEqual(completed["status"], "awaiting_selection", completed)
            self.assertEqual(completed["readyFor"], "selection")
            self.assertEqual(completed["source"]["durationMs"], 300_000)
            self.assertEqual(completed["overallProgress"], 100)
            self.assertTrue(all(stage["state"] == "completed" for stage in completed["stages"]))

            repeated = self.client.post(
                "/api/upload-jobs",
                headers={"Idempotency-Key": "probe-test"},
                json={"kind": "remote_clip", "sourceUrl": "https://youtu.be/test", "profile": "x-standard"},
            )
            self.assertEqual(repeated.status_code, 202, repeated.text)
            self.assertEqual(repeated.json()["id"], first["id"])

    def test_a_browser_lends_its_sign_in_to_one_job_and_to_nobody_else(self):
        from app.core import settings
        from app.uploads.ytdlp import YtdlpFailed

        refused = YtdlpFailed("failed", "ERROR: [youtube] lo0uPR_zfxw: Sign in to confirm your age. This video may be "
                              "inappropriate for some users. Use --cookies-from-browser or --cookies for the authentication.")
        used = []

        def ytdlp(_do, *, cookies=None, **_options):
            used.append(cookies)
            if cookies != "lent secret":
                raise refused
            if used.count(cookies) == 1:
                raise YtdlpFailed("failed", "ERROR: [youtube] x: This video is DRM protected")
            return {"id": "x", "title": "T", "duration": 300, "extractor": "youtube", "webpage_url": "https://youtu.be/x"}

        def clip():
            made = self.client.post("/api/upload-jobs", json={"kind": "remote_clip", "sourceUrl": "https://youtu.be/x"})
            return f"/api/upload-jobs/{made.json()['id']}", self._wait_for(made.json()["id"], {"failed"})

        with patch("app.uploads.video_source.run_ytdlp", ytdlp), \
             patch("app.uploads.clip_jobs.check_ffmpeg_available", return_value=True), \
             patch("app.uploads.clip_jobs.shutil.which", return_value="ffprobe"):
            job, failed = clip()
            self.assertEqual(failed["error"]["code"], "sign_in_needed")
            self.assertIn("Sign in to confirm your age.", failed["error"]["message"])
            self.assertNotIn("--cookies", str(failed))
            self.assertEqual((failed["overallProgress"], failed["stages"][-1]["state"]), (25, "stopped"))

            self.client.post("/api/auth/users", json={"username": "stranger", "password": "a long password"})
            from fastapi.testclient import TestClient

            stranger = TestClient(self.client.app)
            stranger.portal = self.client.portal
            stranger.post("/api/auth/login", json={"username": "stranger", "password": "a long password"})
            lend = {"cookies": "lent secret"}
            self.assertEqual(stranger.post(f"{job}/sign-in", json=lend).status_code, 404)

            answer = self.client.post(f"{job}/sign-in", json=lend)
            self.assertEqual((answer.status_code, answer.json()["status"]), (202, "probing"), answer.text)
            unread = self._wait_for(failed["id"], {"awaiting_selection", "failed"})
            self.assertEqual(unread["error"]["code"], "drm_not_supported", unread)
            # Another selection reads the video again, whose length is not known yet, and still signed in.
            with patch("app.uploads.clip_jobs.run_sample", new=AsyncMock()) as run_sample:
                again = self.client.post(f"{job}/sample", json={"startMs": 1000, "endMs": 9000, "revision": unread["revision"]})
                self.assertEqual(again.status_code, 202, again.text)
                done = self._wait_for(failed["id"], {"awaiting_selection", "failed"})
            self.assertEqual((done["status"], done["selection"]["endMs"]), ("awaiting_selection", 9000), done)
            self.assertEqual(run_sample.await_count, 1)
            self.assertNotIn("lent secret", answer.text + str(done))
            # The next video goes without it, and nothing of it is on the disk.
            clip()
            self.assertEqual(used, [None, "lent secret", "lent secret", None])
            self.client.portal.call(self._checkpoint)
            for folder in (settings.data_dir, settings.config_dir, settings.cache_dir, settings.logs_dir):
                for file in Path(folder).rglob("*"):
                    if file.is_file():
                        self.assertNotIn(b"lent secret", file.read_bytes(), file)

    @staticmethod
    async def _checkpoint():
        from sqlalchemy import text

        from app.core import get_engine

        async with get_engine().connect() as conn:
            await conn.execute(text("PRAGMA wal_checkpoint(TRUNCATE)"))

    def test_open_ended_selection_runs_to_the_end_within_the_x_limit(self):
        for start, profile, expected_end in [(0, "x-standard", 140_000), (200_000, "x-standard", 300_000), (0, "original", 300_000)]:
            with self.subTest(start=start, profile=profile), \
                 patch("app.uploads.clip_jobs.probe_source", return_value=self._metadata()), \
                 patch("app.uploads.clip_jobs.run_sample", new=AsyncMock()) as run_sample, \
                 patch("app.uploads.clip_jobs.check_ffmpeg_available", return_value=True), \
                 patch("app.uploads.clip_jobs.shutil.which", return_value="ffprobe"):
                response = self.client.post(
                    "/api/upload-jobs",
                    json={"kind": "remote_clip", "sourceUrl": "https://youtu.be/test", "selection": {"startMs": start}, "profile": profile},
                )
                self.assertEqual(response.status_code, 202, response.text)
                job_id = response.json()["id"]
                for _ in range(100):
                    if run_sample.await_count:
                        break
                    time.sleep(0.02)
                self.assertEqual(run_sample.await_count, 1)
                job = self.client.get(f"/api/upload-jobs/{job_id}").json()
                self.assertEqual(job["selection"], {"startMs": start, "endMs": expected_end})

    def test_reddit_links_are_a_clip_provider(self):
        from app.uploads.job_state import JobError
        from app.uploads.video_source import provider_for_url, resolve_reddit_link

        for url in [
            "https://www.reddit.com/r/videos/s/X3ukEB4k55",
            "https://old.reddit.com/r/videos/comments/abc123/title/",
            "https://v.redd.it/abc123",
        ]:
            with self.subTest(url=url):
                self.assertEqual(provider_for_url(url), "reddit")

        permalink = "https://www.reddit.com/r/videos/comments/abc123/title/"

        def resolve(url, leads_to):
            def site(request):
                there = str(request.url) == leads_to
                return httpx.Response(200) if there else httpx.Response(302, headers={"location": leads_to})

            with patch("app.core.public_fetch._test_transport", httpx.MockTransport(site)):
                return asyncio.run(resolve_reddit_link(url))

        for url in (permalink, "https://www.reddit.com/r/videos/s/X3ukEB4k55"):
            self.assertEqual(resolve(url, permalink), permalink)
        with self.assertRaises(JobError) as caught:
            resolve("https://www.reddit.com/r/videos/s/X3ukEB4k55", "https://example.com/x")
        self.assertEqual(caught.exception.code, "unsupported_provider")

    def test_original_profile_keeps_source_size_and_frame_rate(self):
        from app.uploads.clip_encode import RENDER_PROFILES, render_commands

        self.assertEqual(RENDER_PROFILES, {"x-standard", "original"})
        paths = (Path("in.mp4"), Path("x-pass"), Path("out.mp4"))
        original = render_commands("original", True, 1.0, 5.0, *paths)
        self.assertEqual(len(original), 1)
        filters = original[0][original[0].index("-vf") + 1]
        self.assertNotIn("fps=", filters)
        self.assertNotIn("1280", filters)
        self.assertIn("-crf", original[0])
        self.assertEqual(original[0][-1], "out.mp4")

        standard = render_commands("x-standard", True, 1.0, 5.0, *paths)
        self.assertEqual(len(standard), 2)
        self.assertIn("fps=30", standard[1][standard[1].index("-vf") + 1])
        self.assertEqual(standard[1][-1], "out.mp4")

    def test_original_render_reuses_the_preview_download(self):
        from app.uploads.video_download import cached_source, keep_source_cache

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            self.assertIsNone(cached_source(directory, 0, 1_000))
            download = directory / "sample-source.mp4"
            download.write_bytes(MP4_START)
            keep_source_cache(directory, download, 5_000, 65_000)

            self.assertFalse(download.exists())
            self.assertEqual(cached_source(directory, 7_000, 60_000), (directory / "source-cache.mp4", 5_000))
            self.assertIsNone(cached_source(directory, 4_000, 60_000))
            self.assertIsNone(cached_source(directory, 7_000, 66_000))

    def test_preview_uses_the_real_length_of_a_download_that_reached_the_end(self):
        import asyncio
        from unittest.mock import AsyncMock
        from app.uploads import clip_jobs as runners

        source = {"duration": 179.0, "durationMs": 179_000}
        with patch.object(runners, "get_video_info", return_value={"duration": 179.361}), \
             patch.object(runners, "update_job", new=AsyncMock()) as update:
            result = asyncio.run(runners._measure_preview_source("job", source, Path("x.mp4"), 0, 179_000, 179_000))
        self.assertEqual(result, (179_361, 179_361, 179.361))
        self.assertEqual(source["durationMs"], 179_361)
        update.assert_any_await("job", selection_end_ms=179_361)

        # A partial range keeps the job's duration and selection.
        source = {"duration": 300.0, "durationMs": 300_000}
        with patch.object(runners, "get_video_info", return_value={"duration": 20.04}), \
             patch.object(runners, "update_job", new=AsyncMock()) as update:
            result = asyncio.run(runners._measure_preview_source("job", source, Path("x.mp4"), 10_000, 30_000, 25_000))
        self.assertEqual(result, (30_040, 25_000, 20.04))
        self.assertEqual(source["durationMs"], 300_000)
        update.assert_not_awaited()

    def test_only_an_untrimmed_original_clip_skips_the_encode(self):
        from app.uploads.clip_encode import is_untrimmed, passthrough_command

        self.assertTrue(is_untrimmed("original", 0, 179_361, 179_361))
        self.assertFalse(is_untrimmed("original", 1_000, 179_361, 179_361))
        self.assertFalse(is_untrimmed("original", 0, 170_000, 179_361))
        self.assertFalse(is_untrimmed("x-standard", 0, 179_361, 179_361))

        command = passthrough_command(Path("in.mp4"), Path("out.mp4"))
        self.assertEqual(command[command.index("-c") + 1], "copy")
        self.assertNotIn("-vf", command)
        self.assertEqual(command[-1], "out.mp4")

    def test_whole_video_job_downloads_and_saves_without_a_preview(self):
        commands = []

        def download(_url, directory, prefix, start, end, max_height, *_args, **_kwargs):
            self.assertEqual((start, end, max_height), (0, 300, 4320))
            path = directory / f"{prefix}.mp4"
            path.write_bytes(MP4_START)
            return path

        def ffmpeg(cmd, *_args):
            commands.append(cmd)
            Path(cmd[-1]).write_bytes(MP4_START)

        # The provider said 300s; the file is a little shorter.
        info = {"width": 3840, "height": 2160, "duration": 299.6, "frameRate": 30.0, "codec": "av1"}
        runners = "app.uploads.clip_jobs"
        with patch("app.uploads.clip_jobs.probe_source", return_value=self._metadata()), \
             patch("app.uploads.clip_jobs.run_sample", new=AsyncMock()) as run_sample, \
             patch("app.uploads.clip_jobs.check_ffmpeg_available", return_value=True), \
             patch("app.uploads.clip_jobs.shutil.which", return_value="ffprobe"), \
             patch(f"{runners}.download_section", side_effect=download), \
             patch(f"{runners}.run_ffmpeg", side_effect=ffmpeg), \
             patch(f"{runners}.get_video_info", return_value=info), \
             patch("app.uploads.clip_encode.get_video_info", return_value=info), \
             patch("app.uploads.clip_encode.run_media_tool") as decode_check:
            response = self.client.post("/api/upload-jobs", json={"kind": "remote_clip", "sourceUrl": "https://youtu.be/test", "profile": "original", "wholeVideo": True})
            self.assertEqual(response.status_code, 202, response.text)
            job = self._wait_for(response.json()["id"], {"render_ready", "failed"})

        self.assertEqual(job["status"], "render_ready", job)
        self.assertEqual(job["profile"], "original")
        self.assertTrue(job["source"]["wholeVideo"])
        self.assertEqual(job["selection"], {"startMs": 0, "endMs": 299_600})
        self.assertEqual([item["role"] for item in job["artifacts"]], ["render"])
        self.assertTrue(job["artifacts"][0]["metadata"]["passthrough"])
        self.assertIn("Download video", [stage["label"] for stage in job["stages"]])
        self.assertEqual(len(commands), 1)
        self.assertIn("copy", commands[0])
        run_sample.assert_not_awaited()
        decode_check.assert_not_called()

        with read_as_a_video():
            self.client.post(f"/api/upload-jobs/{job['id']}/publish", json={"artifactId": job["artifacts"][0]["id"], "revision": job["revision"]})
            published = self._wait_for(job["id"], {"completed", "failed"})
        self.assertEqual(published["status"], "completed", published)
        analysis = self.client.get(f"/api/posts/{published['resultPostId']}/ai-analysis").json()
        self.assertIn(self._metadata()["title"], str(analysis))

    def test_whole_video_job_can_be_x_ready(self):
        runners = "app.uploads.clip_jobs"
        # (provider duration, real duration, expected end): corrected to the file, capped at the X limit.
        for reported, measured, expected_end in [(19.0, 19.021, 19_021), (140.0, 140.3, 140_000), (300.0, 143.0, 140_000)]:
            with self.subTest(reported=reported):
                commands = []

                def download(_url, directory, prefix, *_args, **_kwargs):
                    path = directory / f"{prefix}.mp4"
                    path.write_bytes(MP4_START)
                    return path

                def ffmpeg(cmd, *_args):
                    commands.append(cmd)
                    if cmd[-1] != os.devnull:
                        Path(cmd[-1]).write_bytes(MP4_START)

                metadata = {**self._metadata(), "duration": reported, "durationMs": round(reported * 1000)}
                with patch("app.uploads.clip_jobs.probe_source", return_value=metadata), \
                     patch("app.uploads.clip_jobs.run_sample", new=AsyncMock()) as run_sample, \
                     patch("app.uploads.clip_jobs.check_ffmpeg_available", return_value=True), \
                     patch("app.uploads.clip_jobs.shutil.which", return_value="ffprobe"), \
                     patch(f"{runners}.download_section", side_effect=download), \
                     patch(f"{runners}.run_ffmpeg", side_effect=ffmpeg), \
                     patch(f"{runners}.get_video_info", return_value={"width": 1280, "height": 720, "duration": measured}), \
                     patch(f"{runners}.verify_video", return_value={"width": 1280, "height": 720}) as verify:
                    response = self.client.post("/api/upload-jobs", json={"kind": "remote_clip", "sourceUrl": "https://youtu.be/test", "profile": "x-standard", "wholeVideo": True})
                    self.assertEqual(response.status_code, 202, response.text)
                    job = self._wait_for(response.json()["id"], {"render_ready", "failed"})

                self.assertEqual(job["status"], "render_ready", job)
                self.assertEqual(job["profile"], "x-standard")
                self.assertEqual(job["selection"], {"startMs": 0, "endMs": expected_end})
                self.assertEqual(verify.call_args.args[1], expected_end / 1000)
                self.assertTrue(verify.call_args.kwargs["strict_x"])
                self.assertEqual(len(commands), 2)
                run_sample.assert_not_awaited()

    def test_render_stages_match_the_profile(self):
        from app.uploads.clip_jobs import _render_stages

        self.assertIn("pass1", [stage["id"] for stage in _render_stages("x-standard")])
        original = _render_stages("original")
        self.assertNotIn("pass1", [stage["id"] for stage in original])
        self.assertIn({"id": "pass2", "label": "Encode"}, [{"id": stage["id"], "label": stage["label"]} for stage in original])
        self.assertTrue(all(stage["state"] == "completed" for stage in _render_stages("original", completed=True)))

    def test_range_size_estimate_scales_with_the_range(self):
        from app.uploads.video_download import _estimated_range_bytes

        info = {"duration": 100, "requested_formats": [{"filesize": 800}, {"filesize_approx": 200}]}
        self.assertEqual(_estimated_range_bytes(info, 25), 250)
        self.assertEqual(_estimated_range_bytes(info, 500), 1000)
        self.assertEqual(_estimated_range_bytes({"duration": 100}, 25), 0)

    def test_selection_validation_enforces_x_limits(self):
        from app.uploads.clip_jobs import validate_selection
        from app.uploads.job_state import JobError

        self.assertEqual(validate_selection(1_000, 2_000, 10), (1_000, 2_000))
        for start, end, duration, code in [
            (-1, 1_000, 10, "invalid_selection"),
            (2_000, 1_000, 10, "invalid_selection"),
            (0, 250, 10, "clip_too_short"),
            (0, 140_001, 300, "clip_too_long"),
            (9_000, 11_000, 10, "selection_out_of_bounds"),
        ]:
            with self.subTest(code=code), self.assertRaises(JobError) as caught:
                validate_selection(start, end, duration)
            self.assertEqual(caught.exception.code, code)
        # Original quality has no X length cap.
        self.assertEqual(validate_selection(0, 300_000, 300, "original"), (0, 300_000))

    def test_rejects_unknown_render_profile(self):
        response = self.client.post(
            "/api/upload-jobs",
            json={"kind": "remote_clip", "sourceUrl": "https://youtu.be/test", "profile": "8k-hdr"},
        )
        self.assertEqual(response.status_code, 400, response.text)
        self.assertEqual(response.json()["detail"]["code"], "unsupported_profile")

    def test_artifact_paths_cannot_escape_cache(self):
        from app.models import UploadArtifact
        from app.uploads.job_state import JobError, artifact_path

        artifact = UploadArtifact(relative_path="../outside.mp4", filename="outside.mp4", role="render", job_id="x")
        with self.assertRaises(JobError) as caught:
            artifact_path(artifact)
        self.assertEqual(caught.exception.code, "invalid_artifact")

    def test_local_job_streams_content_and_supports_range_reads(self):
        content = picture((3, 50, 9))
        created = self.client.post(
            "/api/upload-jobs",
            headers={"Idempotency-Key": "local-stream"},
            json={"kind": "local", "filename": "sample.png", "size": len(content), "mimeType": "image/png"},
        )
        self.assertEqual(created.status_code, 202, created.text)
        job = created.json()
        self.assertEqual(job["readyFor"], "content")

        uploaded = self.client.put(
            f"/api/upload-jobs/{job['id']}/content",
            headers={"Content-Type": "image/png"},
            content=content,
        )
        self.assertEqual(uploaded.status_code, 200, uploaded.text)
        ready = uploaded.json()
        self.assertEqual(ready["status"], "content_ready")
        self.assertEqual(ready["metrics"]["downloadedBytes"], len(content))
        artifact = ready["artifacts"][0]
        self.assertEqual(artifact["fileSize"], len(content))

        # Another account gets neither the job, its file, nor the job behind its key.
        self.client.post("/api/auth/users", json={"username": "other", "password": "other-password"})
        token = self.client.post(
            "/api/auth/token-login", json={"username": "other", "password": "other-password"}
        ).json()["token"]
        from fastapi.testclient import TestClient

        other = TestClient(self.client.app, headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(other.get(f"/api/upload-jobs/{job['id']}").status_code, 404)
        self.assertEqual(other.delete(f"/api/upload-jobs/{job['id']}").status_code, 404)
        self.assertEqual(other.get(artifact["contentUrl"]).status_code, 404)
        same_key = other.post(
            "/api/upload-jobs", headers={"Idempotency-Key": "local-stream"}, json={"kind": "local", "filename": "sample.png"}
        )
        self.assertNotEqual(same_key.json()["id"], job["id"])

        partial = self.client.get(artifact["contentUrl"], headers={"Range": "bytes=0-7"})
        self.assertEqual(partial.status_code, 206, partial.text)
        self.assertEqual(partial.content, content[:8])

    def _run_link_job(self, handler, kind="fediverse", url="https://social.test/@neko/123"):
        import httpx

        with patch("app.core.public_fetch._test_transport", httpx.MockTransport(handler)):
            response = self.client.post("/api/upload-jobs", json={"kind": kind, "sourceUrl": url})
            self.assertEqual(response.status_code, 202, response.text)
            return self._wait_for(response.json()["id"], {"content_ready", "failed"})

    @needs_ffmpeg
    def test_server_shutdown_stops_a_running_clip_download(self):
        import subprocess
        import threading
        from fastapi.testclient import TestClient
        from app.main import app

        started = threading.Event()
        running = []

        def download(_url, directory, prefix, *_args, **_kwargs):
            # yt-dlp cuts a range with an FFmpeg of its own, writing in real time here.
            running.append(subprocess.Popen(
                ["ffmpeg", "-v", "error", "-y", "-re", "-f", "lavfi", "-i", "testsrc", "-t", "10", str(directory / f"{prefix}.mp4")]
            ))
            started.set()
            running[0].wait()
            raise RuntimeError("download stopped")

        with patch("app.uploads.clip_jobs.probe_source", return_value=self._metadata()), \
             patch("app.uploads.clip_jobs.download_section", side_effect=download), \
             patch("app.uploads.clip_jobs.check_ffmpeg_available", return_value=True), \
             patch("app.uploads.clip_jobs.shutil.which", return_value="ffprobe"), \
             TestClient(app, cookies=self.client.cookies) as server:
            job = server.post(
                "/api/upload-jobs",
                json={"kind": "remote_clip", "sourceUrl": "https://youtu.be/test", "selection": {"startMs": 0, "endMs": 5_000}},
            ).json()
            self.assertTrue(started.wait(10))
        self.assertNotEqual(running[0].poll(), 0, "FFmpeg ran to its end")

        with TestClient(app, cookies=self.client.cookies) as restarted:
            self.assertEqual(restarted.get(f"/api/upload-jobs/{job['id']}").json()["status"], "interrupted")

    def test_a_failed_hourly_clean_up_is_recorded_and_tried_again(self):
        import asyncio

        from app.core import recorded_failures
        from app.uploads import cleanup_loop, job_state

        attempts = []

        async def clean_up(**_):
            attempts.append(1)
            if len(attempts) == 1:
                raise OSError("disk I/O error")
            raise asyncio.CancelledError  # as when the server stops

        with (
            patch.object(job_state, "CLEAN_UP_EVERY_SECONDS", 0),
            patch.object(job_state, "clean_up", clean_up),
            self.assertRaises(asyncio.CancelledError),
        ):
            asyncio.run(cleanup_loop())
        self.assertIn("Clearing out old uploads", [failure["what"] for failure in recorded_failures()])

    def test_fediverse_job_registers_every_attachment(self):
        import httpx
        from app.core import settings

        pictures = {
            f"/media/{name}.png": picture((40, 41, 42), size) for name, size in (("one", (8, 8)), ("two", (9, 9)), ("far-too-large", (900, 900)))
        }

        def handler(request):
            path = request.url.path
            if path == "/api/v1/statuses/123":
                return httpx.Response(200, json={
                    "content": "<p>Two cats</p>",
                    "tags": [{"name": "cat"}],
                    "media_attachments": [
                        {"url": "https://social.test/media/one.png"},
                        {"url": "https://social.test/media/two.png"},
                        {"url": "https://social.test/media/far-too-large.png"},
                    ],
                })
            if path.startswith("/media/"):
                return httpx.Response(200, content=pictures[path], headers={"content-type": "image/png"})
            return httpx.Response(404)

        def to_another_disk(rename):
            def refused(source, target):
                if settings.uploads_dir.resolve() in Path(source).resolve().parents and settings.cache_dir in Path(target).parents:
                    raise OSError(errno.EXDEV, "Invalid cross-device link")
                return rename(source, target)
            return refused

        before = set(settings.uploads_dir.glob("*"))
        with patch.object(settings, "max_direct_upload_size", 200), \
                patch("os.rename", to_another_disk(os.rename)), patch("os.replace", to_another_disk(os.replace)):
            completed = self._run_link_job(handler)

        self.assertEqual(completed["status"], "content_ready", completed)
        self.assertEqual(completed["readyFor"], "publish")
        self.assertEqual(len(completed["artifacts"]), 2)
        contents = {
            self.client.get(f"/api/upload-artifacts/{artifact['id']}/content").content
            for artifact in completed["artifacts"]
        }
        self.assertEqual(contents, {pictures["/media/one.png"], pictures["/media/two.png"]})
        self.assertEqual(set(settings.uploads_dir.glob("*")), before)

    def test_a_direct_link_takes_the_types_the_url_upload_takes(self):
        import httpx
        from app.core import settings

        content = picture(kind="JPEG")

        def handler(_request):
            return httpx.Response(200, content=content, headers={"content-type": "image/jfif"})

        # As large as /uploads/from-url takes: the limit for clips says nothing about it.
        with patch.multiple(settings, max_upload_size=10, max_direct_upload_size=len(content)):
            ready = self._run_link_job(handler, kind="direct_url", url="https://img.test/view")
        self.assertEqual(ready["status"], "content_ready", ready)

    def _other_account(self, username):
        from fastapi.testclient import TestClient

        login = {"username": username, "password": f"{username}-password1"}
        self.assertEqual(self.client.post("/api/auth/users", json=login).status_code, 200)
        token = self.client.post("/api/auth/token-login", json=login).json()["token"]
        other = TestClient(self.client.app, headers={"Authorization": f"Bearer {token}"})
        other.portal = self.client.portal  # one event loop for both, as on a server
        return other

    def test_a_free_slot_goes_to_the_account_that_waits_not_to_the_longest_queue(self):
        import asyncio
        import threading

        import httpx
        from app.core import FairSlots

        everyone_waits, served = threading.Event(), []

        async def site(request):
            served.append(request.url.path[1:-4])
            await asyncio.to_thread(everyone_waits.wait, 10)
            return httpx.Response(200, content=picture(), headers={"content-type": "image/png"})

        other, jobs = self._other_account("waiting"), []
        with patch("app.uploads.file_jobs.network_slots", FairSlots(1)), \
                patch("app.core.public_fetch._test_transport", httpx.MockTransport(site)):
            for client, name in ((self.client, "mine1"), (self.client, "mine2"), (self.client, "mine3"), (other, "theirs1"), (other, "theirs2")):
                job = client.post("/api/upload-jobs", json={"kind": "direct_url", "sourceUrl": f"https://a.test/{name}.png"})
                self.assertEqual(job.status_code, 202, job.text)
                jobs.append((client, job.json()["id"]))
                time.sleep(0.3)  # in line before the next one comes
            self.assertEqual(served, ["mine1"])
            everyone_waits.set()
            for client, job_id in jobs:
                for _ in range(200):
                    if client.get(f"/api/upload-jobs/{job_id}").json()["status"] == "content_ready":
                        break
                    time.sleep(0.02)
        self.assertEqual(served, ["mine1", "theirs1", "mine2", "theirs2", "mine3"])

    def test_a_job_that_waits_says_so_and_ends_at_once_when_cancelled(self):
        import threading

        import httpx
        from app.core import FairSlots

        first_has_the_slot, first_may_go = threading.Event(), threading.Event()

        async def site(_request):
            import asyncio

            first_has_the_slot.set()
            await asyncio.to_thread(first_may_go.wait, 10)
            return httpx.Response(200, content=picture((9, 1, 1)), headers={"content-type": "image/png"})

        def add(name):
            return self.client.post("/api/upload-jobs", json={"kind": "direct_url", "sourceUrl": f"https://a.test/{name}.png"}).json()["id"]

        with patch("app.uploads.file_jobs.network_slots", FairSlots(1)), \
                patch("app.core.public_fetch._test_transport", httpx.MockTransport(site)):
            first = add("first")
            self.assertTrue(first_has_the_slot.wait(10))
            second, third = add("second"), add("third")
            for waiting in (second, third):
                for _ in range(100):
                    job = self.client.get(f"/api/upload-jobs/{waiting}").json()
                    if "Waiting" in job["message"]:
                        break
                    time.sleep(0.02)
                self.assertIn("Waiting for its turn", job["message"])
            self.assertEqual(self.client.post(f"/api/upload-jobs/{second}/cancel").json()["status"], "cancelled")
            first_may_go.set()
            self.assertEqual(self._wait_for(first, {"content_ready", "failed"})["status"], "content_ready")
            self.assertEqual(self._wait_for(third, {"content_ready", "failed"})["message"], "Remote media ready")

    def test_an_account_has_only_so_many_unfinished_uploads(self):
        from app.core import settings

        first, second = self._other_account("collector"), self._other_account("bystander")
        body = {"kind": "local", "filename": "a.png"}
        with patch.object(settings, "max_unfinished_upload_jobs", 2):
            jobs = [first.post("/api/upload-jobs", json=body).json()["id"] for _ in range(2)]
            refused = first.post("/api/upload-jobs", json=body)
            self.assertEqual(refused.status_code, 429, refused.text)
            self.assertIn("2 unfinished uploads", refused.json()["detail"]["message"])
            self.assertEqual(second.post("/api/upload-jobs", json=body).status_code, 202)

            # One that ended leaves its place, and is refused when it wants it back too late.
            first.put(f"/api/upload-jobs/{jobs[0]}/content", content=b"no picture")
            self.assertEqual(first.post("/api/upload-jobs", json=body).status_code, 202)
            self.assertEqual(first.post(f"/api/upload-jobs/{jobs[0]}/retry").status_code, 429)
            first.delete(f"/api/upload-jobs/{jobs[1]}")
            self.assertEqual(first.post(f"/api/upload-jobs/{jobs[0]}/retry").status_code, 202)

    def test_fediverse_job_reports_a_post_without_media(self):
        import httpx

        def handler(request):
            if request.url.path == "/api/v1/statuses/123":
                return httpx.Response(200, json={"media_attachments": []})
            return httpx.Response(404)

        failed = self._run_link_job(handler)

        self.assertEqual(failed["status"], "failed", failed)
        self.assertIn("No media attachments found in this post", failed["error"]["message"])

    def test_from_fediverse_answers_with_the_import_error_status(self):
        response = self.client.post("/api/uploads/from-fediverse", json={"url": "ftp://social.test/1"})
        self.assertEqual(response.status_code, 400, response.text)
        self.assertEqual(response.json()["detail"], "Invalid URL")

    def test_x_filter_prevents_upscale_and_enforces_aspect_limit(self):
        from app.uploads.clip_encode import x_video_filter

        landscape = x_video_filter(True)
        portrait = x_video_filter(False)
        self.assertIn("min(iw,1280)", landscape)
        self.assertIn("min(ih,720)", landscape)
        self.assertIn("ceil(ih/3/2)*2", landscape)
        self.assertIn("min(iw,720)", portrait)
        self.assertIn("min(ih,1280)", portrait)

    def test_local_publication_uses_registered_artifact_bytes(self):
        payload = io.BytesIO()
        Image.new("RGB", (8, 8), (20, 80, 160)).save(payload, format="PNG")
        content = payload.getvalue()
        created = self.client.post(
            "/api/upload-jobs",
            json={"kind": "local", "filename": "publish.png", "size": len(content), "mimeType": "image/png"},
        ).json()
        ready_response = self.client.put(f"/api/upload-jobs/{created['id']}/content", content=content)
        self.assertEqual(ready_response.status_code, 200, ready_response.text)
        ready = ready_response.json()
        artifact = ready["artifacts"][0]

        publish = self.client.post(
            f"/api/upload-jobs/{created['id']}/publish",
            headers={"Idempotency-Key": "local-publish"},
            json={
                "artifactId": artifact["id"],
                "revision": ready["revision"],
                "tags": ["durable_upload", "publish_teio_peak_joy"],
                "safety": "safe",
                "source": "https://example.test/source",
                "autoTag": False,
                "tagCategories": {"publish_teio_peak_joy": "character"},
                "tagDisplayNames": {"publish_teio_peak_joy": "publish teio (peak joy)"},
            },
        )
        self.assertEqual(publish.status_code, 202, publish.text)
        completed = self._wait_for(created["id"], {"completed", "failed"})
        self.assertEqual(completed["status"], "completed", completed)
        post = self.client.get(f"/api/posts/{completed['resultPostId']}").json()
        self.assertEqual(post["sha256"], artifact["sha256"])
        self.assertEqual(post["source"], "https://example.test/source")
        details = {tag["name"]: tag for tag in post["tagDetails"]}
        self.assertEqual(details["publish_teio_peak_joy"]["category"], "character")
        self.assertEqual(details["publish_teio_peak_joy"]["displayName"], "publish teio (peak joy)")
        self.assertEqual(details["durable_upload"]["category"], "general")


if __name__ == "__main__":
    unittest.main()


class UploadTokenRecoveryTests(unittest.TestCase):
    """A restart must not strand an upload that already reached disk.

    upload_tokens is in-process, so a crash, an update, or the dev server
    reloading on a file change drops every pending token and the user gets
    "Invalid or expired content token" for a file that uploaded fine.
    """

    @classmethod
    def setUpClass(cls):
        backend_path = str(Path(__file__).resolve().parents[1] / "backend")
        if backend_path not in sys.path:
            sys.path.insert(0, backend_path)

    def test_token_is_recovered_from_disk_when_the_map_is_lost(self):
        import uuid as uuid_lib
        from unittest.mock import PropertyMock, patch

        from app.media import pending_uploads

        with tempfile.TemporaryDirectory() as tmp:
            uploads_dir = Path(tmp)
            token = str(uuid_lib.uuid4())
            saved = uploads_dir / f"{token}.jpg"
            saved.write_bytes(b"image-bytes")

            with patch.object(type(pending_uploads.settings), "uploads_dir",
                              new_callable=PropertyMock, return_value=uploads_dir):
                pending_uploads.upload_tokens.clear()  # stand in for the restart
                recovered = pending_uploads.get_upload_path(token)
                self.assertEqual(recovered, saved)
                # Recovered entries are cached so the next lookup skips the disk.
                self.assertEqual(pending_uploads.upload_tokens.get(token), saved)

    def test_only_issued_token_shapes_reach_the_filesystem(self):
        from unittest.mock import PropertyMock, patch

        from app.media import pending_uploads

        with tempfile.TemporaryDirectory() as tmp:
            uploads_dir = Path(tmp)
            (uploads_dir / "secret.jpg").write_bytes(b"x")

            with patch.object(type(pending_uploads.settings), "uploads_dir",
                              new_callable=PropertyMock, return_value=uploads_dir):
                pending_uploads.upload_tokens.clear()
                # The token is interpolated into a glob, so anything that is not
                # a UUID must be refused rather than probing the directory.
                for bad in ("../../etc/passwd", "not-a-uuid", "*", "secret", "", None):
                    with self.subTest(token=bad):
                        self.assertIsNone(pending_uploads.get_upload_path(bad))
