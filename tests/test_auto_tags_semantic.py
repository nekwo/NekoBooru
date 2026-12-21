import json
import shutil
import tempfile
import unittest
from pathlib import Path

import auto_tag_support as support


class AutoTagSemanticTests(unittest.TestCase):
    """Semantic (Qwen) options, prompts and output parsing."""

    @classmethod
    def setUpClass(cls):
        support.add_backend_path()

    def test_qwen_gets_a_shrunk_copy_of_large_images_only(self):
        from PIL import Image
        from app.services import auto_tagger

        with tempfile.TemporaryDirectory() as tmp:
            large, small = Path(tmp) / "large.png", Path(tmp) / "small.png"
            Image.new("RGB", (1621, 2432), (120, 60, 30)).save(large)
            Image.new("RGB", (600, 900), (120, 60, 30)).save(small)

            self.assertEqual(auto_tagger._qwen_analysis_image(small, max_side=900), small)
            analysis = auto_tagger._qwen_analysis_image(large, max_side=900)
            self.addCleanup(shutil.rmtree, analysis.parent, ignore_errors=True)
            self.assertNotEqual(analysis, large)
            with Image.open(analysis) as img:
                self.assertEqual(img.size, (600, 900))

    def test_video_semantic_prompt_instructs_temporal_reasoning(self):
        from app.services.auto_tagger import _semantic_prompt_with_context, default_options

        prompt = _semantic_prompt_with_context(default_options(), {"mediaType": "video"})

        self.assertIn("temporal video sequence", prompt)
        self.assertIn("Do not describe the input as a grid", prompt)
        self.assertIn("Do not mention frame counts", prompt)
        self.assertIn("explain exactly what is lewd", prompt)
        self.assertIn("Do not rely only on suggestive pose", prompt)

    def test_gguf_model_gets_tag_hints_without_identities_and_its_answer_is_cleaned(self):
        from PIL import Image
        from app.services.auto_tagger import AutoTagOptions, QwenGgufSemanticTagger

        # A model stuck in a loop: a truncated, repeating tag list.
        looping = '{"tags": [' + ", ".join(['"cow_horn"', '"cow_tail"', '"animal_ears"', '"white_horn"'] * 16)
        sent = {}

        class FakeLlama:
            def create_chat_completion(self, **kwargs):
                sent.update(kwargs)
                return {"choices": [{"message": {"content": looping}}]}

        tagger = QwenGgufSemanticTagger("qwen_gguf_q4")
        tagger._llm, tagger._loaded, tagger._device_preference = FakeLlama(), True, "auto"
        hints = {"tags": ["cow_ears"], "characterTags": ["methode"], "copyrightTags": ["goddess_of_victory_nikke"]}
        with tempfile.TemporaryDirectory() as tmp:
            sheet = Path(tmp) / "frame-grid.jpg"
            Image.new("RGB", (64, 64), "white").save(sheet)
            result = tagger.analyze_image(
                sheet,
                context={"mediaType": "video", "qwenInputMode": "contact_sheet", "visualTagHints": hints},
                opts=AutoTagOptions(semanticPrompt="Describe the vaporwave edit."),
            )

        prompt = sent["messages"][0]["content"][0]["text"]
        self.assertIn("Describe the vaporwave edit.", prompt)
        self.assertIn("cow_ears", prompt)
        # Names would be repeated back as if the model had recognised them.
        self.assertNotIn("methode", prompt)
        self.assertNotIn("goddess_of_victory_nikke", prompt)

        self.assertEqual(result.tags[:4], ["cow_horn", "cow_tail", "animal_ears", "white_horn"])
        raw = json.loads(result.evidence["raw"])
        self.assertTrue(raw["compacted"])
        self.assertEqual(raw["tags"], result.tags)

    def test_semantic_generation_limits_allow_richer_rationale_and_tags(self):
        from app.services.auto_tagger import AutoTagOptions, QWEN_GGUF_MAX_TOKENS, QWEN_MAX_NEW_TOKENS, _semantic_tag_limit

        self.assertGreaterEqual(QWEN_MAX_NEW_TOKENS, 512)
        self.assertGreaterEqual(QWEN_GGUF_MAX_TOKENS, 512)
        self.assertEqual(_semantic_tag_limit(AutoTagOptions(maxTags=28)), 28)
        self.assertEqual(_semantic_tag_limit(AutoTagOptions(maxTags=80)), 60)

    def test_semantic_answers_are_parsed_into_tags_and_safety(self):
        from app.services.auto_tagger import _parse_semantic_json

        for name, raw, safety, present, absent in (
            (
                "no tags: taken from the rationale, whole words only",
                '{"tags":[],"safety":"safe","rationale":"A close-up selfie of a female in a pink bikini with strawberry '
                'patterns, taken indoors. There are no visible political, extremist, or contextual edit signals."}',
                "safe",
                {"woman", "bikini", "indoors", "patterned_clothing"},
                {"man", "political_edit"},
            ),
            (
                "pose and symbol tags are added from the rationale",
                '{"tags":["photo","bikini"],"safety":"sketchy","rationale":"A female lying on a bed while looking at the '
                'viewer. The red bikini has swastikas clearly visible on both pieces."}',
                "sketchy",
                {"photo", "bikini", "lying", "looking_at_viewer", "swastika", "national_socialism"},
                set(),
            ),
            (
                "a negated symbol is not a tag",
                '{"tags":["woman"],"safety":"safe","rationale":"There is no visible swastika, sonnenrad, or other '
                'extremist symbol."}',
                "safe",
                {"woman"},
                {"swastika", "sonnenrad", "national_socialism"},
            ),
            (
                "description and safety_classification spelling",
                '{"tags":["photo","lingerie"],"description":"A woman is sitting indoors in lingerie.",'
                '"safety_classification":"adult_erotic","confidence":"high"}',
                "unsafe",
                {"photo", "lingerie"},
                set(),
            ),
            (
                "frame metadata is not a tag",
                '{"tags":["video","three_frames","frame_1","t_2.51s","smiling"],"safety":"safe","rationale":"Smiling."}',
                "safe",
                {"video", "smiling"},
                {"three_frames", "frame_1", "t_2.51s"},
            ),
            (
                "truncated JSON keeps the tags it declared",
                '{"tags": ["anime", "one_subject", "red_bikini", "swastika", "high_angle"], "safety": "explicit", '
                '"rationale": "The bikini has swastikas visible on both pieces."',
                "unsafe",
                {"anime", "one_subject", "red_bikini", "swastika", "high_angle", "national_socialism"},
                set(),
            ),
        ):
            with self.subTest(name):
                parsed = _parse_semantic_json(raw)
                self.assertEqual(parsed["safety"], safety)
                self.assertLessEqual(present, set(parsed["tags"]))
                self.assertFalse(absent & set(parsed["tags"]))

    def test_semantic_answers_lose_identity_guesses_and_frame_layout_talk(self):
        from app.services.auto_tagger import _sanitize_qwen_semantic_payload

        identities = {"visualTagHints": {"characterTags": ["tifa_lockhart"], "copyrightTags": ["final_fantasy_vii"]}}
        for name, context, tags, rationale, clean_tags, present, absent in (
            (
                "names only the hints supplied",
                identities,
                ["black_hair", "tifa_lockhart", "final_fantasy_vii"],
                "The image consists of three frames showing a woman in lingerie. "
                "The character is identified as Tifa Lockhart from Final Fantasy VII, but this may be wrong.",
                ["black_hair"],
                ["lingerie"],
                ["three frames", "tifa"],
            ),
            (
                "contact sheet layout",
                {},
                ["video", "selfie", "frame_1", "t_2.51s", "grid", "photo_collage"],
                "The image is a series of 8 frames showing a woman smiling. "
                "The frames are arranged in a grid, indicating a video or slideshow format. "
                "The image is a grid of selfies featuring one subject indoors.",
                ["video", "selfie"],
                ["one subject"],
                ["8 frames", "arranged in a grid", "grid of", "slideshow"],
            ),
            (
                "frames of a video are the video",
                {"mediaType": "video"},
                ["video"],
                "A single woman is shown in a series of frames, posing indoors. "
                "The poses vary across the frames. The video frames show long black hair.",
                ["video"],
                ["shown in the video", "throughout the video", "the video shows"],
                ["series of frames", "across the frames", "video frames show"],
            ),
        ):
            with self.subTest(name):
                clean = _sanitize_qwen_semantic_payload({"tags": tags, "rationale": rationale}, context)
                self.assertEqual(clean["tags"], clean_tags)
                for phrase in present:
                    self.assertIn(phrase, clean["rationale"].lower())
                for phrase in absent:
                    self.assertNotIn(phrase, clean["rationale"].lower())


if __name__ == "__main__":
    unittest.main()
