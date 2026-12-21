import unittest
from pathlib import Path
from unittest.mock import patch

import auto_tag_support as support


class AutoTagResultTests(unittest.TestCase):
    """Tag results: video frame sampling, result merging and post-processing, safety, media fetching, booru lookups."""

    @classmethod
    def setUpClass(cls):
        support.add_backend_path()

    def test_video_frames_are_picked_across_the_clip_or_where_the_user_pinned_one(self):
        from app.services.auto_tagger import AutoTagOptions, _fps_timestamps, _timestamps

        for duration, options, expected in (
            (6.0, {"videoMaxFrames": 1}, [3.0]),
            (90.0, {"videoMaxFrames": 2}, [30.0, 60.0]),
            (100.0, {"videoMaxFrames": 4}, [20.0, 40.0, 60.0, 80.0]),
            (30.0, {"videoMaxFrames": 4, "videoFrameTime": 7.25}, [7.25]),
            # Past the end clamps to the last usable frame rather than failing.
            (10.0, {"videoFrameTime": 99.0}, [9.95]),
        ):
            self.assertEqual(_timestamps(duration, AutoTagOptions(**options)), expected, options)
        self.assertEqual(_fps_timestamps(2.0, fps=2.0, max_frames=20), [0.25, 0.75, 1.25, 1.75])
        self.assertEqual(_fps_timestamps(10.0, fps=2.0, max_frames=3), [0.25, 0.75, 1.25])

    def _tag_with_two_models(self, path, lookup):
        from app.services import auto_tagger
        from app.services.auto_tagger import AutoTagOptions, AutoTagResult

        wd = AutoTagResult(
            tags=["1girl", "card_medium", "outline"], safety="safe", categories={"1girl": "general"}, model="wd", enabled=True
        )
        camie = AutoTagResult(
            character_tags=["miyu_blue_archive", "c.c."],
            copyright_tags=["blue_archive"],
            safety="unsafe",
            categories={"miyu_blue_archive": "character", "c.c.": "character", "blue_archive": "copyright"},
            display_names={"miyu_blue_archive": "miyu (blue archive)"},
            model="camie",
            enabled=True,
        )
        with patch("app.services.auto_tagger.dispatch.runtime_available", return_value=True), \
             patch("app.services.auto_tagger.dispatch.model_cache_status", return_value={"downloaded": True}), \
             patch.object(auto_tagger._wd_tagger, "tag_image", return_value=wd), \
             patch.object(auto_tagger._camie_tagger, "tag_image", return_value=camie), \
             patch("app.services.booru_lookup.copyrights_for_characters", **lookup):
            return auto_tagger.tag_media(
                Path(path), AutoTagOptions(enabled=True, characterModelEnabled=True, booruLookupEnabled=True)
            )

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
        self.assertEqual(result.safety, "unsafe")
        self.assertIsNone(result.error)

        # An unreachable booru leaves the models' own output.
        offline = self._tag_with_two_models("sample.gif", {"side_effect": RuntimeError("network down")})
        self.assertEqual(offline.tags, ["1girl", "gif"])
        self.assertEqual(offline.copyright_tags, ["blue_archive"])

    def test_safety_rating_flags_nudity_and_sex_and_needs_confidence_for_safe(self):
        from app.services.auto_tagger import AutoTagOptions, safety_from_rating

        opts = AutoTagOptions(unsafeThreshold=0.70, sketchyThreshold=0.45)

        # Sex (explicit) and nudity (questionable) are both unsafe, together too.
        self.assertEqual(safety_from_rating({"explicit": 0.71}, opts), "unsafe")
        self.assertEqual(safety_from_rating({"questionable": 0.78}, opts), "unsafe")
        self.assertEqual(safety_from_rating({"explicit": 0.40, "questionable": 0.35, "general": 0.20}, opts), "unsafe")
        # Suggestive without nudity is sketchy.
        self.assertEqual(safety_from_rating({"sensitive": 0.70, "general": 0.30}, opts), "sketchy")
        # Safe needs the model to call it general, since safe also loosens a post.
        self.assertEqual(safety_from_rating({"general": 0.90, "sensitive": 0.08}, opts), "safe")
        # Weak or split scores are no verdict, which leaves the post alone.
        self.assertIsNone(safety_from_rating({"questionable": 0.50}, opts))
        self.assertIsNone(safety_from_rating({"sensitive": 0.60}, opts))
        self.assertIsNone(safety_from_rating({"general": 0.45, "sensitive": 0.30, "questionable": 0.20}, opts))
        self.assertIsNone(safety_from_rating({}, opts))

    def test_a_model_verdict_corrects_the_rating_in_both_directions(self):
        from app.services.auto_tagger import AutoTagOptions, promote_safety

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
        from app.services.auto_tagger import _meaningful_ocr_text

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
        from app.services.auto_tagger import normalize_tag, qualified_display_name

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

    def test_tag_detail_falls_back_when_no_spelling_was_stored(self):
        from app.models import Tag, TagCategory
        from app.models.post import _tag_detail

        # A real (transient) instance: _tag_detail inspects the ORM state to
        # tell an unloaded relationship from an absent one.
        tag = Tag(name="miyu_blue_archive", usage_count=3)
        tag.category = TagCategory(name="character", color="#00c853")

        # Hand-typed and pre-existing tags have no stored spelling.
        detail = _tag_detail(tag)
        self.assertEqual(detail["displayName"], "miyu blue archive")
        self.assertEqual(detail["category"], "character")

        tag.display_name = "miyu (blue archive)"
        self.assertEqual(_tag_detail(tag)["displayName"], "miyu (blue archive)")

    def test_booru_lookup_prefers_the_stored_spelling_over_guessing(self):
        from app.services.booru_lookup import candidate_names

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
