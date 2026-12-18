import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))


class StoredNameTests(unittest.TestCase):
    def test_only_qualifier_parentheses_may_be_lost(self):
        from app.services.danbooru_alias_sync import stored_name

        self.assertEqual(stored_name("momoi_(blue_archive)"), "momoi_blue_archive")
        self.assertEqual(stored_name("see-through"), "see-through")
        self.assertEqual(stored_name("the_elder_scrolls_v:_skyrim"), "the_elder_scrolls_v:_skyrim")
        # Each of these normalizes onto a different, common tag.
        for unsafe in ("=_hair_ornament", ":)", ":<>", "girls'_frontline"):
            self.assertEqual(stored_name(unsafe), "", unsafe)


class PlanTests(unittest.TestCase):
    def plan(self, pairs, tags, aliases=None):
        from app.services.danbooru_alias_sync import plan_alias_sync

        return [(item.alias, item.target, item.action) for item in plan_alias_sync(pairs, tags, aliases or {})]

    def test_classifies_each_pair_by_what_exists_here(self):
        plan = self.plan(
            [
                ("drunken_goddess_reflux", "pukey_goddess_shot_trick"),
                ("old_only", "new_missing"),
                ("old_missing", "new_only"),
                ("neither_a", "neither_b"),
            ],
            {"drunken_goddess_reflux": 2, "pukey_goddess_shot_trick": 10, "old_only": 3, "new_only": 4},
        )
        self.assertEqual(
            plan,
            [
                ("drunken_goddess_reflux", "pukey_goddess_shot_trick", "merge"),
                ("old_only", "new_missing", "rename"),
                ("old_missing", "new_only", "alias"),
            ],
        )

    def test_a_second_old_name_merges_into_the_first_rename(self):
        plan = self.plan([("first_old", "brand_new"), ("second_old", "brand_new")], {"first_old": 5, "second_old": 2})
        self.assertEqual(
            sorted(plan),
            [("first_old", "brand_new", "rename"), ("second_old", "brand_new", "merge")],
        )

    def test_the_users_own_alias_wins(self):
        plan = self.plan(
            [("my_alias", "danbooru_target"), ("old_name", "my_alias")],
            {"my_target": 3, "danbooru_target": 1, "old_name": 1},
            {"my_alias": "my_target"},
        )
        # my_alias stays the user's; a pair onto it follows it to my_target.
        self.assertEqual(plan, [("old_name", "my_alias", "merge")])


class FetchTests(unittest.TestCase):
    def test_pages_backwards_by_id_until_a_short_page(self):
        import httpx
        from app.services import danbooru_alias_sync

        pages = {
            None: [{"id": 3000 - i, "antecedent_name": f"a{i}", "consequent_name": f"c{i}"} for i in range(1000)],
            "b2001": [{"id": 5, "antecedent_name": "last_old", "consequent_name": "last_new"}],
        }
        asked = []

        class Client:
            async def get(self, url, params=None):
                asked.append(params.get("page"))
                request = httpx.Request("GET", url)
                return httpx.Response(200, json=pages[params.get("page")], request=request)

        with patch.object(danbooru_alias_sync, "PAGE_SIZE", 1000):
            pairs = asyncio.run(danbooru_alias_sync.fetch_danbooru_aliases(Client()))
        self.assertEqual(asked, [None, "b2001"])
        self.assertEqual(len(pairs), 1001)
        self.assertEqual(pairs[-1], ("last_old", "last_new"))


class AliasSyncApiTests(unittest.TestCase):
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

        from fastapi.testclient import TestClient
        from app.main import app
        from app.database import reset_engine_for_tests

        reset_engine_for_tests()
        cls.client = TestClient(app)
        cls.client.__enter__()
        boot = cls.client.post(
            "/api/auth/bootstrap-admin", json={"username": "test-admin", "password": "test-admin-password"}
        )
        assert boot.status_code == 200, boot.text
        cls._image_counter = 0

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        from app.database import engine

        asyncio.run(engine.dispose())
        for key, value in cls._previous_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        cls.tmp.cleanup()

    def _post(self, tags):
        from PIL import Image

        type(self)._image_counter += 1
        count = self._image_counter
        image_path = Path(self.tmp.name) / f"sync-{count}.png"
        Image.new("RGB", (16, 16), (count * 37 % 256, count * 91 % 256, count * 13 % 256)).save(image_path)
        with image_path.open("rb") as fh:
            upload = self.client.post("/api/uploads", files={"content": (image_path.name, fh, "image/png")})
        self.assertEqual(upload.status_code, 200, upload.text)
        created = self.client.post(
            "/api/posts", json={"contentToken": upload.json()["token"], "tags": tags, "autoTag": False}
        )
        self.assertEqual(created.status_code, 200, created.text)
        return created.json()

    def _tag(self, name):
        found = self.client.get("/api/tags", params={"q": name, "limit": 50}).json()["results"]
        return next((tag for tag in found if tag["name"] == name), None)

    def _search(self, query):
        response = self.client.get("/api/posts", params={"q": query})
        self.assertEqual(response.status_code, 200, response.text)
        return {post["id"] for post in response.json()["results"]}

    def test_preview_changes_nothing_and_apply_does_what_it_showed(self):
        old_post = self._post(["drunken_goddess_reflux"])
        new_post = self._post(["pukey_goddess_shot_trick"])
        renamed_post = self._post(["sync_old_series_(game)"])
        target_post = self._post(["sync_kept_name"])
        pairs = [
            ("drunken_goddess_reflux", "pukey_goddess_shot_trick"),
            ("sync_old_series_(game)", "sync_new_series_(game)"),
            ("sync_former_name", "sync_kept_name"),
            ("=_drunken_goddess_reflux", "should_never_apply"),
            ("not_here_a", "not_here_b"),
        ]

        fetch = AsyncMock(return_value=pairs)
        with patch("app.services.danbooru_alias_sync.fetch_danbooru_aliases", fetch):
            preview = self.client.post("/api/tag-aliases/danbooru-sync/preview")
        self.assertEqual(preview.status_code, 200, preview.text)
        body = preview.json()
        self.assertEqual(body["fetched"], len(pairs))
        self.assertEqual(body["counts"], {"merge": 1, "rename": 1, "alias": 1})
        merge = next(item for item in body["items"] if item["action"] == "merge")
        self.assertEqual((merge["posts"], merge["targetPosts"]), (1, 1))
        # Nothing has moved yet.
        self.assertIsNotNone(self._tag("drunken_goddess_reflux"))
        self.assertEqual(self._search("sync_former_name"), set())

        kept = [{"alias": item["alias"], "target": item["target"]} for item in body["items"]]
        applied = self.client.post("/api/tag-aliases/danbooru-sync/apply", json={"pairs": kept})
        self.assertEqual(applied.status_code, 200, applied.text)
        summary = applied.json()
        self.assertEqual(
            {key: summary[key] for key in ("merged", "renamed", "aliased", "movedPosts")},
            {"merged": 1, "renamed": 1, "aliased": 1, "movedPosts": 1},
        )
        self.assertEqual(summary["failed"], [])

        self.assertIsNone(self._tag("drunken_goddess_reflux"))
        self.assertEqual(self._tag("pukey_goddess_shot_trick")["usageCount"], 2)
        # Old names keep finding the posts, as they do on Danbooru.
        self.assertEqual(self._search("drunken_goddess_reflux"), {old_post["id"], new_post["id"]})
        self.assertIsNotNone(self._tag("sync_new_series_game"))
        self.assertEqual(self._search("sync_old_series_game"), {renamed_post["id"]})
        self.assertEqual(self._search("sync_former_name"), {target_post["id"]})
        self.assertIsNone(self._tag("should_never_apply"))

        # A second run finds nothing left to do.
        with patch("app.services.danbooru_alias_sync.fetch_danbooru_aliases", fetch):
            again = self.client.post("/api/tag-aliases/danbooru-sync/preview").json()
        self.assertEqual(again["counts"], {"merge": 0, "rename": 0, "alias": 0})

    def test_unchecked_pairs_are_left_alone(self):
        self._post(["sync_skip_old"])
        self._post(["sync_skip_new"])
        applied = self.client.post("/api/tag-aliases/danbooru-sync/apply", json={"pairs": []})
        self.assertEqual(applied.status_code, 200, applied.text)
        self.assertIsNotNone(self._tag("sync_skip_old"))

    def test_danbooru_failure_is_reported(self):
        import httpx

        failing = AsyncMock(side_effect=httpx.ConnectError("offline"))
        with patch("app.services.danbooru_alias_sync.fetch_danbooru_aliases", failing):
            response = self.client.post("/api/tag-aliases/danbooru-sync/preview")
        self.assertEqual(response.status_code, 502, response.text)
        self.assertIn("Danbooru", response.json()["detail"])


if __name__ == "__main__":
    unittest.main()
