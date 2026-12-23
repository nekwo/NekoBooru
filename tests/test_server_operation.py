import asyncio
import sqlite3
import subprocess
import time
import unittest
from contextlib import closing
from pathlib import Path
from threading import Event
from unittest.mock import AsyncMock, Mock, patch

import auto_tag_support as support


class ServerOperationTests(support.AutoTagApiTestCase):
    """What the one who runs the server, and the machines that watch it, rely on."""

    def test_readiness_follows_the_database(self):
        from app.core import settings

        self.assertEqual(self.client.get("/api/health/ready").status_code, 200)
        with closing(sqlite3.connect(settings.database_path)) as database:
            database.execute("ALTER TABLE users RENAME TO users_away")
            broken = self.client.get("/api/health/ready")
            alive = self.client.get("/api/health")
            database.execute("ALTER TABLE users_away RENAME TO users")
        self.assertEqual((broken.status_code, alive.status_code), (503, 200), broken.text)
        self.assertEqual(self.client.get("/api/health/ready").status_code, 200)

    def test_a_managed_server_leaves_its_upkeep_to_whoever_runs_it(self):
        from app.core import SettingsManager, settings
        from app.system.restart import clear_restart_handler, register_restart_handler

        self.assertIs(self.client.get("/api/auth/me").json()["managed"], False)
        moved = Path(self.tmp.name) / "moved"
        SettingsManager(settings.config_file).set_ytdlp_settings({"updatePolicy": "startup_latest"})
        started, really_start = [], subprocess.Popen

        def start(command, *more, **options):
            if command[0] == "ps":  # looks for a forgotten FFmpeg when the server stops
                return really_start(command, *more, **options)
            started.append(command)

        register_restart_handler(lambda arguments: started.append("restart"), lambda: None)
        self.addCleanup(clear_restart_handler)
        with (
            patch.object(settings, "managed", True),
            patch("subprocess.Popen", side_effect=start),
            patch("app.system.app_updates.urlopen", side_effect=lambda *_, **__: started.append("asked GitHub")),
            patch("app.system.ytdlp_updates.STARTUP_UPDATE_DELAY_SECONDS", 0),
        ):
            for method, path, body in (
                ("POST", "/api/updates/check", None),
                ("PUT", "/api/updates/settings", {}),
                ("PUT", "/api/settings/ytdlp", {}),
                ("POST", "/api/settings/ytdlp/update", {}),
                ("POST", "/api/runtime/restart", None),
                ("POST", "/api/runtime/ai/install", {}),
                ("PUT", "/api/settings/server", {"host": "127.0.0.1", "port": 9999}),
                ("PUT", "/api/settings/data-dir", {"data_dir": str(moved), "migrate": True}),
            ):
                refused = self.client.request(method, path, json=body)
                self.assertEqual((refused.status_code, refused.json()["detail"]["code"]), (403, "managed"), path)
            for path in ("/api/updates/status?auto=true", "/api/settings/ytdlp", "/api/runtime/ai/profiles"):
                self.assertEqual(self.client.get(path).status_code, 200, path)
            self.assertIs(self.client.get("/api/auth/me").json()["managed"], True)
            # Nor is it sent to a tagger worker of the admin's choice.
            def workers_asked():
                chosen = {"remoteEnabled": True, "remoteUrl": "http://127.0.0.1:9"}
                self.client.put("/api/auto-tags/settings", json={"settings": chosen})
                with patch("httpx.get", side_effect=OSError("not there")) as asked:
                    self.client.get("/api/auto-tags/status")
                return [call.args[0] for call in asked.call_args_list]

            self.assertEqual(workers_asked(), [])
            with patch.object(settings, "tagger_worker_url", "http://worker.test"):
                self.assertEqual(workers_asked(), ["http://worker.test/api/auto-tags/worker-status"])
            # Downloading this model otherwise also installs what runs it.
            downloads = "app.ai.auto_tagger.local_models.downloads"
            with (
                patch(f"{downloads}._download_job", None),
                patch(f"{downloads}._run_model_download_job"),
                patch(f"{downloads}.find_spec", return_value=object()),
                patch(f"{downloads}.llama_cpp_importable", return_value=False),
            ):
                download = self.client.post("/api/auto-tags/models/qwen_gguf_q4/download")
            self.assertEqual(download.status_code, 200, download.text)
            self.assertNotIn("runtimeInstallJob", download.json())
            with type(self.client)(self.client.app):  # a start, which may bring a yt-dlp update
                ytdlp = self.client.get("/api/settings/ytdlp").json()
        self.assertEqual(started, [])
        self.assertEqual(ytdlp["job"]["status"], "idle")
        self.assertFalse(moved.exists())

    def test_the_admin_sees_what_failed_in_the_background(self):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import Session

        from app.core import settings
        from app.models import UploadJob

        async def broken_clean_up():
            raise OSError("disk I/O error")

        database = create_engine(f"sqlite:///{settings.database_path}")
        with Session(database) as db:
            db.add(UploadJob(kind="remote", status="failed", message="https://example.com/private"))
            db.commit()
        database.dispose()
        with (
            patch("app.main.cleanup_loop", broken_clean_up),
            patch("app.library.after_start.backfill_md5s", side_effect=OSError("disk I/O error")),
            type(self.client)(self.client.app) as started,
        ):
            started.portal.call(asyncio.sleep, 0.2)
        seen = self.client.get("/api/runtime/status").json()["backgroundFailures"]
        self.assertLessEqual(
            {"Clearing out old uploads", "Uploads", "Bringing older posts up to date"}, {failure["what"] for failure in seen}
        )
        self.assertNotIn("example.com", str(seen))

        made = self.client.post("/api/auth/users", json={"username": "somebody", "password": "a-long-password"})
        self.assertEqual(made.status_code, 200, made.text)
        somebody = type(self.client)(self.client.app)
        somebody.post("/api/auth/login", json={"username": "somebody", "password": "a-long-password"})
        status = somebody.get("/api/runtime/status")
        self.assertEqual(status.status_code, 200)
        self.assertNotIn("backgroundFailures", status.json())

    def test_the_ai_worker_the_app_starts_leaves_the_apps_library_alone(self):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import Session

        from app.core import settings
        from app.models import UploadJob

        database = create_engine(f"sqlite:///{settings.database_path}")
        self.addCleanup(database.dispose)
        with Session(database) as db:
            db.add(UploadJob(id="under-way", kind="remote", status="downloading"))
            db.commit()
        with patch.dict("os.environ", {"NEKO_AI_WORKER": "1"}), type(self.client)(
            self.client.app, client=("127.0.0.1", 50000)
        ) as worker:
            self.assertEqual(worker.get("/api/auto-tags/worker-status").status_code, 200)
        with Session(database) as db:
            self.assertEqual(db.get(UploadJob, "under-way").status, "downloading")

    def test_what_admins_switch_for_everybody_is_in_their_log_without_secrets(self):
        from app.system.restart import clear_restart_handler, register_restart_handler
        from app.system.ytdlp_updates import YtdlpUpdateJob

        def done():
            return [(entry["action"], entry["about"]) for entry in self.client.get("/api/admin/log").json()["entries"]]

        before = len(done())
        cookies = {"file": ("cookies.txt", b"video.test\tTRUE\t/\tTRUE\t0\tsid\tsecret-login")}
        booru_search, whose = "/api/settings/booru-search", "/api/settings/ytdlp-cookies"
        extension, ytdlp = "/api/settings/extension", "/api/settings/ytdlp"
        switched = {**self.client.get(extension).json(), "saveTweetTag": False, "saveMediaUrl": True}
        address = {"host": "0.0.0.0", "port": 9999, "cors_origins": "http://me:secret-login@pics.test"}
        for name, value in (("_job", YtdlpUpdateJob()), ("_run_update", AsyncMock())):  # nothing is installed
            replaced = patch(f"app.system.ytdlp_updates.{name}", value)
            replaced.start()
            self.addCleanup(replaced.stop)
        for method, path, body in (
            ("PUT", booru_search, {"json": {"enabled": True}}),
            ("PUT", booru_search, {"json": {"enabled": True}}),
            ("PUT", booru_search, {"json": {"enabled": False}}),
            ("POST", whose, {"files": cookies}),
            ("PUT", whose, {"json": {"forEveryone": True}}),
            ("PUT", whose, {"json": {"forEveryone": False}}),
            ("DELETE", whose, {}),
            ("PUT", "/api/settings/ai-model-defaults", {"json": {"modelDefaults": {"ocrEnabled": True}}}),
            # Each of these twice: the second time there is nothing to change, or an update under way.
            *[("PUT", extension, {"json": {**switched, "modelDefaults": {"ocrEnabled": False}}})] * 2,
            *[("PUT", "/api/settings/server", {"json": address})] * 2,
            *[("PUT", ytdlp, {"json": {"updatePolicy": "startup_pinned", "pinnedVersion": "2026.03.17"}})] * 2,
            *[("POST", f"{ytdlp}/update", {"json": {"target": "2026.03.17"}})] * 2,
            *[("PUT", "/api/updates/settings", {"json": {"owner": "me", "autoCheck": False}})] * 2,
        ):
            self.assertEqual(self.client.request(method, path, **body).status_code, 200, path)
        clear_restart_handler()
        self.addCleanup(clear_restart_handler)
        restart = "/api/runtime/restart"
        self.assertEqual(self.client.post(restart).status_code, 409)  # refused, so not in the log
        next_copies, stopped = [], Event()

        def start_next(arguments):  # nothing is started; it "loads" until the test says it is ready
            next_copies.append(Path(arguments[2]))
            return Mock(poll=Mock(return_value=None))

        register_restart_handler(start_next, stopped.set)
        for _ in range(2):  # the second time one is under way
            self.assertEqual(self.client.post(restart).status_code, 200)
        self.assertIs(self.client.get("/api/health").json()["restarting"], True)
        entries = done()
        self.assertFalse(stopped.is_set())
        self.addCleanup(next_copies[0].unlink, missing_ok=True)
        next_copies[0].touch()
        self.assertTrue(stopped.wait(5))
        new = entries[: len(entries) - before][::-1]
        self.assertEqual([action for action, _about in new[:7]], [
            "booru_search_on", "booru_search_off", "video_cookies_saved", "video_cookies_for_everyone",
            "video_cookies_for_admins", "video_cookies_removed", "ai_settings_changed",
        ])
        self.assertEqual(new[7:], [
            ("ai_settings_changed", "the shared model choices"),
            ("extension_defaults_changed", "saveTweetTag off, saveMediaUrl on"),
            ("server_address_changed", "0.0.0.0:9999, the other websites allowed to connect"),
            ("ytdlp_updates_set", "startup_pinned 2026.03.17"),
            ("ytdlp_update_started", "2026.03.17"),
            ("app_updates_set", "stable releases of me/NekoBooru, automatic checks off"),
            ("server_restart_started", ""),
        ])
        self.assertNotIn("secret-login", str(entries))

        # Whoever waits for a next copy that ends while it loads is told that this one goes on.
        register_restart_handler(lambda _arguments: Mock(poll=Mock(return_value=1)), self.fail)
        self.assertEqual(self.client.post(restart).status_code, 200)
        deadline = time.monotonic() + 5
        while self.client.get("/api/health").json()["restarting"] and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertIs(self.client.get("/api/health").json()["restarting"], False)

    def test_a_restart_waits_for_an_upload_but_not_for_answers_that_are_only_held_open(self):
        from app.system import WatchOpenRequests, exit_when_server_stops, restart, stop_early_for_restart

        async def restarted_with(path, method, ends_after=None):
            """How long the server's end is put off by this open request."""
            never, ended = asyncio.Event(), asyncio.Event()

            async def app(scope, receive, send):
                if method == "PUT":
                    return await asyncio.sleep(ends_after)
                kind = b"text/event-stream" if path == "/events" else b"video/mp4"
                await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", kind)]})
                await send({"type": "http.response.body", "body": b"x", "more_body": True})
                await never.wait()

            async def send(message):
                if path == "/video" and message["type"] == "http.response.body":
                    await never.wait()  # a paused player takes nothing more

            async def finish():
                ended.set()

            stop_early_for_restart(finish)
            request = asyncio.create_task(WatchOpenRequests(app)({"type": "http", "method": method, "path": path}, None, send))
            await asyncio.sleep(0)
            begun = asyncio.get_running_loop().time()
            exit_when_server_stops()
            await asyncio.wait_for(ended.wait(), 5)
            request.cancel()
            return asyncio.get_running_loop().time() - begun

        with (
            patch.object(restart, "_exit_when_stopped", False), patch.object(restart, "_on_stopping", None),
            patch.object(restart, "_CLOSED_AFTER_SECONDS", 0), patch.object(restart, "_QUIET_SECONDS", 0.1),
        ):
            for path in ("/events", "/video"):
                self.assertLess(asyncio.run(restarted_with(path, "GET")), 1, path)
            self.assertGreaterEqual(asyncio.run(restarted_with("/upload", "PUT", ends_after=1.5)), 1.4)


if __name__ == "__main__":
    unittest.main()
