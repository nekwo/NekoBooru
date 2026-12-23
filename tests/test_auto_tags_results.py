import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import auto_tag_support as support


class AutoTagResultTests(unittest.TestCase):
    """Tag results: video frame sampling, result merging and post-processing, safety, media fetching, booru lookups."""

    @classmethod
    def setUpClass(cls):
        support.add_backend_path()

    def test_video_frames_are_picked_across_the_clip_or_where_the_user_pinned_one(self):
        from app.ai.auto_tagger import AutoTagOptions
        from app.ai.auto_tagger.taggers.media_io import _fps_timestamps, frame_timestamps

        for duration, options, expected in (
            (6.0, {"videoMaxFrames": 1}, [3.0]),
            (90.0, {"videoMaxFrames": 2}, [30.0, 60.0]),
            (100.0, {"videoMaxFrames": 4}, [20.0, 40.0, 60.0, 80.0]),
            (30.0, {"videoMaxFrames": 4, "videoFrameTime": 7.25}, [7.25]),
            # Past the end clamps to the last usable frame rather than failing.
            (10.0, {"videoFrameTime": 99.0}, [9.95]),
        ):
            self.assertEqual(frame_timestamps(duration, AutoTagOptions(**options)), expected, options)
        self.assertEqual(_fps_timestamps(2.0, fps=2.0, max_frames=20), [0.25, 0.75, 1.25, 1.75])
        self.assertEqual(_fps_timestamps(10.0, fps=2.0, max_frames=3), [0.25, 0.75, 1.25])

    def _tag_with_two_models(self, path, lookup):
        from app.ai import auto_tagger
        from app.ai.auto_tagger import AutoTagOptions, AutoTagResult

        wd = AutoTagResult(
            tags=["1girl", "card_medium", "outline"], safety="unsafe", categories={"1girl": "general"}, model="wd", enabled=True
        )
        camie = AutoTagResult(
            character_tags=["miyu_blue_archive", "c.c."],
            copyright_tags=["blue_archive"],
            safety="safe",
            categories={"miyu_blue_archive": "character", "c.c.": "character", "blue_archive": "copyright"},
            display_names={"miyu_blue_archive": "miyu (blue archive)"},
            model="camie",
            enabled=True,
        )
        with patch("app.ai.auto_tagger.dispatch.runtime_available", return_value=True), \
             patch("app.ai.auto_tagger.dispatch.model_cache_status", return_value={"downloaded": True}), \
             patch.object(auto_tagger.taggers.onnx_taggers.wd_tagger, "tag_image", return_value=wd), \
             patch.object(auto_tagger.taggers.tagger_for_model("camie"), "tag_image", return_value=camie), \
             patch("app.ai.auto_tagger.dispatch.copyrights_for_characters", **lookup):
            return auto_tagger.tag_media(
                Path(path), AutoTagOptions(enabled=True, characterModelEnabled=True, booruLookupEnabled=True)
            )

    def test_wd_failing_keeps_what_the_other_models_found(self):
        from app.ai import auto_tagger

        with patch.object(auto_tagger.dispatch, "wd_tagger", name="wd", tag_image=Mock(side_effect=OSError("broken weights"))):
            result = self._tag_with_two_models("sample.jpg", {"return_value": {}})
        self.assertEqual(result.character_tags, ["miyu_blue_archive", "c.c."])
        self.assertIn("broken weights", [model["error"] for model in result.evidence["models"]])

    def test_tagging_merges_every_enabled_model_and_the_booru_series_lookup(self):
        found = {"miyu_blue_archive": "blue_archive", "c.c.": "code_geass"}
        result = self._tag_with_two_models("sample.jpg", {"return_value": found})

        # The default excluded tags (card_medium, outline) are gone and the media type is added.
        self.assertEqual(result.tags, ["1girl", "image"])
        self.assertEqual(result.character_tags, ["miyu_blue_archive", "c.c."])
        # The lookup only adds a series the models did not already find.
        self.assertEqual(result.copyright_tags, ["blue_archive", "code_geass"])
        self.assertEqual(result.categories["code_geass"], "copyright")
        self.assertEqual(result.categories["c.c."], "character")
        self.assertEqual(result.display_names["miyu_blue_archive"], "miyu (blue archive)")
        # One model says unsafe and the other safe: neither wins alone.
        self.assertEqual(result.safety, "sketchy")
        self.assertIsNone(result.error)

        # An unreachable booru leaves the models' own output.
        offline = self._tag_with_two_models("sample.gif", {"side_effect": RuntimeError("network down")})
        self.assertEqual(offline.tags, ["1girl", "gif"])
        self.assertEqual(offline.copyright_tags, ["blue_archive"])

    def test_safety_rating_flags_nudity_and_sex_and_needs_confidence_for_safe(self):
        from app.ai.auto_tagger import AutoTagOptions
        from app.ai.auto_tagger.sensitivity import safety_from_rating

        opts = AutoTagOptions(unsafeThreshold=0.70, sketchyThreshold=0.45)

        # Sex (explicit) and nudity (questionable) are both unsafe, together too.
        self.assertEqual(safety_from_rating({"explicit": 0.71}, opts), "unsafe")
        self.assertEqual(safety_from_rating({"questionable": 0.78}, opts), "unsafe")
        self.assertEqual(safety_from_rating({"explicit": 0.40, "questionable": 0.35, "general": 0.20}, opts), "unsafe")
        # Suggestive without nudity is sketchy.
        self.assertEqual(safety_from_rating({"sensitive": 0.70, "general": 0.30}, opts), "sketchy")
        # Safe needs the model to call it general, since safe also loosens a post.
        self.assertEqual(safety_from_rating({"general": 0.90, "sensitive": 0.08}, opts), "safe")
        # Camie on an ordinary picture: every rating scored on its own, general clearly strongest.
        ordinary = {"general": 0.98, "sensitive": 0.35, "questionable": 0.32, "explicit": 0.26}
        self.assertEqual(safety_from_rating(ordinary, opts), "safe")
        # Weak or split scores are no verdict, which leaves the post alone.
        self.assertIsNone(safety_from_rating({"questionable": 0.50}, opts))
        self.assertIsNone(safety_from_rating({"sensitive": 0.60}, opts))
        self.assertIsNone(safety_from_rating({"general": 0.45, "sensitive": 0.30, "questionable": 0.20}, opts))
        self.assertIsNone(safety_from_rating({}, opts))

    def test_several_verdicts_make_the_middle_one_but_never_safe_when_one_is_unsafe(self):
        from app.ai.auto_tagger.sensitivity import safety_from_frames, safety_from_models

        for verdicts, expected in (
            (["safe", "unsafe", "safe", None], "sketchy"),
            (["unsafe", "safe", "unsafe"], "unsafe"),
            (["unsafe"], "unsafe"),
            (["safe", "sketchy", "safe"], "safe"),
            (["safe", "sketchy", "sketchy"], "sketchy"),
            ([None], None),
        ):
            self.assertEqual(safety_from_models(verdicts), expected, verdicts)
        for verdicts, expected in (
            (["unsafe", "safe", "unsafe", "safe"], "unsafe"),
            (["safe", "unsafe", "safe", "safe"], "sketchy"),
            (["unsafe", None, None, None], "sketchy"),
            # One suggestive frame leaves the post's rating alone rather than calling the video safe.
            (["safe", "sketchy", "safe", "safe"], None),
        ):
            self.assertEqual(safety_from_frames(verdicts), expected, verdicts)

    def test_a_video_gets_what_the_models_say_of_its_frames(self):
        import tempfile

        from app.ai import auto_tagger
        from app.ai.auto_tagger import AutoTagOptions, AutoTagResult
        from app.ai.auto_tagger.taggers import media_io

        def extract_frame(_source, dest, timestamp):
            Path(dest).write_text(str(timestamp))
            return True

        def saying(first, others):
            """A model whose verdict on the first frame is another one than on the others."""
            def tag_image(path, _opts):
                verdict = first if float(Path(path).read_text()) < 25 else others
                return AutoTagResult(
                    tags=["1girl", "some_artist"], character_tags=["miku_x"], copyright_tags=["vocaloid"],
                    categories={"1girl": "general", "some_artist": "artist", "miku_x": "character", "vocaloid": "copyright"},
                    display_names={"miku_x": "miku (x)"}, safety=verdict, model="model", enabled=True,
                )
            return tag_image

        video = {"return_value": {"duration": 100.0}}  # frames at 20, 40, 60 and 80 seconds
        opts = AutoTagOptions(enabled=True, characterModelEnabled=True, clEnabled=True)
        for verdicts, expected in (
            ({"wd": "unsafe"}, "sketchy"), ({"camie": "unsafe"}, "sketchy"), ({}, "safe"), ({"camie": "sketchy"}, "safe"),
        ):
            with self.subTest(verdicts), tempfile.TemporaryDirectory() as tmp, \
                 patch.object(media_io, "settings", Mock(cache_dir=Path(tmp))), \
                 patch.object(media_io, "check_ffmpeg_available", return_value=True), \
                 patch.object(media_io, "get_video_info", **video), \
                 patch.object(media_io, "_extract_frame", extract_frame), \
                 patch("app.ai.auto_tagger.dispatch.check_ffmpeg_available", return_value=True), \
                 patch("app.ai.auto_tagger.dispatch.get_video_info", **video), \
                 patch("app.ai.auto_tagger.dispatch.runtime_available", return_value=True), \
                 patch("app.ai.auto_tagger.dispatch.model_cache_status", return_value={"downloaded": True}), \
                 patch.object(auto_tagger.taggers.onnx_taggers.wd_tagger, "tag_image", saying(verdicts.get("wd", "safe"), "safe")), \
                 patch.object(auto_tagger.taggers.tagger_for_model("camie"), "tag_image", saying(verdicts.get("camie", "safe"), "safe")), \
                 patch.object(auto_tagger.taggers.tagger_for_model("cl"), "tag_image", saying("safe", "safe")):
                result = auto_tagger.tag_media(Path("clip.mp4"), opts)
                self.assertEqual(result.safety, expected)
                # What the models know about a tag is not lost between the frames.
                self.assertEqual(result.copyright_tags, ["vocaloid"])
                self.assertEqual(result.display_names, {"miku_x": "miku (x)"})
                self.assertEqual((result.categories["some_artist"], result.categories["vocaloid"]), ("artist", "copyright"))

    def test_a_model_verdict_corrects_the_rating_in_both_directions(self):
        from app.ai.auto_tagger import AutoTagOptions, promote_safety

        opts = AutoTagOptions(applySafety=True)
        for current, verdict, expected in (
            # A mis-rated safe post is loosened, not only a mis-rated NSFW one tightened.
            ("unsafe", "safe", "safe"),
            ("unsafe", "sketchy", "sketchy"),
            ("safe", "unsafe", "unsafe"),
            # The words semantic models use.
            ("safe", "explicit", "unsafe"),
            ("safe", "nsfw", "unsafe"),
            ("safe", "nudity", "unsafe"),
            ("safe", "partial_nudity", "sketchy"),
            ("safe", "suggestive", "sketchy"),
            # No verdict keeps the rating.
            ("unsafe", None, "unsafe"),
        ):
            self.assertEqual(promote_safety(current, verdict, opts), expected, (current, verdict))
        self.assertEqual(promote_safety("unsafe", "safe", AutoTagOptions(applySafety=False)), "unsafe")

    def test_meaningful_ocr_text_filters_blank_or_junk_text(self):
        from app.ai.auto_tagger.taggers.semantic import _meaningful_ocr_text

        self.assertFalse(_meaningful_ocr_text(""))
        self.assertFalse(_meaningful_ocr_text(" . "))
        self.assertFalse(_meaningful_ocr_text("??"))
        self.assertFalse(_meaningful_ocr_text("TAX"))
        self.assertFalse(_meaningful_ocr_text("logo"))
        self.assertTrue(_meaningful_ocr_text("subtitle line"))
        self.assertTrue(_meaningful_ocr_text("hello world"))
        self.assertTrue(_meaningful_ocr_text("2026 election"))

    def test_qualified_display_name_keeps_only_the_parentheses(self):
        """Every tagger vocabulary is Danbooru-shaped, so one rule covers them all."""
        from app.core import normalize_tag, qualified_display_name

        # WD/PixAI/Camie write underscores; CL writes spaces. Same spelling.
        self.assertEqual(qualified_display_name("nami_(one_piece)"), "nami (one piece)")
        self.assertEqual(qualified_display_name("nami (one piece)"), "nami (one piece)")
        self.assertEqual(
            qualified_display_name("aris_(maid)_(blue_archive)"), "aris (maid) (blue archive)"
        )
        # Plain tags need nothing: "looking at viewer" is the UI's own fallback.
        self.assertIsNone(qualified_display_name("looking_at_viewer"))
        self.assertIsNone(qualified_display_name("1girl"))
        self.assertIsNone(qualified_display_name(""))
        # The display name must still normalize back to the stored key.
        self.assertEqual(normalize_tag(qualified_display_name("nami_(one_piece)")), "nami_one_piece")

    def test_downloaded_vocabularies_give_the_readable_spelling_of_each_tag(self):
        import json
        import tempfile

        from app.ai import vocabulary_names
        from app.ai.auto_tagger.registry import CL_VOCAB_FILE

        contents = {
            "wd": ("selected_tags.csv", "name,category\nryuujou_(kancolle),4\n1girl,0\n"),
            "pixai": ("tags.json", json.dumps({"tags": ["aris_(maid)_(blue_archive)"]})),
            "camie": (
                "camie-tagger-v2-metadata.json",
                json.dumps({"dataset_info": {"tag_mapping": {"idx_to_tag": {"0": "nami_(one_piece)"}}}}),
            ),
            # The same tag as WD's, written with a space: one spelling, not two.
            "cl": (CL_VOCAB_FILE, json.dumps({"idx_to_tag": {"0": "ryuujou (kancolle)", "1": "hat (object)"}})),
        }
        with tempfile.TemporaryDirectory() as tmp:
            cached = {}
            for model_id, (name, text) in contents.items():
                path = Path(tmp) / model_id / Path(name).name
                path.parent.mkdir()
                path.write_text(text, encoding="utf-8")
                cached[model_id] = {name: {"downloaded": True, "path": str(path)}}
            report = []
            with patch("app.ai.vocabularies.model_cache_status", lambda model_id: {"files": cached.get(model_id, {})}):
                names = vocabulary_names(report.append)

        self.assertEqual(names, {
            "ryuujou_kancolle": ["ryuujou (kancolle)"],
            "aris_maid_blue_archive": ["aris (maid) (blue archive)"],
            "nami_one_piece": ["nami (one piece)"],
            "hat_object": ["hat (object)"],
        })
        self.assertIn("  haruka: not downloaded, skipped", report)

    def test_a_character_with_one_safebooru_post_gets_its_series(self):
        import httpx

        from app.boorus import copyrights_for_characters

        def fake_get(url, params=None, **_kwargs):
            url = str(httpx.URL(url).copy_merge_params(params or {}))
            if "safebooru.org" not in url:
                return httpx.Response(404)
            if "s=post" in url:
                # One result comes as an object, not as a list of one.
                return httpx.Response(200, json={"post": {"tags": "1girl rare_heroine small_series"}})
            return httpx.Response(200, text=(
                '<tags type="array"><tag type="0" name="1girl"/><tag type="4" name="rare_heroine"/>'
                '<tag type="3" name="small_series"/></tags>'
            ))

        with patch("httpx.get", fake_get):
            self.assertEqual(copyrights_for_characters(["rare_heroine"]), {"rare_heroine": "small_series"})

    def test_a_series_lookup_that_failed_is_asked_again_once_the_site_is_back(self):
        import httpx

        from app.boorus import copyrights, copyrights_for_characters
        from app.boorus.outbound import clear_cooldowns

        asked = []

        def site(danbooru):
            def fake_get(url, params=None, **_kwargs):
                host = httpx.URL(url).host
                asked.append(host)
                if "danbooru" in host:
                    return danbooru()
                return httpx.Response(200, content=b"")
            return fake_get

        def down():
            raise httpx.ConnectError("no route")

        def series():
            return httpx.Response(200, json={
                "post_count": 50, "related_tags": [{"tag": {"name": "small_series"}, "frequency": 0.95}],
            })

        def reset():
            clear_cooldowns()
            copyrights._paused_until.clear()

        self.addCleanup(reset)
        for name, failure in (("a_hero_down", down), ("a_hero_busy", lambda: httpx.Response(429))):
            with self.subTest(name):
                asked.clear()
                with patch("httpx.get", site(failure)):
                    self.assertEqual(copyrights_for_characters([name, f"other_{name}"]), {})
                # One refusal is enough: no other spelling, and no other character.
                self.assertEqual(asked.count("danbooru.donmai.us"), 1)
                reset()
                with patch("httpx.get", site(series)):
                    self.assertEqual(copyrights_for_characters([name]), {name: "small_series"})

    def test_a_remote_worker_keeps_the_readable_tag_names_and_that_a_model_said_unsafe(self):
        import json

        import httpx

        from app.ai.auto_tagger import AutoTagOptions, AutoTagResult, result_to_json, tag_media

        names = {"miyu_blue_archive": "miyu (blue archive)"}
        answer = json.loads(result_to_json(AutoTagResult(character_tags=list(names), display_names=names, unsafe_seen=True, enabled=True)))
        opts = AutoTagOptions(enabled=True, remoteEnabled=True, remoteUrl="http://worker.test")
        # A worker from before the fields answers without them.
        older = {key: value for key, value in answer.items() if key not in ("displayNames", "unsafeSeen")}
        for body, expected in ((answer, names), (older, {})):
            with patch("httpx.post", return_value=httpx.Response(200, json=body)), \
                 patch("app.ai.auto_tagger.remote_worker.tagger_worker_token", return_value=None):
                result = tag_media(Path(__file__), opts)
            self.assertEqual((result.character_tags, result.display_names), (list(names), expected))
            self.assertEqual(result.unsafe_seen, body is answer)

        # Whose worker it is, and where, is not told with what went wrong.
        broken = {"return_value": httpx.Response(502, text="no answer from worker.test")}, {"side_effect": OSError("worker.test")}
        for answered, expected in zip(broken, ("worker_error_502", "worker_unreachable")):
            with patch("httpx.post", **answered):
                self.assertEqual(tag_media(Path(__file__), opts).error, expected)

    def test_a_file_for_the_worker_the_app_still_starts_waits_for_it(self):
        from threading import Timer

        import httpx

        from app.ai import wait_for_own_worker
        from app.ai.auto_tagger import AutoTagOptions, AutoTagResult, result_to_json, tag_media

        answers = []

        def post(*_args, **_kwargs):
            if not answers:
                raise httpx.ConnectError("refused")
            return httpx.Response(200, text=answers[0])

        over = wait_for_own_worker("http://127.0.0.1:8774")
        self.addCleanup(over)

        def started():
            answers.append(result_to_json(AutoTagResult(tags=["cat"], enabled=True)))
            over()

        Timer(0.2, started).start()
        opts = AutoTagOptions(enabled=True, remoteEnabled=True, remoteUrl="http://127.0.0.1:8774")
        with patch("httpx.post", post), patch("app.ai.auto_tagger.remote_worker.tagger_worker_token", return_value=None):
            result = tag_media(Path(__file__), opts)
        self.assertEqual((result.tags, result.error), (["cat"], None))

    def test_booru_lookup_prefers_the_stored_spelling_over_guessing(self):
        from app.boorus.copyrights import candidate_names

        # With the tagger's own spelling the upstream name is a plain
        # space-to-underscore swap, so it is tried first and no reconstruction
        # is needed.
        first = next(iter(candidate_names("miyu_blue_archive", "miyu (blue archive)")))
        self.assertEqual(first, "miyu_(blue_archive)")

        # Without it, the flattened name is tried before bracket guesses.
        guesses = list(candidate_names("miyu_blue_archive"))
        self.assertEqual(guesses[0], "miyu_blue_archive")
        self.assertIn("miyu_(blue_archive)", guesses)


if __name__ == "__main__":
    unittest.main()
