import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import auto_tag_support as support
from needed_tools import needs_huggingface_hub, needs_numpy


class AutoTagRuntimeTests(unittest.TestCase):
    """Model dispatch, the download and load queues, ONNX/CUDA/torch runtime handling, and the taggers themselves."""

    @classmethod
    def setUpClass(cls):
        support.add_backend_path()

    def test_a_model_that_cannot_run_says_what_to_install(self):
        from app.ai.auto_tagger import AutoTagOptions, tag_media

        for flag, name in (
            ("wdEnabled", "WD Tagger"),
            ("pixaiEnabled", "PixAI Tagger v0.9"),
            ("characterModelEnabled", "Camie Tagger v2"),
            ("clEnabled", "CL Tagger v2"),
            ("harukaEnabled", "Haruka Tagger"),
            ("harukaLiteEnabled", "Haruka Lite"),
        ):
            for runtime, error, action in (
                (True, "model_not_downloaded", "download_model"),
                (False, "missing_runtime_dependency", "install_ai_runtime"),
            ):
                with self.subTest(flag=flag, error=error), \
                     patch("app.ai.auto_tagger.dispatch.runtime_available", return_value=runtime), \
                     patch("app.ai.auto_tagger.dispatch.model_cache_status", return_value={"downloaded": False}):
                    result = tag_media(
                        Path("sample.png"), AutoTagOptions(enabled=True, **{"wdEnabled": False, flag: True})
                    )
                self.assertEqual(result.error, f"{name}: {error}")
                self.assertEqual(result.evidence["models"][0]["evidence"]["action"], action)

        nothing = tag_media(Path("sample.png"), AutoTagOptions(enabled=True, wdEnabled=False))
        self.assertEqual(nothing.error, "no_models_enabled")

    @needs_huggingface_hub
    def test_download_requests_queue_onto_a_running_job(self):
        import threading
        from app.ai import auto_tagger

        release = threading.Event()
        repos = []

        def fake_snapshot_download(**kwargs):
            repos.append(kwargs["repo_id"])
            release.wait(timeout=10)
            # What huggingface_hub 1.0 and later ask of the progress bar.
            bar = kwargs["tqdm_class"](desc="Downloading bytes", total=10, unit="B")
            bar.update(10)
            bar.set_postfix_str(f"{bar.format_dict.get('rate')} B/s", refresh=False)
            bar.set_description_str("Download complete")
            return "/fake"

        auto_tagger.local_models.downloads._download_job = None
        try:
            def cached(model_id):
                there = release.is_set() and auto_tagger.MODEL_REGISTRY[model_id]["repoId"] in repos
                return {"downloaded": there, "files": {}}

            with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"NEKO_MODELS_DIR": tmp}), \
                 patch("huggingface_hub.snapshot_download", fake_snapshot_download), \
                 patch.object(auto_tagger.local_models.downloads, "model_cache_status", cached):
                first = auto_tagger.start_model_download(["wd"])
                for _ in range(100):
                    if repos:
                        break
                    time.sleep(0.05)

                queued = auto_tagger.start_model_download(["camie", "pixai"])
                self.assertEqual(queued["id"], first["id"])
                self.assertEqual(queued["queued"], ["camie", "pixai"])
                self.assertEqual(queued["total"], 3)

                # Asking for something already queued must not duplicate it.
                self.assertEqual(auto_tagger.start_model_download(["camie"])["queued"], [])

                release.set()
                for _ in range(200):
                    job = auto_tagger.current_download_job()
                    if job["status"] in {"completed", "failed"}:
                        break
                    time.sleep(0.05)

            job = auto_tagger.current_download_job()
            self.assertEqual(job["status"], "completed")
            self.assertEqual(job["completed"], 3)
            self.assertEqual(job["models"]["wd"]["bytesDownloaded"], 10)
            self.assertEqual(len(repos), 3)
        finally:
            release.set()
            auto_tagger.local_models.downloads._download_job = None

    def test_second_model_load_queues_instead_of_returning_the_running_job(self):
        import threading
        from app.ai import auto_tagger

        gate = threading.Event()
        order = []

        class FakeTagger:
            def __init__(self, name):
                self.name = name
                self._loaded = False

            def is_loaded(self):
                return self._loaded

            def ensure_loaded(self, *args, **kwargs):
                gate.wait(timeout=10)
                self._loaded = True
                order.append(self.name)
                return True

        fakes = {"wd": FakeTagger("wd"), "camie": FakeTagger("camie")}
        auto_tagger.loading._load_job = None
        auto_tagger.loading._load_queue.clear()
        auto_tagger.loading._load_worker = None
        try:
            with patch.object(auto_tagger.loading, "tagger_for_model", lambda mid: fakes[mid]),                  patch.object(auto_tagger.loading, "wd_tagger", fakes["wd"]):
                auto_tagger.start_model_load("wd")
                for _ in range(100):
                    if auto_tagger.current_model_load_job().get("modelId") == "wd":
                        break
                    time.sleep(0.05)

                # Used to hand back the in-flight wd job, so camie never loaded
                # and the UI polled a load that was never going to happen.
                second = auto_tagger.start_model_load("camie")
                self.assertEqual(second["modelId"], "wd")
                self.assertEqual(second["queued"], ["camie"])

                gate.set()
                for _ in range(200):
                    job = auto_tagger.current_model_load_job()
                    if not job["queued"] and job.get("modelId") == "camie" and job["status"] == "completed":
                        break
                    time.sleep(0.05)

            self.assertEqual(order, ["wd", "camie"])
        finally:
            gate.set()
            auto_tagger.loading._load_job = None
            auto_tagger.loading._load_queue.clear()

    def test_model_load_waits_for_in_flight_inference(self):
        import threading
        from app.ai import auto_tagger

        events = []
        inference_started = threading.Event()
        finish_inference = threading.Event()

        def slow_infer(path, opts):
            events.append("infer:start")
            inference_started.set()
            finish_inference.wait(timeout=10)
            events.append("infer:end")
            return auto_tagger.AutoTagResult(enabled=True, model="fake")

        class FakeTagger:
            _loaded = False

            def is_loaded(self):
                return self._loaded

            def ensure_loaded(self, *args, **kwargs):
                events.append("load:start")
                self._loaded = True
                return True

        auto_tagger.loading._load_job = None
        auto_tagger.loading._load_queue.clear()
        auto_tagger.loading._load_worker = None
        try:
            # Patch the inner function: infer_local itself now takes the GPU lock.
            with patch.object(auto_tagger.dispatch, "_infer_local_locked", slow_infer), \
                 patch.object(auto_tagger.loading, "tagger_for_model", lambda mid: FakeTagger()):
                tag_thread = threading.Thread(
                    target=auto_tagger.tag_media,
                    args=(Path("sample.png"), auto_tagger.AutoTagOptions(enabled=True)),
                    daemon=True,
                )
                tag_thread.start()
                self.assertTrue(inference_started.wait(timeout=5))

                auto_tagger.start_model_load("camie")
                time.sleep(0.3)
                # Loading a second model mid-inference is what used to OOM the process.
                self.assertEqual(events, ["infer:start"])

                finish_inference.set()
                tag_thread.join(timeout=5)
                for _ in range(100):
                    if "load:start" in events:
                        break
                    time.sleep(0.05)

            self.assertEqual(events, ["infer:start", "infer:end", "load:start"])
        finally:
            finish_inference.set()
            auto_tagger.loading._load_job = None
            auto_tagger.loading._load_queue.clear()

    @needs_numpy
    def test_cl_tagger_splits_categories_and_enforces_threshold_floor(self):
        import tempfile
        from PIL import Image
        import numpy as np
        from app.ai.auto_tagger import AutoTagOptions
        from app.ai.auto_tagger.taggers.onnx_taggers import ClTagger

        class FakeInput:
            name = "pixel_values"
            shape = [1, 3, 384, 384]

        class FakeSession:
            def get_inputs(self):
                return [FakeInput()]

            def run(self, *_args, **_kwargs):
                # logits -> sigmoid: 0.88, 0.55, 0.98, 0.98, 0.98, 0.98
                return [np.asarray([[2.0, 0.2, 4.0, 4.0, 4.0, 4.0]], dtype=np.float32)]

        tagger = ClTagger()
        tagger._loaded = True
        tagger._session = FakeSession()
        tagger._idx_to_tag = {
            0: "blue_eyes",
            1: "weak_general",
            2: "hatsune_miku",
            3: "vocaloid",
            4: "explicit",
            5: "best quality",
        }
        tagger._tag_to_category = {
            "blue_eyes": "general",
            "weak_general": "general",
            "hatsune_miku": "character",
            "vocaloid": "copyright",
            "explicit": "rating",
            "best quality": "quality",
        }

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.png"
            Image.new("RGB", (32, 48), "white").save(path)
            result = tagger.tag_image(path, AutoTagOptions(generalThreshold=0.35, characterThreshold=0.45))

        self.assertIn("blue_eyes", result.tags)
        # 0.55 floor overrides the lower app-wide general threshold.
        self.assertNotIn("weak_general", result.tags)
        self.assertEqual(result.character_tags, ["hatsune_miku"])
        self.assertEqual(result.copyright_tags, ["vocaloid"])
        self.assertNotIn("best_quality", result.tags)
        self.assertEqual(result.safety, "unsafe")
        self.assertEqual(result.evidence["kind"], "cl")

    @needs_numpy
    def test_haruka_tagger_splits_categories_and_reads_rating(self):
        import json
        import tempfile
        from PIL import Image
        import numpy as np
        from app.ai.auto_tagger import AutoTagOptions
        from app.ai.auto_tagger.taggers.haruka_tagger import HarukaTagger, _read_haruka_metadata
        from app.ai.auto_tagger.taggers.onnx_inputs import _TagVocabulary

        class FakeSession:
            def run(self, _outputs, feed):
                (arr,) = feed.values()
                self.shape = arr.shape
                # sigmoid: 0.88, 0.40, 0.98, 0.98, 0.30, 0.98, 0.98, 0.05
                return [np.asarray([[2.0, -0.4, 4.0, 4.0, -0.85, 4.0, 4.0, -3.0]], dtype=np.float32)]

        metadata = {
            "total_tags": 8,
            "img_size": 448,
            "idx_to_tag": {str(i): name for i, name in enumerate([
                "blue_eyes", "weak_general", "nami_(one_piece)", "one_piece", "some_artist",
                "era_2023_2025", "rating_e", "rating_g",
            ])},
            "tag_to_category": {
                "nami_(one_piece)": "character", "one_piece": "copyright", "some_artist": "artist",
                "era_2023_2025": "year", "rating_e": "rating", "rating_g": "rating",
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            meta_path = Path(tmp) / "haruka-tagger_metadata.json"
            meta_path.write_text(json.dumps(metadata), encoding="utf-8")
            names, categories, size = _read_haruka_metadata(meta_path)
            # Tags missing from the category map count as general.
            self.assertEqual(categories[0], "general")
            self.assertEqual(size, 448)

            tagger = HarukaTagger()
            tagger._loaded = True
            tagger._session = FakeSession()
            tagger._names, tagger._categories = names, categories
            tagger._vocab = _TagVocabulary(names, categories)
            path = Path(tmp) / "sample.png"
            Image.new("RGB", (32, 48), "white").save(path)
            result = tagger.tag_image(path, AutoTagOptions(generalThreshold=0.5, characterThreshold=0.45))

        self.assertEqual(tagger._session.shape, (1, 3, 448, 448))
        self.assertEqual(result.tags, ["blue_eyes"])
        self.assertEqual(result.character_tags, ["nami_one_piece"])
        self.assertEqual(result.display_names["nami_one_piece"], "nami (one piece)")
        self.assertEqual(result.copyright_tags, ["one_piece"])
        # Artists use the card's 0.25 threshold, below the character one.
        self.assertEqual(result.categories["some_artist"], "artist")
        self.assertNotIn("era_2023_2025", result.categories)
        self.assertEqual(set(result.rating), {"explicit", "general"})
        self.assertEqual(result.safety, "unsafe")
        self.assertEqual(result.evidence["kind"], "haruka")

    @needs_numpy
    def test_haruka_lite_rewrites_its_download_once_and_tags_with_it(self):
        import gzip
        import struct
        from types import SimpleNamespace
        from PIL import Image
        import numpy as np
        from app.ai.auto_tagger import AutoTagOptions, MODEL_REGISTRY
        from app.ai.auto_tagger.taggers.haruka_lite import HarukaLiteTagger

        tags = ["blue_eyes", "weak_general", "nami_(one_piece)", "one_piece", "some_artist", "era_2023_2025", "rating_e", "rating_g"]
        kinds = ["general", "general", "character", "copyright", "artist", "year", "rating", "rating"]
        # One matrix of 8 x 32 whole numbers, a step per row. 300 does not fit 8 bits.
        codes = np.arange(-128, 128).reshape(8, 32)
        codes[2, 5] = 300
        steps = np.linspace(0.5, 1.5, 8).astype(np.float16)
        zigzag = np.where(codes < 0, -2 * codes - 1, 2 * codes)
        tensors = {
            "head.bias": ("F16", np.zeros(8, dtype=np.float16).tobytes()),
            "head.weight.step": ("F16", steps.tobytes()),
            "head.weight.plane0": ("U8", gzip.compress((zigzag & 255).astype(np.uint8).tobytes())),
            "head.weight.plane1": ("U8", gzip.compress((zigzag >> 8).astype(np.uint8).tobytes())),
        }
        header, body = {}, b""
        for name, (dtype, data) in tensors.items():
            header[name] = {"dtype": dtype, "shape": [len(data)], "data_offsets": [len(body), len(body) + len(data)]}
            body += data
        head = json.dumps(header).encode()

        opened, pictures, available = [], [], ["CPUExecutionProvider"]

        class Session:
            def __init__(self, path, providers):
                opened.append(Path(path))

            def get_providers(self):
                return list(available)

            def run(self, _outputs, feed, _options):
                (picture,) = feed.values()
                pictures.append(picture)
                return [np.asarray([[2.0, -0.7, 4.0, 4.0, -0.85, 4.0, 4.0, -3.0]], dtype=np.float32)]

        ort = SimpleNamespace(
            __version__="1.23.0", InferenceSession=Session, get_available_providers=lambda: list(available),
            RunOptions=lambda: SimpleNamespace(add_run_config_entry=lambda *_entry: None),
        )
        meta = MODEL_REGISTRY["haruka_lite"]
        with tempfile.TemporaryDirectory() as tmp, \
             patch.dict(os.environ, {"NEKO_MODELS_DIR": tmp}), \
             patch("app.ai.auto_tagger.local_models.cache.find_spec", return_value=True), \
             patch.dict("sys.modules", {"onnxruntime": ort}):
            repo = Path(tmp) / "huggingface" / "hub" / f"models--{meta['repoId'].replace('/', '--')}"
            download = repo / "snapshots" / meta["revision"]
            download.mkdir(parents=True)
            (download / "model.safetensors").write_bytes(struct.pack("<Q", len(head)) + head + body)
            (download / "config.json").write_text(json.dumps({
                "quantization": {
                    "format": "foidfinder-haruka-rowstep1", "layers": {"head.weight": {"shape": [8, 32], "planes": 2}},
                },
                "tags": tags, "categories": kinds,
            }), encoding="utf-8")
            path = Path(tmp) / "sample.png"
            Image.new("RGB", (32, 48), "white").save(path)

            tagger = HarukaLiteTagger()
            result = tagger.tag_image(path, AutoTagOptions(generalThreshold=0.5, characterThreshold=0.45))
            (weights,) = opened[0].parent.glob("*.weights")
            written = weights.stat().st_mtime_ns
            tagger.unload()
            tagger.ensure_loaded()
            self.assertEqual((opened[1], weights.stat().st_mtime_ns), (opened[0], written))
            self.assertIn(repo, opened[0].parents)  # so deleting the model deletes it too

            # On a GPU the saved switch picks the precision, from the next picture on.
            available.insert(0, "CUDAExecutionProvider")
            tagger.unload()
            for full, graph in ((False, "haruka_lite_half.onnx"), (True, "haruka_lite.onnx")):
                with patch(
                    "app.ai.auto_tagger.taggers.haruka_lite.load_options",
                    return_value=AutoTagOptions(harukaLiteFullPrecision=full),
                ):
                    tagger.tag_image(path, AutoTagOptions())
                self.assertEqual(opened[-1].name, graph)

            # The matrix comes back from the 8-bit values and their scales: a slice per row, each on a page of its own.
            data = weights.read_bytes()
            for row in range(8):
                values = np.frombuffer(data, dtype=np.uint8, count=32, offset=4096 * (1 + 2 * row)).astype(np.float32) - 128
                scale = np.frombuffer(data, dtype=np.float32, count=1, offset=4096 * (2 + 2 * row))[0]
                np.testing.assert_allclose(values * scale, codes[row] * np.float32(steps[row]), atol=scale / 2 + 1e-4)

        self.assertEqual((pictures[0].shape, pictures[0].max()), ((1, 3, 448, 448), 255.0))
        self.assertEqual(result.tags, ["blue_eyes"])
        self.assertEqual(result.character_tags, ["nami_one_piece"])
        self.assertEqual(result.copyright_tags, ["one_piece"])
        self.assertEqual(result.categories["some_artist"], "artist")
        self.assertEqual(result.safety, "unsafe")
        self.assertEqual(result.evidence["kind"], "haruka_lite")

    def test_the_packaged_app_never_runs_itself_to_look_for_llama_cpp(self):
        import subprocess
        import sys
        from types import SimpleNamespace

        from app.ai import runtime_installer

        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(runtime_installer, "runtime_paths", SimpleNamespace(packaged=True, ai_venv_dir=Path(tmp))), \
             patch.object(runtime_installer, "_job", None), \
             patch.object(runtime_installer, "_run_llama_cpp_install"), \
             patch("subprocess.run", return_value=subprocess.CompletedProcess([], 1, stdout="")) as run:
            job = runtime_installer.start_llama_cpp_install()

        self.assertEqual(job["status"], "queued")
        self.assertNotIn(sys.executable, [call.args[0][0] for call in run.call_args_list])

    def test_cl_vocabulary_reader_handles_version_prefixed_keys(self):
        import tempfile
        from app.ai.auto_tagger.taggers.onnx_inputs import _read_cl_vocabulary

        payload = {
            "v2_01a/idx_to_tag": {"0": "blue_eyes", "1": "explicit", "2": "worst quality"},
            "v2_01a/tag_to_category": {
                "blue_eyes": "General",
                # Older exports file the rating/quality words under General.
                "explicit": "General",
                "worst quality": "General",
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model_vocabulary.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            idx_to_tag, tag_to_category = _read_cl_vocabulary(path)

        self.assertEqual(idx_to_tag[0], "blue_eyes")
        self.assertEqual(tag_to_category["blue_eyes"], "general")
        self.assertEqual(tag_to_category["explicit"], "rating")
        self.assertEqual(tag_to_category["worst quality"], "quality")

    @needs_numpy
    def test_pixai_keeps_character_threshold_conservative(self):
        import tempfile
        from PIL import Image
        import numpy as np
        from app.ai.auto_tagger import AutoTagOptions
        from app.ai.auto_tagger.taggers.onnx_taggers import PixAiTagger

        class FakeInput:
            name = "input"
            shape = [1, 448, 448, 3]

        class FakeSession:
            def get_inputs(self):
                return [FakeInput()]

            def run(self, *_args, **_kwargs):
                return [np.asarray([[0.90, 0.60, 0.86]], dtype=np.float32)]

        tagger = PixAiTagger()
        tagger._loaded = True
        tagger._session = FakeSession()
        tagger._tag_rows = [
            ("blue_eyes", "general"),
            ("false_character", "character"),
            ("likely_character", "character"),
        ]

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.png"
            Image.new("RGB", (32, 32), "white").save(path)
            result = tagger.tag_image(path, AutoTagOptions(generalThreshold=0.35, characterThreshold=0.45))

        self.assertIn("blue_eyes", result.tags)
        self.assertNotIn("false_character", result.character_tags)
        self.assertIn("likely_character", result.character_tags)

    def test_a_model_is_downloaded_once_its_weights_are_there_whole(self):
        from app.ai import auto_tagger

        shards = [f"model-0000{number}-of-00002.safetensors" for number in (1, 2)]
        index = json.dumps({"weight_map": {"a": shards[0], "b": shards[1], "c": shards[1]}})
        for model_id, repo, arriving in (
            ("whisper", "openai--whisper-small", [("config.json", "{}"), ("model.safetensors", "x")]),
            # As older downloads may have it.
            ("whisper", "openai--whisper-small", [("config.json", "{}"), ("pytorch_model.bin", "x")]),
            ("qwen", "Qwen--Qwen2.5-VL-7B-Instruct", [
                ("config.json", "{}"), ("model.safetensors.index.json", index), (shards[0], "x"), (shards[1], "x"),
            ]),
        ):
            with self.subTest(model_id, last=arriving[-1][0]), tempfile.TemporaryDirectory() as tmp, \
                 patch.dict(os.environ, {"NEKO_MODELS_DIR": tmp}), \
                 patch("app.ai.auto_tagger.local_models.cache.find_spec", return_value=True):
                snapshot = Path(tmp) / "huggingface" / "hub" / f"models--{repo}" / "snapshots" / "abc"
                snapshot.mkdir(parents=True)
                seen = []
                for name, text in arriving:
                    (snapshot / name).write_text(text, encoding="utf-8")
                    seen.append(auto_tagger.model_cache_status(model_id)["downloaded"])
                self.assertEqual(seen, [False] * (len(arriving) - 1) + [True])

    @needs_huggingface_hub
    def test_a_download_is_finished_when_the_last_file_is_there(self):
        import threading

        from app.ai import auto_tagger

        arrived, go_on = threading.Event(), threading.Event()
        self.addCleanup(go_on.set)
        self.addCleanup(setattr, auto_tagger.local_models.downloads, "_download_job", None)

        def job_after(model_id, files):
            """What a download that brings these files says before and after its end."""
            arrived.clear()
            go_on.clear()
            auto_tagger.local_models.downloads._download_job = None

            # As the hub does: for a commit it does not write which one "main" is.
            def fetch(repo_id, cache_dir, revision, **_options):
                self.assertRegex(revision, "^[0-9a-f]{40}$")
                folder = Path(cache_dir) / f"models--{repo_id.replace('/', '--')}" / "snapshots" / revision
                folder.mkdir(parents=True)
                for name in files:
                    (folder / name).write_text("{}", encoding="utf-8")
                arrived.set()
                go_on.wait(timeout=10)

            with patch("huggingface_hub.snapshot_download", fetch):
                auto_tagger.start_model_download([model_id])
                self.assertTrue(arrived.wait(timeout=10))
                during = auto_tagger.current_download_job()["status"]
                go_on.set()
                for _ in range(200):
                    job = auto_tagger.current_download_job()
                    if job["status"] in {"completed", "failed"}:
                        break
                    time.sleep(0.02)
            return during, job["status"], job["models"][model_id]["error"]

        for model_id, files, expected in (
            ("whisper", ["config.json", "model.safetensors"], ("running", "completed", None)),
            ("wd", ["model.onnx", "selected_tags.csv"], ("running", "completed", None)),
            # What the hub answers from the cache when it cannot reach huggingface.co.
            ("whisper", ["config.json"], ("running", "failed", "Some of the model's files did not arrive. Try the download again.")),
        ):
            with self.subTest(files), tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"NEKO_MODELS_DIR": tmp}):
                self.assertEqual(job_after(model_id, files), expected)

    @needs_huggingface_hub
    def test_a_download_brings_only_the_files_the_model_is_loaded_from(self):
        from app.ai import auto_tagger
        from huggingface_hub.utils import filter_repo_objects

        weights = ["flax_model.msgpack", "model.safetensors", "pytorch_model.bin", "tf_model.h5"]
        small = ["config.json", "merges.txt", "preprocessor_config.json", "tokenizer.json", "vocab.json"]
        self.addCleanup(setattr, auto_tagger.local_models.downloads, "_download_job", None)
        for model_id, offered, expected in (
            ("whisper", [*weights, *small], [*small, "model.safetensors"]),
            ("ocr", [*weights, *small], [*small, "model.safetensors"]),
            ("camie", ["camie-tagger-v2-metadata.json", "camie-tagger-v2.onnx", "camie-tagger-v2.safetensors", "game/game.py"],
             ["camie-tagger-v2-metadata.json", "camie-tagger-v2.onnx"]),
        ):
            arrived = []

            def fetch(repo_id, cache_dir, revision, allow_patterns=None, ignore_patterns=None, **_options):
                folder = Path(cache_dir) / f"models--{repo_id.replace('/', '--')}" / "snapshots" / revision
                for name in filter_repo_objects(offered, allow_patterns=allow_patterns, ignore_patterns=ignore_patterns):
                    (folder / name).parent.mkdir(parents=True, exist_ok=True)
                    (folder / name).write_text("{}", encoding="utf-8")
                    arrived.append(name)

            auto_tagger.local_models.downloads._download_job = None
            with self.subTest(model_id), tempfile.TemporaryDirectory() as tmp, \
                 patch.dict(os.environ, {"NEKO_MODELS_DIR": tmp}), patch("huggingface_hub.snapshot_download", fetch):
                auto_tagger.start_model_download([model_id])
                for _ in range(200):
                    job = auto_tagger.current_download_job()
                    if job["status"] in {"completed", "failed"}:
                        break
                    time.sleep(0.02)
                self.assertEqual((sorted(arrived), job["status"]), (sorted(expected), "completed"))

    @needs_huggingface_hub
    def test_download_progress_counts_the_files_when_the_hub_reports_no_bytes(self):
        from app.ai import auto_tagger

        meta = auto_tagger.MODEL_REGISTRY["haruka_lite"]
        seen = []

        def fetch(cache_dir, revision, **_kwargs):
            repo = Path(cache_dir) / f"models--{meta['repoId'].replace('/', '--')}"
            for path, size in (
                (repo / "snapshots" / "older" / "model.safetensors", 5000),
                (repo / "snapshots" / revision / "config.json", 300),
                (repo / "blobs" / "abc.incomplete", 700),
            ):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"x" * size)
            seen.append(auto_tagger.current_download_job()["models"]["haruka_lite"])
            (repo / "blobs" / "abc.incomplete").rename(repo / "snapshots" / revision / "model.safetensors")

        auto_tagger.local_models.downloads._download_job = None
        self.addCleanup(setattr, auto_tagger.local_models.downloads, "_download_job", None)
        with tempfile.TemporaryDirectory() as tmp, \
             patch.dict(os.environ, {"NEKO_MODELS_DIR": tmp}), patch("huggingface_hub.snapshot_download", fetch):
            auto_tagger.start_model_download(["haruka_lite"])
            for _ in range(200):
                job = auto_tagger.current_download_job()
                if job["status"] in {"completed", "failed"}:
                    break
                time.sleep(0.02)
        self.assertEqual((seen[0]["bytesDownloaded"], seen[0]["bytesTotal"]), (1000, meta["expectedTotalBytes"]))
        self.assertEqual((job["status"], job["models"]["haruka_lite"]["bytesDownloaded"]), ("completed", 1000))

    def test_a_model_from_another_revision_goes_on_working_while_the_pinned_one_arrives(self):
        from app.ai import auto_tagger

        for model_id in ("wd", "camie", "cl", "haruka", "haruka_lite", "whisper"):
            meta = auto_tagger.MODEL_REGISTRY[model_id]
            names = meta.get("requiredFiles") or meta["allowPatterns"]
            names = [*names, "model.safetensors"] if model_id == "whisper" else names
            with self.subTest(model_id), tempfile.TemporaryDirectory() as tmp, \
                 patch.dict(os.environ, {"NEKO_MODELS_DIR": tmp}), \
                 patch("app.ai.auto_tagger.local_models.cache.find_spec", return_value=True):
                cache = Path(tmp) / "huggingface" / "hub" / f"models--{meta['repoId'].replace('/', '--')}"
                (cache / "refs").mkdir(parents=True)
                (cache / "refs" / "main").write_text("older", encoding="utf-8")
                for revision, there in (("older", names), (meta["revision"], names[:1])):
                    for name in there:
                        path = cache / "snapshots" / revision / name
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_text("x", encoding="utf-8")
                status = auto_tagger.model_cache_status(model_id)
                self.assertTrue(status["downloaded"])
                self.assertEqual({Path(tmp).joinpath(row["path"]).relative_to(cache).parts[1] for row in status["files"].values() if row["path"]}, {"older"})

    def test_qwen_only_goes_on_a_gpu_with_room_for_it(self):
        from app.ai.auto_tagger.local_models.runtime import qwen_device_map

        for preference, cuda, free_gb, expected in (
            ("cpu", True, 24.0, "cpu"),
            ("auto", False, 0.0, "cpu"),
            ("auto", True, 24.0, {"": 0}),
            ("gpu", False, 0.0, "CPU-only torch"),
            ("auto", True, 2.0, "free VRAM"),
        ):
            with self.subTest(preference=preference, cuda=cuda, free_gb=free_gb), \
                 patch("app.ai.auto_tagger.local_models.runtime.torch_runtime_info", return_value={"cudaAvailable": cuda}), \
                 patch("app.ai.auto_tagger.local_models.runtime._qwen_gpu_memory_info", return_value={"freeGb": free_gb}):
                if expected in ("CPU-only torch", "free VRAM"):
                    with self.assertRaisesRegex(RuntimeError, expected):
                        qwen_device_map(preference)
                else:
                    self.assertEqual(qwen_device_map(preference), expected)

    def test_onnx_session_retries_cpu_when_gpu_provider_fails(self):
        from app.ai.auto_tagger.local_models.runtime import create_onnx_session

        class Session:
            def __init__(self, providers):
                self.providers = providers

        class Ort:
            calls = []

            @staticmethod
            def get_available_providers():
                return ["CUDAExecutionProvider", "CPUExecutionProvider"]

            @staticmethod
            def InferenceSession(path, providers):
                Ort.calls.append(providers)
                if providers[0] == "CUDAExecutionProvider":
                    raise RuntimeError("DLL initialization routine failed")
                return Session(providers)

        session = create_onnx_session(Ort, "model.onnx")

        self.assertEqual(session.providers, ["CPUExecutionProvider"])
        self.assertEqual(Ort.calls, [["CUDAExecutionProvider", "CPUExecutionProvider"], ["CPUExecutionProvider"]])

    def test_onnx_runtime_info_marks_import_failure_unavailable(self):
        from app.ai.auto_tagger.local_models.runtime import onnx_runtime_info

        with patch("app.ai.auto_tagger.local_models.runtime.find_spec", return_value=True), \
             patch.dict("sys.modules", {"onnxruntime": None}):
            info = onnx_runtime_info()

        self.assertFalse(info["available"])
        self.assertIn("error", info)

    def test_whisper_transcribe_uses_short_audio_window(self):
        from app.ai.auto_tagger import AutoTagOptions
        from app.ai.auto_tagger.taggers.media_taggers import whisper_tagger

        old_pipeline = whisper_tagger._pipeline
        old_loaded = whisper_tagger._loaded
        pipeline = Mock(return_value={"text": "[Music] singing about a vote campaign"})
        whisper_tagger._pipeline = pipeline
        whisper_tagger._loaded = True
        try:
            with patch("app.ai.auto_tagger.taggers.media_taggers._extract_audio", return_value=True) as extract_audio:
                result = whisper_tagger.transcribe_video(Path("sample.mp4"), AutoTagOptions(videoMaxDurationSeconds=900))
        finally:
            whisper_tagger._pipeline = old_pipeline
            whisper_tagger._loaded = old_loaded

        extract_audio.assert_called_once()
        self.assertEqual(extract_audio.call_args.args[2], 30)
        pipeline.assert_called_once_with(str(extract_audio.call_args.args[1]), return_timestamps=False)
        self.assertEqual(set(result.tags), {"has_speech", "political_audio", "music", "edit"})

    def test_qwen_is_given_the_frames_of_a_video_and_the_time_between_them(self):
        from PIL import Image
        from app.ai.auto_tagger import AutoTagOptions
        from app.ai.auto_tagger.taggers import media_io
        from app.ai.auto_tagger.taggers.media_taggers import QwenSemanticTagger

        def extract_frame(_source, dest, _timestamp):
            Image.new("RGB", (56, 56), "white").save(dest)
            return True

        # As with a torchvision that can no longer read a video file.
        def process_vision_info(messages, **_options):
            frames = messages[0]["content"][0]["video"]
            self.assertIsInstance(frames, list, "module 'torchvision.io' has no attribute 'read_video'")
            return None, [[Path(frame).read_bytes() for frame in frames]]

        tagger = QwenSemanticTagger()
        tagger._loaded, tagger._device_preference = True, "auto"
        answer = Mock(return_value='{"tags": ["dancing"], "safety": "safe"}')
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(media_io, "settings", Mock(cache_dir=Path(tmp))), \
             patch.object(media_io, "check_ffmpeg_available", return_value=True), \
             patch.object(media_io, "get_video_info", return_value={"duration": 10.0}), \
             patch.object(media_io, "_extract_frame", extract_frame), \
             patch.object(tagger, "_answer", answer), \
             patch.dict("sys.modules", {"qwen_vl_utils": Mock(process_vision_info=process_vision_info)}):
            result = tagger.analyze_video(Path("clip.mp4"), opts=AutoTagOptions(qwenVideoMaxFrames=8))
            self.assertEqual([path for path in Path(tmp).rglob("*") if path.is_file()], [])

        self.assertEqual(result.tags, ["dancing"])
        self.assertEqual(len(answer.call_args.args[2][0]), 8)
        self.assertEqual(answer.call_args.kwargs["fps"], 0.8)
        self.assertEqual(answer.call_args.kwargs["video_metadata"][0]["fps"], 0.8)

    def test_whisper_loads_from_the_downloaded_folder(self):
        from app.ai.auto_tagger.taggers.media_taggers import WhisperTagger

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "huggingface" / "hub" / "models--openai--whisper-small" / "snapshots" / "abc"
            folder.mkdir(parents=True)
            for name in ("config.json", "model.safetensors"):
                (folder / name).write_text("{}", encoding="utf-8")

            # Like the real pipeline(), which passes anything else on to the model.
            def pipeline(task, model=None, **model_options):
                self.assertEqual((Path(model), model_options), (folder, {}))
                return Mock(return_value={"text": "hello there"})

            tagger = WhisperTagger()
            with patch.dict(os.environ, {"NEKO_MODELS_DIR": tmp}), \
                 patch("app.ai.auto_tagger.local_models.cache.find_spec", return_value=True), \
                 patch("app.ai.auto_tagger.taggers.media_taggers.transformers_pipeline", return_value=pipeline):
                self.assertTrue(tagger.ensure_loaded())

    def test_loading_a_model_does_not_let_transformers_run_code_from_the_hub(self):
        from app.ai.auto_tagger.taggers.media_taggers import OcrTagger

        # transformers 5.25 and later: on unless this says no, whatever local_files_only is.
        def from_pretrained(*_args, **_options):
            self.assertEqual(os.environ.get("USE_HUB_KERNELS", "YES"), "NO", "would run code from huggingface.co")

        model = Mock(from_pretrained=from_pretrained)
        fake = Mock(TrOCRProcessor=model, VisionEncoderDecoderModel=model)
        with patch.dict("sys.modules", {"transformers": fake}), \
             patch("app.ai.auto_tagger.taggers.media_taggers.model_folder", return_value=Path("downloaded")):
            self.assertTrue(OcrTagger().ensure_loaded())

    def test_fatal_cuda_error_rebuilds_the_tagger_on_cpu(self):
        from app.ai import auto_tagger
        from app.ai.auto_tagger import AutoTagResult

        # What a poisoned CUDA context produces: the original cuDNN fault, then
        # cublasCreate failing for everything after it. A model's own error is not one.
        for message, recovers in (
            ("CUBLAS failure 1: the library was not initialized ; expr=cublasCreate(&cublas_handle_);", True),
            ("CUDNN_FE failure 11: CUDNN_BACKEND_API_FAILED ; GPU=0 ;", True),
            ("CUDA failure 999: unknown error", True),
            ("CL Tagger model files are not downloaded", False),
        ):
            with self.subTest(message=message), \
                 patch.object(auto_tagger.local_models.runtime, "_ONNX_CUDA_DISABLED", False), \
                 patch.object(auto_tagger.dispatch, "_ONNX_CPU_REBUILT", set()), \
                 patch.object(auto_tagger.taggers.tagger_for_model("cl"), "unload", Mock(return_value=False)):
                run = Mock(side_effect=[RuntimeError(message), AutoTagResult(enabled=True, tags=["1girl"])])
                result = auto_tagger.dispatch._run_optional("cl", run)
                self.assertEqual(auto_tagger.local_models.runtime._ONNX_CUDA_DISABLED, recovers)
                self.assertEqual(result.tags, ["1girl"] if recovers else [])
                self.assertEqual(result.error, None if recovers else message)

    def test_cpu_rebuild_is_attempted_once_per_model(self):
        from app.ai import auto_tagger

        calls = []

        def always_fatal():
            calls.append(1)
            raise RuntimeError("CUBLAS failure 1: the library was not initialized")

        with patch.object(auto_tagger.local_models.runtime, "_ONNX_CUDA_DISABLED", False),                 patch.object(auto_tagger.dispatch, "_ONNX_CPU_REBUILT", set()),                 patch.object(auto_tagger.taggers.tagger_for_model("cl"), "unload", Mock(return_value=False)):
            for _ in range(3):
                result = auto_tagger.dispatch._run_optional("cl", always_fatal)

        # Three images plus exactly one CPU rebuild, not one retry per image,
        # and a model that stays broken still reports the error.
        self.assertEqual(len(calls), 4)
        self.assertIsNotNone(result.error)


if __name__ == "__main__":
    unittest.main()
