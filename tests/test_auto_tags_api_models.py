import json
import os
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

import auto_tag_support as support
from needed_tools import needs_huggingface_hub


class AutoTagModelApiTests(support.AutoTagApiTestCase):
    """Model catalog, download, load, unload and cache endpoints, remote inference, and runtime restart."""

    def test_concurrent_inference_is_serialized_without_blocking_the_api(self):
        """Several extension popups tagging at once must queue, not collide."""
        import threading
        from app.ai import auto_tagger

        self._enable_auto_tags()
        token = self._upload_image_token()
        counter_lock = threading.Lock()
        state = {"concurrent": 0, "peak": 0}
        started, answered = threading.Event(), threading.Event()
        released, statuses = [], []

        def fake_pipeline(path, opts):
            with counter_lock:
                state["concurrent"] += 1
                state["peak"] = max(state["peak"], state["concurrent"])
            started.set()
            released.append(answered.wait(timeout=5))
            time.sleep(0.05)
            with counter_lock:
                state["concurrent"] -= 1
            return auto_tagger.AutoTagResult(enabled=True, model="fake", tags=["x"])

        def infer():
            files = {"file": ("concurrent.png", b"image", "image/png")}
            statuses.append(self.client.post("/api/auto-tags/infer", files=files, data={"options": "{}"}).status_code)

        def preview():
            statuses.append(self.client.post(f"/api/uploads/{token}/auto-tags/preview", json={}).status_code)

        with patch.object(auto_tagger.dispatch, "_infer_local_locked", fake_pipeline):
            for target in (infer, preview):
                started.clear()
                answered.clear()
                threads = [threading.Thread(target=target) for _ in range(2)]
                for thread in threads:
                    thread.start()
                self.assertTrue(started.wait(timeout=5))
                # Inference is still running and must not hold the event loop.
                self.assertEqual(self.client.get("/api/auto-tags/models/load-job").status_code, 200)
                answered.set()
                for thread in threads:
                    thread.join(timeout=15)

        self.assertEqual(statuses, [200] * 4)
        self.assertEqual(released, [True] * 4, "the API did not answer while a model was running")
        self.assertEqual(state["peak"], 1, "inference must not run concurrently")

    def test_starting_a_download_does_not_stall_the_api(self):
        started, answered, released = threading.Event(), threading.Event(), []

        def slow_start(ids):
            started.set()
            released.append(answered.wait(timeout=3))
            return {"id": "job"}

        with patch("app.ai.routes.auto_tags.start_model_download", slow_start):
            for path in ("models/qwen_gguf_q4/download", "models/download-all"):
                started.clear()
                answered.clear()
                request = threading.Thread(target=self.client.post, args=(f"/api/auto-tags/{path}",))
                request.start()
                self.assertTrue(started.wait(timeout=5))
                self.assertEqual(self.client.get("/api/auto-tags/models/load-job").status_code, 200)
                answered.set()
                request.join(timeout=10)

        self.assertEqual(released, [True, True], "the API did not answer while a download was starting")

    def test_unloading_or_deleting_a_model_waits_for_tagging_without_stalling_the_api(self):
        from app.ai import auto_tagger

        tagging_done, done_first = threading.Event(), []

        class FakeTagger:
            providers = ()

            def is_loaded(self):
                return False

            def unload(self):
                done_first.append(tagging_done.is_set())
                return True

        fake, real = FakeTagger(), auto_tagger.loading.tagger_for_model
        with patch.object(auto_tagger.loading, "tagger_for_model", lambda mid: fake if mid == "camie" else real(mid)):
            for method, path in (("POST", "models/camie/unload"), ("DELETE", "models/camie")):
                tagging_done.clear()
                auto_tagger.local_models.runtime.gpu_work_lock.acquire()
                with ThreadPoolExecutor(2) as pool:
                    asked = pool.submit(self.client.request, method, f"/api/auto-tags/{path}")
                    try:
                        time.sleep(0.3)
                        other = pool.submit(self.client.get, "/api/auto-tags/models/load-job")
                        self.assertEqual(other.result(timeout=3).status_code, 200)
                    finally:
                        tagging_done.set()
                        auto_tagger.local_models.runtime.gpu_work_lock.release()
                    self.assertEqual(asked.result(timeout=10).status_code, 200)
        self.assertEqual(done_first, [True, True])

    def test_cancelling_an_ai_runtime_install_ends_as_cancelled_before_another_can_start(self):
        from app.ai import runtime_installer

        started, stopped, let_go = threading.Event(), threading.Event(), threading.Event()

        class FakePip:
            """Runs until it is stopped, and takes a moment to go."""

            def __init__(self, *_args, **_kwargs):
                self.stdout = self.output()
                started.set()

            def output(self):
                yield "Collecting torch\n"
                stopped.wait(timeout=5)
                let_go.wait(timeout=5)

            def poll(self):
                return None

            def terminate(self):
                stopped.set()

            def wait(self):
                return 1

        self.addCleanup(let_go.set)
        self.addCleanup(setattr, runtime_installer, "_job", None)
        with patch.object(runtime_installer.subprocess, "Popen", FakePip):
            first = self.client.post("/api/runtime/ai/install", json={"profile": "cpu"}).json()
            self.assertTrue(started.wait(timeout=5))
            self.assertEqual(self.client.post("/api/runtime/ai/cancel-install").json()["status"], "cancelling")
            second = self.client.post("/api/runtime/ai/install", json={"profile": "cpu"}).json()
            self.assertEqual((second["id"], second["status"]), (first["id"], "cancelling"))
            let_go.set()
            for _ in range(100):
                job = self.client.get("/api/runtime/ai/install-job").json()
                if job["finishedAt"]:
                    break
                time.sleep(0.02)

        self.assertEqual((job["status"], job["error"]), ("cancelled", None))

    def test_an_older_ai_runtime_is_updated_instead_of_called_installed(self):
        from app.ai import runtime_installer

        def install():
            return self.client.post("/api/runtime/ai/install", json={"profile": "cpu"}).json()

        self.addCleanup(setattr, runtime_installer, "_job", None)
        self.addCleanup(runtime_installer._receipt_path().unlink, missing_ok=True)
        def outdated():
            return self.client.get("/api/runtime/ai/profiles").json()["outdated"]

        self.assertFalse(outdated())  # nothing is installed
        # As written before the receipt said what the packages were installed from.
        runtime_installer._write_receipt("cpu", {"verified": True})
        self.assertTrue(outdated())
        with patch.object(runtime_installer, "_run"), \
             patch.object(runtime_installer, "_verify_runtime", return_value={"verified": True}):
            self.assertNotEqual(install()["id"], "already-installed")
            for _ in range(100):
                job = self.client.get("/api/runtime/ai/install-job").json()
                if job["finishedAt"]:
                    break
                time.sleep(0.02)
            self.assertEqual(job["status"], "completed")
            self.assertEqual(install()["id"], "already-installed")
        self.assertFalse(outdated())

    def test_the_receipt_an_older_linux_installer_wrote_is_read(self):
        from app.ai import runtime_installer

        folder = runtime_installer.ai_venv_python().parents[1]
        folder.mkdir(parents=True, exist_ok=True)
        older = folder / ".nekobooru-ai-runtime.json"
        self.addCleanup(older.unlink, missing_ok=True)
        self.addCleanup((folder / "nekobooru-ai-runtime.json").unlink, missing_ok=True)
        older.write_text(json.dumps({
            "kind": "nekobooru-ai-runtime", "target": "legacy", "requirements": "backend/requirements-tagger-legacy.txt",
        }), encoding="utf-8")
        answer = self.client.get("/api/runtime/ai/profiles").json()
        self.assertEqual((answer["installed"]["profile"], answer["outdated"]), ("gpu-cu126-legacy", True))

        runtime_installer._write_receipt("cpu", {"verified": True, "requirements": runtime_installer._requirements_version()})
        answer = self.client.get("/api/runtime/ai/profiles").json()
        self.assertEqual((answer["installed"]["profile"], answer["outdated"]), ("cpu", False))

    def test_the_nvidia_packages_are_not_tried_with_a_python_too_old_for_them(self):
        import subprocess

        from app.ai import runtime_installer

        self.addCleanup(setattr, runtime_installer, "_job", None)
        asked = []

        class FakePip:
            stdout = ()

            def __init__(self, command, **_kwargs):
                asked.append(" ".join(command))

            def wait(self):
                return 0

        def python(version):
            return lambda command, **_options: subprocess.CompletedProcess(command, 0, stdout=f"{version}\n")

        for profile, version, expected in (
            ("gpu-cu128", "[3, 10]", False), ("gpu-cu126-legacy", "[3, 10]", False), ("gpu-cu128", "[3, 11]", True), ("cpu", "[3, 10]", True),
        ):
            asked.clear()
            with self.subTest(profile, version=version), \
                 patch.object(runtime_installer.platform, "system", return_value="Windows"), \
                 patch.object(runtime_installer.subprocess, "Popen", FakePip), \
                 patch.object(runtime_installer.subprocess, "run", python(version)):
                self.client.post("/api/runtime/ai/install", json={"profile": profile, "force": True})
                for _ in range(100):
                    job = self.client.get("/api/runtime/ai/install-job").json()
                    if job["finishedAt"]:
                        break
                    time.sleep(0.02)
                self.assertEqual(any("requirements-tagger" in command for command in asked), expected, job["error"])
                if not expected:
                    self.assertEqual(job["status"], "failed")
                    self.assertIn("Python 3.11 or newer", job["error"])

    def test_cancelling_with_no_ai_runtime_install_running_answers(self):
        from app.ai import runtime_installer

        answers = []
        # Its own lock and a thread: the bug was that the server never answered again.
        with patch.object(runtime_installer, "_job", None), \
             patch.object(runtime_installer, "_job_lock", threading.Lock()):
            cancel = threading.Thread(target=lambda: answers.append(runtime_installer.cancel_install()), daemon=True)
            cancel.start()
            cancel.join(timeout=3)
        self.assertEqual(answers, [{"status": "idle"}])

    def test_worker_inference_needs_the_configured_token(self):
        from app.ai.routes import worker as worker_routes

        def infer(client=self.client, **headers):
            files = {"file": ("x.bin", b"x", "application/octet-stream")}
            return client.post("/api/auto-tags/infer", files=files, headers=headers).status_code

        # Without a token only this machine may call, and only a worker that no network reaches.
        with patch.object(worker_routes, "tagger_worker_token", return_value=None):
            with patch.object(worker_routes.settings, "host", "0.0.0.0"):
                self.assertEqual(infer(), 403)
            with patch.object(worker_routes.settings, "host", "127.0.0.1"):
                self.assertEqual(infer(), 200)
                other_machine = TestClient(self.client.app, client=("192.168.1.20", 50000))
                self.assertEqual(infer(other_machine), 403)
                # A proxy on this machine is loopback too, but says whom it speaks for.
                for header in ("X-Forwarded-For", "Forwarded", "X-Real-IP", "CF-Connecting-IP"):
                    self.assertEqual(infer(**{header: "127.0.0.1"}), 403, header)
                # Or is known to be one, and says nothing.
                with patch.object(worker_routes.settings, "trusted_proxies", "127.0.0.1"):
                    self.assertEqual(infer(), 403)
        with patch.object(worker_routes, "tagger_worker_token", return_value="worker-secret"):
            self.assertEqual(infer(), 401)
            self.assertEqual(infer(**{"X-Tagger-Token": "wrong"}), 401)
            self.assertEqual(infer(**{"X-Tagger-Token": "worker-secret"}), 200)

    def test_the_main_server_reads_its_workers_status_with_the_worker_token(self):
        import httpx

        from app.ai.routes import worker as worker_routes

        self._set_auto_tag_settings(remoteEnabled=True, remoteUrl="http://worker.test")
        # The worker is this same app; only the token gets a caller in, not a login.
        worker = TestClient(self.client.app, client=("192.168.1.20", 50000))
        torch = {"available": True, "cudaAvailable": True, "devices": [{"name": "RTX"}], "error": f"no {self.tmp.name}/x"}

        def remote(answer=None, sent_token="worker-secret"):
            def fake_get(url, headers=None, timeout=None):
                return answer or worker.get(httpx.URL(url).path, headers=headers)

            with patch("httpx.get", fake_get), \
                 patch.object(worker_routes, "tagger_worker_token", return_value="worker-secret"), \
                 patch("app.ai.auto_tagger.remote_worker.tagger_worker_token", return_value=sent_token), \
                 patch("app.ai.auto_tagger.loading.torch_runtime_info", return_value=torch):
                return self.client.get("/api/auto-tags/status").json()["remote"]

        with patch.object(worker_routes, "tagger_worker_token", return_value="worker-secret"):
            self.assertEqual(worker.get("/api/auto-tags/worker-status").status_code, 401)

        working = remote()
        self.assertEqual((working["reachable"], working["error"]), (True, None))
        self.assertEqual(working["worker"]["torch"]["devices"], [{"name": "RTX"}])
        self.assertNotIn(Path(self.tmp.name).name, json.dumps(working["worker"]))
        self.assertNotIn("worker-secret", json.dumps(working))

        refused = remote(sent_token="wrong")
        self.assertEqual((refused["reachable"], refused["error"]), (False, "worker_error_401"))
        # A worker from before this route existed answers 404.
        older = remote(httpx.Response(404, json={"detail": "Not found"}))
        self.assertEqual((older["reachable"], older["worker"], older["error"]), (False, None, "worker_error_404"))

    def test_status_describes_torch_without_importing_it(self):
        import sys

        package = Path(self.tmp.name) / "installed" / "torch"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("raise RuntimeError('imported')", encoding="utf-8")
        (package / "version.py").write_text(
            "from typing import Optional\n__version__ = '2.11.0+cu128'\n"
            "cuda: Optional[str] = '12.8'\nhip: Optional[str] = None\n",
            encoding="utf-8",
        )
        card = {"index": 0, "name": "RTX", "totalMemoryGb": 23.99, "allocatedGb": 0.0, "reservedGb": 0.0}
        without_torch = {name: module for name, module in sys.modules.items() if name.split(".")[0] != "torch"}
        for driver, usable in ((13, True), (11, False)):
            with patch.dict(sys.modules, without_torch, clear=True), \
                 patch.object(sys, "path", [str(package.parent), *sys.path]), \
                 patch.dict(os.environ), \
                 patch("app.ai.auto_tagger.local_models.installed._ask_nvml", return_value=(driver, [card])), \
                 patch("app.ai.auto_tagger.local_models.installed._gpus", None):
                os.environ.pop("CUDA_VISIBLE_DEVICES", None)
                torch = self.client.get("/api/auto-tags/status").json()["torch"]
            self.assertNotIn("error", torch)
            self.assertEqual((torch["version"], torch["cudaVersion"]), ("2.11.0+cu128", "12.8"))
            self.assertEqual((torch["cudaAvailable"], torch["devices"]), (usable, [card] if usable else []))

    def test_worker_inference_refuses_a_file_over_the_upload_limit(self):
        from app.ai.routes import worker as worker_routes

        self._enable_auto_tags()
        limit = 1024
        head = b'--x\r\nContent-Disposition: form-data; name="file"; filename="x.png"\r\n\r\n'

        def chunks():
            # Never says how long it is, and never ends the file.
            yield head
            for _ in range(8):
                yield b"x" * 1024 * 1024

        with patch.object(worker_routes.settings, "max_direct_upload_size", limit), \
             patch.object(worker_routes, "infer_local", return_value=self._fake_result()) as infer:
            for size, expected in ((limit, 200), (limit + 1, 413)):
                sent = self.client.post("/api/auto-tags/infer", files={"file": ("x.png", b"x" * size, "image/png")})
                self.assertEqual(sent.status_code, expected, sent.text)
            endless = self.client.post(
                "/api/auto-tags/infer", content=chunks(), headers={"Content-Type": "multipart/form-data; boundary=x"}
            )
            self.assertEqual(endless.status_code, 413, endless.text)
        self.assertEqual(infer.call_count, 1)

    def test_model_catalog_lists_downloadable_models(self):
        response = self.client.get("/api/auto-tags/models")

        self.assertEqual(response.status_code, 200, response.text)
        ids = {model["id"] for model in response.json()["models"]}
        self.assertIn("wd", ids)
        self.assertIn("pixai", ids)
        self.assertIn("camie", ids)
        self.assertIn("cl", ids)
        self.assertIn("haruka", ids)
        self.assertIn("haruka_lite", ids)
        self.assertIn("qwen", ids)
        self.assertIn("qwen_gguf_q4", ids)
        self.assertIn("qwen_gguf_q8", ids)
        self.assertIn("ocr", ids)
        self.assertIn("whisper", ids)
        by_id = {model["id"]: model for model in response.json()["models"]}
        self.assertIn("downloadSize", by_id["qwen"])
        self.assertIn("vramRequirement", by_id["qwen"])
        self.assertIn("loaded", by_id["wd"])
        self.assertEqual(by_id["qwen_gguf_q4"]["backend"], "gguf")
        self.assertEqual(by_id["qwen_gguf_q8"]["quantization"], "Q8_0")

    def test_model_registry_is_served_once_for_every_surface(self):
        from app.ai.auto_tagger import AutoTagOptions, MODEL_REGISTRY

        response = self.client.get("/api/auto-tags/registry")
        self.assertEqual(response.status_code, 200, response.text)
        registry = response.json()
        self.assertLessEqual(set(registry["flagKeys"]), set(AutoTagOptions.__dataclass_fields__))
        by_id = {model["id"]: model for model in registry["models"]}
        self.assertEqual(set(by_id), set(MODEL_REGISTRY))
        for model in registry["models"]:
            self.assertIn(model["settingKey"], registry["flagKeys"], model["id"])
            self.assertTrue(model["runtimePackages"], model["id"])
        self.assertEqual(by_id["camie"]["settingKey"], "characterModelEnabled")
        self.assertEqual(by_id["qwen_gguf_q4"]["settingKey"], "qwenEnabled")
        for profile in ("anime", "realistic"):
            self.assertEqual(set(registry["profiles"][profile]["models"]), set(registry["flagKeys"]))

        # Saving defaults keeps every registry flag, in the custom stack and in each profile.
        stack = {key: True for key in registry["flagKeys"]}
        saved = self.client.put(
            "/api/settings/ai-model-defaults",
            json={"modelDefaults": {**stack, "profileDefaults": {"anime": stack, "realistic": stack}}},
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        defaults = saved.json()["modelDefaults"]
        self.assertEqual({key: defaults[key] for key in registry["flagKeys"]}, stack)
        self.assertEqual(defaults["profileDefaults"]["anime"], stack)

        # The copies the clients ship (the web tests' fixture, the extension's
        # offline fallback) must be exactly what the server serves.
        root = Path(__file__).resolve().parents[1]
        fixture = root / "frontend" / "src" / "ai" / "aiModelRegistry.fixture.json"
        self.assertEqual(json.loads(fixture.read_text(encoding="utf-8")), registry)
        extension = (root / "browser-extension" / "upload" / "upload-ai-models.js").read_text(encoding="utf-8")
        start = extension.index("/* registry:start */") + len("/* registry:start */")
        end = extension.index("/* registry:end */")
        self.assertEqual(json.loads(extension[start:end]), registry)

    def test_download_all_leaves_out_opt_in_models_which_can_be_asked_for_alone(self):
        before = self.client.get("/api/auto-tags/settings").json()
        self.addCleanup(self.client.put, "/api/auto-tags/settings", json={"settings": before})

        for selected in ("qwen", "qwen_gguf_q4"):
            self.client.put("/api/auto-tags/settings", json={"settings": {**before, "semanticModelId": selected}})
            with patch("app.ai.routes.auto_tags.start_model_download", return_value={"id": "job"}) as start:
                response = self.client.post("/api/auto-tags/models/download-all")
            self.assertEqual(response.status_code, 200, response.text)
            ids = set(start.call_args.args[0])
            self.assertLessEqual({"wd", "camie", "pixai", "haruka", selected}, ids)
            # CL Tagger is gated and 2.3 GB, and Haruka Lite is Haruka again, so they are opt-in.
            self.assertFalse(({"cl", "haruka_lite", "qwen", "qwen_gguf_q4", "qwen_gguf_q8"} - {selected}) & ids)

        with patch("app.ai.routes.auto_tags.start_model_download", return_value={"id": "job"}) as start:
            self.assertEqual(self.client.post("/api/auto-tags/models/cl/download").json(), {"id": "job"})
        start.assert_called_once_with(["cl"])

    def test_model_download_cancel_marks_queued_models_cancelled(self):
        from app.ai import auto_tagger

        now = time.time()
        with auto_tagger.local_models.downloads._download_lock:
            previous_job = auto_tagger.local_models.downloads._download_job
            auto_tagger.local_models.downloads._download_job = {
                "id": "job-cancel",
                "status": "running",
                "cancelRequested": False,
                "modelIds": ["ocr", "whisper"],
                "total": 2,
                "completed": 0,
                "failed": 0,
                "error": None,
                "createdAt": now,
                "updatedAt": now,
                "models": {
                    "ocr": {
                        "id": "ocr",
                        "name": "TrOCR Printed",
                        "repoId": "microsoft/trocr-base-printed",
                        "status": "queued",
                        "current": "",
                        "updatedAt": now,
                    },
                    "whisper": {
                        "id": "whisper",
                        "name": "Whisper Small",
                        "repoId": "openai/whisper-small",
                        "status": "queued",
                        "current": "",
                        "updatedAt": now,
                    },
                },
            }

        try:
            cancelled = self.client.post("/api/auto-tags/models/download-job/cancel").json()
            self.assertEqual(cancelled["status"], "cancelled")
            self.assertEqual(cancelled["models"]["ocr"]["status"], "cancelled")
            self.assertEqual(cancelled["models"]["whisper"]["status"], "cancelled")
            self.assertEqual(self.client.get("/api/auto-tags/models/download-job").json()["status"], "cancelled")
        finally:
            with auto_tagger.local_models.downloads._download_lock:
                auto_tagger.local_models.downloads._download_job = previous_job

    def test_model_files_are_not_deleted_until_a_cancelled_download_has_stopped(self):
        from app.ai import auto_tagger

        stopping = {"id": "job", "status": "cancelling", "cancelRequested": True, "models": {"ocr": {"status": "cancelling"}}}
        with patch.object(auto_tagger.local_models.downloads, "_download_job", stopping):
            self.assertEqual(self.client.delete("/api/auto-tags/models/ocr").status_code, 409)

        # Or when a download starts while the delete waits for the GPU.
        class FakeTagger:
            providers = ()

            def unload(self):
                auto_tagger.local_models.downloads._download_job = stopping

        with patch.object(auto_tagger.local_models.downloads, "_download_job", None), \
             patch.object(auto_tagger.loading, "tagger_for_model", lambda mid: FakeTagger()), \
             patch.object(auto_tagger.loading.shutil, "rmtree") as deleted:
            self.assertEqual(self.client.delete("/api/auto-tags/models/ocr").status_code, 409)
        deleted.assert_not_called()

    def test_a_model_can_be_loaded_and_unloaded(self):
        from app.ai import auto_tagger

        class FakeTagger:
            providers = ()

            loaded = False

            def is_loaded(self):
                return self.loaded

            def ensure_loaded(self):
                self.loaded = True

            def unload(self):
                self.loaded = False
                return True

        fake, real = FakeTagger(), auto_tagger.loading.tagger_for_model
        with patch.object(auto_tagger.loading, "tagger_for_model", lambda mid: fake if mid == "camie" else real(mid)):
            self.assertEqual(self.client.post("/api/auto-tags/models/camie/load").status_code, 200)
            for _ in range(100):
                job = self.client.get("/api/auto-tags/models/load-job").json()
                if job and job.get("status") == "completed":
                    break
                time.sleep(0.05)
            self.assertEqual((job["modelId"], job["status"]), ("camie", "completed"))

            unloaded = self.client.post("/api/auto-tags/models/camie/unload")
            self.assertEqual(unloaded.status_code, 200, unloaded.text)
            self.assertFalse(unloaded.json()["loaded"])
        self.assertFalse(fake.loaded)
        self.assertEqual(self.client.post("/api/auto-tags/models/nope/load").status_code, 404)

    def test_runtime_restart_route_reports_unavailable_without_handler(self):
        from app.system.restart import clear_restart_handler

        clear_restart_handler()
        status = self.client.get("/api/runtime/status")
        self.assertEqual(status.status_code, 200, status.text)
        self.assertFalse(status.json()["restart"]["available"])

        response = self.client.post("/api/runtime/restart")
        self.assertEqual(response.status_code, 409)

    def test_runtime_restart_route_invokes_registered_handler(self):
        from app.system.restart import clear_restart_handler, register_restart_handler

        try:
            started, stopped = [], threading.Event()

            def start_next(arguments):
                started.append(arguments)
                Path(arguments[-1]).touch()  # as the next copy does when it has loaded
                return Mock(poll=Mock(return_value=None))

            register_restart_handler(start_next, stopped.set)
            response = self.client.post("/api/runtime/restart")

            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["status"], "restarting")
            self.assertTrue(stopped.wait(timeout=5))
            self.assertEqual(len(started), 1)

            # The next copy cannot load: this one keeps running, and can be asked again.
            stopped.clear()
            register_restart_handler(lambda arguments: Mock(poll=Mock(return_value=1)), stopped.set)
            self.assertEqual(self.client.post("/api/runtime/restart").status_code, 200)
            self.assertFalse(stopped.wait(timeout=0.5))
        finally:
            clear_restart_handler()

    @needs_huggingface_hub
    def test_delete_model_cache_removes_snapshot_models(self):
        from app.ai import auto_tagger
        from app.ai.auto_tagger import delete_model_cache, model_cache_status

        repo_cache = (
            Path(self.tmp.name)
            / "models"
            / "huggingface"
            / "hub"
            / "models--Camais03--camie-tagger-v2"
        )
        snapshot = repo_cache / "snapshots" / "abc123"
        snapshot.mkdir(parents=True, exist_ok=True)
        (snapshot / "camie-tagger-v2.onnx").write_bytes(b"fake")
        (snapshot / "camie-tagger-v2-metadata.json").write_text("{}", encoding="utf-8")
        (repo_cache / "blobs").mkdir(exist_ok=True)
        (repo_cache / "blobs" / "partial.incomplete").write_bytes(b"partial")

        with patch.dict(os.environ, {"NEKO_MODELS_DIR": str(Path(self.tmp.name) / "models")}):
            self.assertTrue(model_cache_status("camie")["downloaded"])
            result = delete_model_cache("camie")
            camie_status = next(model for model in result["models"] if model["id"] == "camie")
            self.assertTrue(result["deleted"])
            self.assertFalse(camie_status["downloaded"])
            self.assertFalse(repo_cache.exists())


if __name__ == "__main__":
    unittest.main()
