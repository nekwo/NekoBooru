import os
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import auto_tag_support as support
from media_files import MP4_START, read_as_a_video


class AutoTagSettingsApiTests(support.AutoTagApiTestCase):
    """Settings endpoints around auto-tagging: extension and AI model defaults, secrets, yt-dlp cookies."""

    def test_only_an_admin_is_shown_the_worker_address(self):
        from fastapi.testclient import TestClient

        self._set_auto_tag_settings(remoteEnabled=True, remoteUrl="http://worker.test")
        login = {"username": "bob", "password": "hunter2222"}
        created = self.client.post("/api/auth/users", json=login)
        self.assertEqual(created.status_code, 200, created.text)
        bob = TestClient(self.client.app)
        self.assertEqual(bob.post("/api/auth/login", json=login).status_code, 200)

        with patch("httpx.get", side_effect=OSError("no answer from worker.test")):
            for path in ("settings", "status"):
                admin_sees, bob_sees = (c.get(f"/api/auto-tags/{path}") for c in (self.client, bob))
                self.assertIn("http://worker.test", admin_sees.text)
                self.assertNotIn("worker.test", bob_sees.text)
                self.assertEqual(bob_sees.json().keys(), admin_sees.json().keys())
        # The post page asks these two whether a worker does the tagging.
        self.assertTrue(bob_sees.json()["remote"]["enabled"] and bob_sees.json()["remote"]["url"])

    def test_extension_upload_defaults_can_be_saved(self):
        default_response = self.client.get("/api/settings/extension")
        self.assertEqual(default_response.status_code, 200, default_response.text)
        defaults = default_response.json()
        # modelDefaults is the shared AI model stack, which other tests in this
        # class write; only the extension's own toggles have fixed defaults.
        self.assertIsInstance(defaults.pop("modelDefaults"), dict)
        self.assertEqual(
            defaults,
            {
                "saveTweetTag": True,
                "saveTweetUsername": False,
                "saveSourcePageUrl": True,
                "saveMediaUrl": False,
                "saveSemanticAnalysis": False,
            },
        )

        updated = self.client.put(
            "/api/settings/extension",
            json={
                "saveTweetTag": False,
                "saveTweetUsername": True,
                "saveSourcePageUrl": False,
                "saveMediaUrl": True,
                "saveSemanticAnalysis": True,
                "modelDefaults": {
                    "wdEnabled": False,
                    "pixaiEnabled": True,
                    "characterModelEnabled": True,
                    "qwenEnabled": True,
                    "ocrEnabled": True,
                    "whisperEnabled": False,
                },
            },
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(
            updated.json(),
            {
                "saveTweetTag": False,
                "saveTweetUsername": True,
                "saveSourcePageUrl": False,
                "saveMediaUrl": True,
                "saveSemanticAnalysis": True,
                "modelDefaults": {
                    "wdEnabled": False,
                    "pixaiEnabled": True,
                    "characterModelEnabled": True,
                    "qwenEnabled": True,
                    "semanticPoliticalEnabled": True,
                    "ocrEnabled": True,
                    "whisperEnabled": False,
                },
            },
        )

        loaded = self.client.get("/api/settings/extension")
        self.assertEqual(loaded.status_code, 200, loaded.text)
        self.assertEqual(loaded.json(), updated.json())

    def test_ai_model_defaults_include_profile_specific_stacks(self):
        updated = self.client.put(
            "/api/settings/ai-model-defaults",
            json={
                "modelDefaults": {
                    "wdEnabled": True,
                    "pixaiEnabled": False,
                    "characterModelEnabled": False,
                    "qwenEnabled": False,
                    "profileDefaults": {
                        "anime": {
                            "wdEnabled": False,
                            "pixaiEnabled": True,
                            "characterModelEnabled": True,
                            "ocrEnabled": True,
                        },
                        "realistic": {
                            "wdEnabled": False,
                            "qwenEnabled": True,
                            "ocrEnabled": True,
                            "whisperEnabled": True,
                        },
                    },
                }
            },
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        defaults = updated.json()["modelDefaults"]
        self.assertTrue(defaults["profileDefaults"]["anime"]["pixaiEnabled"])
        self.assertTrue(defaults["profileDefaults"]["anime"]["characterModelEnabled"])
        self.assertTrue(defaults["profileDefaults"]["realistic"]["qwenEnabled"])
        self.assertTrue(defaults["profileDefaults"]["realistic"]["semanticPoliticalEnabled"])

        # The web app and the extension read the same stack.
        self.assertEqual(self.client.get("/api/settings/ai-model-defaults").json()["modelDefaults"], defaults)
        extension = self.client.get("/api/settings/extension")
        self.assertEqual(extension.status_code, 200, extension.text)
        self.assertEqual(extension.json()["modelDefaults"], defaults)

    def test_ytdlp_accepts_temporary_cookie_payload(self):
        from app.media import get_upload_path, remove_upload_token

        captured = {}

        def run_ytdlp(_do, *, options, cookies, **_task):
            captured["cookies"] = cookies
            Path(options["outtmpl"].replace("%(ext)s", "mp4")).write_bytes(MP4_START)
            return {"title": "locked video", "ext": "mp4"}

        cookies = "# Netscape HTTP Cookie File\n.x.com\tTRUE\t/\tTRUE\t0\tauth_token\tsecret\n"
        with patch("app.uploads.ytdlp.run_ytdlp", run_ytdlp), patch("httpx.AsyncClient.head", side_effect=Exception), read_as_a_video():
            response = self.client.post(
                "/api/uploads/from-ytdlp",
                json={"url": "https://x.com/user/status/1", "cookies": cookies},
            )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(captured["cookies"], cookies)
        token = response.json()["token"]
        temp_path = get_upload_path(token)
        self.assertTrue(temp_path.exists())
        temp_path.unlink(missing_ok=True)
        remove_upload_token(token)

    def test_the_saved_cookies_are_for_admins_until_one_shares_them(self):
        from fastapi.testclient import TestClient

        from app.core import settings
        from app.uploads.ytdlp import YtdlpFailed

        login = {"username": "downloader", "password": "downloader-password"}
        self.assertEqual(self.client.post("/api/auth/users", json=login).status_code, 200)
        token = self.client.post("/api/auth/token-login", json=login).json()["token"]
        member = TestClient(self.client.app, headers={"Authorization": f"Bearer {token}"})
        member.portal = self.client.portal  # one event loop for both, as on a server
        cookies = "# Netscape HTTP Cookie File\n.x.com\tTRUE\t/\tTRUE\t0\tauth_token\tsecret\n"
        used = []

        def run_ytdlp(_do, *, cookies, **_task):
            used.append(cookies)
            raise YtdlpFailed("failed", "nothing here")

        def uses(client):
            """Both for a whole video and for a clip."""
            used.clear()
            client.post("/api/uploads/from-ytdlp", json={"url": "https://x.com/user/status/1"})
            job = client.post("/api/upload-jobs", json={"kind": "remote_clip", "sourceUrl": "https://youtu.be/a"}).json()
            deadline = time.monotonic() + 10
            while len(used) < 2 and job["status"] != "failed" and time.monotonic() < deadline:
                time.sleep(0.02)
                job = client.get(f"/api/upload-jobs/{job['id']}").json()
            return list(used)

        saved = {"file": ("cookies.txt", cookies.encode())}
        with patch("app.uploads.ytdlp.run_ytdlp", run_ytdlp), \
                patch("app.uploads.video_source.run_ytdlp", run_ytdlp), \
                patch("app.uploads.clip_jobs.check_ffmpeg_available", return_value=True), \
                patch("app.uploads.clip_jobs.shutil.which", return_value="ffprobe"), \
                patch("httpx.AsyncClient.head", side_effect=Exception):
            self.client.post("/api/settings/ytdlp-cookies", files=saved)
            self.addCleanup(self.client.delete, "/api/settings/ytdlp-cookies")
            self.assertEqual(uses(self.client), [cookies] * 2)
            self.assertEqual(uses(member), [None] * 2)
            self.assertEqual(settings.ytdlp_cookies_file.read_bytes(), cookies.encode())
            self.assertEqual(member.put("/api/settings/ytdlp-cookies", json={"forEveryone": True}).status_code, 403)
            self.client.put("/api/settings/ytdlp-cookies", json={"forEveryone": True})
            self.assertEqual(uses(member), [cookies] * 2)
            # Another login is not shared because the last one was.
            self.client.delete("/api/settings/ytdlp-cookies")
            self.client.post("/api/settings/ytdlp-cookies", files=saved)
            self.assertEqual(uses(member), [None] * 2)

    def test_ytdlp_retries_logged_out_when_account_is_refused(self):
        from app.media import get_upload_path, remove_upload_token
        from app.uploads.ytdlp import YtdlpFailed

        attempts = []

        def run_ytdlp(_do, *, options, cookies, **_task):
            attempts.append(cookies)
            if cookies:
                raise YtdlpFailed(
                    "failed",
                    "ERROR: [twitter] 1: Error(s) while querying API: Your account is suspended "
                    "and is not permitted to access this feature.",
                )
            Path(options["outtmpl"].replace("%(ext)s", "mp4")).write_bytes(MP4_START)
            return {"title": "public video", "ext": "mp4"}

        cookies = "# Netscape HTTP Cookie File\n.x.com\tTRUE\t/\tTRUE\t0\tauth_token\tsecret\n"
        with patch("app.uploads.ytdlp.run_ytdlp", run_ytdlp), patch("httpx.AsyncClient.head", side_effect=Exception), read_as_a_video():
            response = self.client.post(
                "/api/uploads/from-ytdlp",
                json={"url": "https://x.com/user/status/1", "cookies": cookies},
            )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len(attempts), 2)
        self.assertTrue(attempts[0])
        self.assertIsNone(attempts[1])
        token = response.json()["token"]
        get_upload_path(token).unlink(missing_ok=True)
        remove_upload_token(token)

    def test_saved_cookies_are_for_the_servers_own_account_alone(self):
        from app.core import settings

        cookies = settings.ytdlp_cookies_file
        self.addCleanup(cookies.unlink, missing_ok=True)
        cookies.parent.mkdir(parents=True, exist_ok=True)
        cookies.write_bytes(b"older")
        cookies.chmod(0o644)
        sent = {"file": ("cookies.txt", b"# Netscape HTTP Cookie File\n")}
        self.assertEqual(self.client.post("/api/settings/ytdlp-cookies", files=sent).status_code, 200)
        self.assertEqual(cookies.read_bytes(), sent["file"][1])
        if os.name == "posix":  # Windows keeps no such mode
            self.assertEqual(cookies.stat().st_mode & 0o777, 0o600)

    def test_huggingface_token_lifecycle_does_not_echo_secret(self):
        with patch.dict(os.environ, {"HF_TOKEN": "", "HUGGINGFACE_HUB_TOKEN": ""}):
            response = self.client.delete("/api/auto-tags/huggingface-token")
            self.assertEqual(response.status_code, 200, response.text)

            response = self.client.put(
                "/api/auto-tags/huggingface-token",
                json={"token": "hf_test_secret"},
            )
            self.assertEqual(response.status_code, 200, response.text)
            body = response.json()
            self.assertTrue(body["huggingFaceTokenConfigured"])
            self.assertNotIn("hf_test_secret", response.text)

            response = self.client.delete("/api/auto-tags/huggingface-token")
            self.assertEqual(response.status_code, 200, response.text)
            self.assertFalse(response.json()["huggingFaceTokenConfigured"])

    def test_gelbooru_credentials_lifecycle_does_not_echo_api_key(self):
        with patch.dict(os.environ, {"GELBOORU_USER_ID": "", "GELBOORU_API_KEY": ""}):
            response = self.client.delete("/api/auto-tags/gelbooru-credentials")
            self.assertEqual(response.status_code, 200, response.text)

            response = self.client.put(
                "/api/auto-tags/gelbooru-credentials",
                json={"userId": "9455", "apiKey": "gelbooru_test_secret"},
            )
            self.assertEqual(response.status_code, 200, response.text)
            self.assertTrue(response.json()["gelbooruCredentialsConfigured"])
            self.assertNotIn("gelbooru_test_secret", response.text)

            response = self.client.put(
                "/api/auto-tags/gelbooru-credentials",
                json={"userId": "not-a-number", "apiKey": "still_secret"},
            )
            self.assertEqual(response.status_code, 400, response.text)
            self.assertNotIn("still_secret", response.text)

            response = self.client.delete("/api/auto-tags/gelbooru-credentials")
            self.assertEqual(response.status_code, 200, response.text)
            self.assertFalse(response.json()["gelbooruCredentialsConfigured"])

    def test_the_admin_log_says_who_changed_the_ai_and_never_a_secret(self):
        from app.ai import runtime_installer
        from app.ai.auto_tagger.local_models import downloads

        def log():
            return [(entry["action"], entry["about"]) for entry in self.client.get("/api/admin/log").json()["entries"]]

        path = "/api/auto-tags"
        before = self.client.get(f"{path}/settings").json()
        self.addCleanup(self.client.put, f"{path}/settings", json={"settings": before})
        self.addCleanup(setattr, runtime_installer, "_job", None)
        known = len(log())
        changed = {
            **before, "ocrEnabled": not before["ocrEnabled"], "maxTags": before["maxTags"] + 1,
            "remoteUrl": "http://me:url-secret@worker.test", "semanticPrompt": "prompt-secret",
        }
        for _ in range(2):  # saved again as it is, nothing is logged
            self.assertEqual(self.client.put(f"{path}/settings", json={"settings": changed}).status_code, 200)
        for name, body in (
            ("worker-token", {"token": "worker-secret"}), ("huggingface-token", {"token": "hf-secret"}),
            ("gelbooru-credentials", {"userId": "9455", "apiKey": "gelbooru-secret"}),
        ):
            self.assertEqual(self.client.put(f"{path}/{name}", json=body).status_code, 200)
            for _ in range(2):  # there is nothing to remove the second time
                self.assertEqual(self.client.delete(f"{path}/{name}").status_code, 200)
        self.assertEqual(self.client.put(f"{path}/worker-token", json={"token": " "}).status_code, 400)
        with patch("app.ai.routes.auto_tags.delete_model_cache", return_value={"deleted": True, "model": "WD Tagger"}):
            self.client.delete(f"{path}/models/wd")
        with patch.object(runtime_installer, "_run_install"):
            for _ in range(2):  # the second gets the first one's job
                self.client.post("/api/runtime/ai/install", json={"profile": "cpu", "force": True})
        runtime_installer._job = None
        self.addCleanup(setattr, downloads, "_download_job", None)
        with patch.object(downloads, "llama_cpp_importable", return_value=False), \
                patch.object(runtime_installer, "_verify_llama_cpp_available", return_value=False), \
                patch.object(runtime_installer, "_run_llama_cpp_install"), patch.object(downloads, "_run_model_download_job"):
            for model_id in ("qwen_gguf_q4", "qwen_gguf_q8"):  # a GGUF model brings llama.cpp, once
                self.assertEqual(self.client.post(f"{path}/models/{model_id}/download").status_code, 200)

        entries = log()
        ocr = "on" if changed["ocrEnabled"] else "off"
        self.assertEqual(entries[: len(entries) - known][::-1], [
            ("ai_settings_changed", f"max tags, semantic prompt, TrOCR Printed {ocr}, remote url"),
            ("worker_token_set", ""), ("worker_token_removed", ""),
            ("huggingface_token_set", ""), ("huggingface_token_removed", ""),
            ("gelbooru_key_set", ""), ("gelbooru_key_removed", ""),
            ("ai_model_deleted", "WD Tagger"),
            ("ai_packages_install_started", "Local CPU AI"),
            ("ai_packages_install_started", "llama.cpp"),
        ])
        self.assertNotIn("secret", str(entries))

    def test_saved_auto_tag_settings_are_normalized(self):
        from app.ai.auto_tagger import DEFAULT_SEMANTIC_PROMPT, validate_options
        from app.ai.auto_tagger.core import LEGACY_SEMANTIC_PROMPTS

        before = self.client.get("/api/auto-tags/settings").json()
        self.addCleanup(self.client.put, "/api/auto-tags/settings", json={"settings": before})
        for key, sent, stored in (
            ("semanticModelId", "qwen_gguf_q8", "qwen_gguf_q8"),
            ("semanticModelId", "bogus", "qwen"),
            ("torchDevice", "space_laser", "auto"),
            ("qwenVideoMaxFrames", 99, 64),
            ("videoFrameTime", "12.5", 12.5),
            ("videoFrameTime", -3, 0.0),
            ("videoFrameTime", "nonsense", None),
            ("semanticPrompt", "Return tags about city_pop.", "Return tags about city_pop."),
            ("semanticPrompt", "x" * 9000, "x" * 8000),
        ):
            saved = self.client.put("/api/auto-tags/settings", json={"settings": {**before, key: sent}})
            self.assertEqual(saved.status_code, 200, saved.text)
            self.assertEqual(self.client.get("/api/auto-tags/settings").json()[key], stored, (key, sent))

        # An empty prompt, or a saved copy of an older built-in one, becomes the current default.
        for prompt in ("  ", next(iter(LEGACY_SEMANTIC_PROMPTS))):
            self.assertEqual(validate_options({"semanticPrompt": prompt}).semanticPrompt, DEFAULT_SEMANTIC_PROMPT)

    def test_saving_settings_keeps_the_whole_default_prompt(self):
        from app.ai.auto_tagger import DEFAULT_SEMANTIC_PROMPT

        settings = self.client.get("/api/auto-tags/settings").json()
        # Whole, or already cut by a save from an older version.
        for stored in (DEFAULT_SEMANTIC_PROMPT, DEFAULT_SEMANTIC_PROMPT[:4000]):
            saved = self.client.put(
                "/api/auto-tags/settings", json={"settings": {**settings, "semanticPrompt": stored}}
            ).json()
            self.assertEqual(saved["semanticPrompt"], DEFAULT_SEMANTIC_PROMPT)


if __name__ == "__main__":
    unittest.main()
