import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import auto_tag_support as support


class AutoTagUploadApiTests(support.AutoTagApiTestCase):
    """Upload and post-creation endpoints with auto-tagging around them: previews, tag metadata, duplicates, bulk edits."""

    def test_jfif_upload_is_normalized_to_jpg(self):
        from PIL import Image
        from app.media import get_upload_path, remove_upload_token

        image_path = Path(self.tmp.name) / f"sample-{time.time_ns()}.jfif"
        Image.new("RGB", (32, 32), (120, 80, 200)).save(image_path, format="JPEG")

        with image_path.open("rb") as fh:
            upload = self.client.post(
                "/api/uploads",
                files={"content": (image_path.name, fh, "image/jpeg")},
            )

        self.assertEqual(upload.status_code, 200, upload.text)
        token = upload.json()["token"]
        temp_path = get_upload_path(token)
        try:
            self.assertIsNotNone(temp_path)
            self.assertEqual(temp_path.suffix, ".jpg")
            self.assertTrue(temp_path.exists())
        finally:
            if temp_path:
                temp_path.unlink(missing_ok=True)
            remove_upload_token(token)

    def test_disabled_preview_preserves_tags_without_provenance(self):
        self._disable_auto_tags()
        # Flat test images all share one perceptual hash, so this neighbour is
        # a "similar post" whose tags must not leak in while tagging is off.
        self._upload_image_post(tags=["neighbour_tag"])
        post = self._upload_image_post(tags=["manual_tag"])

        preview = self.client.post(f"/api/posts/{post['id']}/auto-tags/preview")

        self.assertEqual(preview.status_code, 200, preview.text)
        body = preview.json()
        self.assertEqual(body["suggestedTags"], ["manual_tag"])
        self.assertEqual(body["suggestedSafety"], "safe")
        self.assertEqual(body["error"], "disabled")
        self.assertNotIn("auto_tagged", body["categories"])

    def test_create_post_honours_client_supplied_tag_metadata(self):
        """The extension imports a booru post's own artist/character split."""
        self._disable_auto_tags()
        token = self._upload_image_token()
        created = self.client.post(
            "/api/posts",
            json={
                "contentToken": token,
                "tags": ["1girl", "code_geass", "c.c.", "miyu_(blue_archive)"],
                "safety": "safe",
                "autoTag": False,
                "tagCategories": {
                    "code_geass": "copyright",
                    "c.c.": "character",
                    "miyu_(blue_archive)": "character",
                },
                # The qualifier spelling survives the name flattening.
                "tagDisplayNames": {"miyu_(blue_archive)": "miyu (blue archive)"},
            },
        )
        self.assertEqual(created.status_code, 200, created.text)

        detail = self.client.get(f"/api/posts/{created.json()['id']}")
        self.assertEqual(detail.status_code, 200, detail.text)
        by_name = {row["name"]: row for row in detail.json()["tagDetails"]}
        self.assertEqual(by_name["code_geass"]["category"], "copyright")
        self.assertEqual(by_name["c.c."]["category"], "character")
        self.assertEqual(by_name["miyu_blue_archive"]["category"], "character")
        self.assertEqual(by_name["miyu_blue_archive"]["displayName"], "miyu (blue archive)")
        # Anything the client said nothing about keeps the old default.
        self.assertEqual(by_name["1girl"]["category"], "general")

    def test_other_requests_are_answered_while_a_post_is_created(self):
        self._enable_auto_tags()
        for slow_step, result in (
            ("app.library.stored_files.create_thumbnail", True),
            ("app.ai.post_tagging.tag_media", self._fake_result()),
        ):
            with self.subTest(slow_step):
                token = self._upload_image_token()
                started, release = threading.Event(), threading.Event()

                def slow(*_args):
                    started.set()
                    release.wait(10)
                    return result

                with patch("app.ai.post_tagging.tag_media", return_value=self._fake_result()), \
                        patch(slow_step, side_effect=slow), ThreadPoolExecutor(2) as pool:
                    creating = pool.submit(self.client.post, "/api/posts", json={"contentToken": token, "autoTag": True})
                    try:
                        self.assertTrue(started.wait(5))
                        self.assertEqual(pool.submit(self.client.get, "/api/posts").result(timeout=3).status_code, 200)
                    finally:
                        release.set()
                    created = creating.result(timeout=10)
                self.assertEqual(created.status_code, 200, created.text)
                self.assertIn("hatsune_miku", created.json()["tags"])

    def test_pending_upload_is_served_for_preview(self):
        """The popup can only preview yt-dlp media by asking the server for it."""
        from app.media import remove_upload_token

        token = self._upload_image_token()
        try:
            response = self.client.get(f"/api/uploads/{token}/content")
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.headers["content-type"], "image/png")
            self.assertTrue(response.content)

            # Scrubbing a video needs range requests to work.
            ranged = self.client.get(f"/api/uploads/{token}/content", headers={"Range": "bytes=0-9"})
            self.assertEqual(ranged.status_code, 206, ranged.text)
            self.assertEqual(len(ranged.content), 10)
        finally:
            remove_upload_token(token)

    def test_unknown_upload_token_has_no_content(self):
        response = self.client.get("/api/uploads/not-a-token/content")
        self.assertEqual(response.status_code, 404, response.text)

    def test_hand_typed_social_handle_is_a_user_tag(self):
        self._disable_auto_tags()
        post = self._upload_image_post(tags=["instagram_user_rrruri_cos", "power_user_badge"])

        detail = self.client.get(f"/api/posts/{post['id']}")
        by_name = {row["name"]: row for row in detail.json()["tagDetails"]}
        self.assertEqual(by_name["instagram_user_rrruri_cos"]["category"], "user")
        self.assertEqual(by_name["power_user_badge"]["category"], "general")
        self.assertIn("user", [row["name"] for row in self.client.get("/api/tag-categories").json()])
        # No stored spelling, so it falls back to the underscore-free name.
        self.assertEqual(by_name["power_user_badge"]["displayName"], "power user badge")

    def test_hand_typed_qualifier_tag_keeps_its_booru_spelling(self):
        """Typing evie_(stellar_blade) should read back with the parentheses."""
        self._disable_auto_tags()
        post = self._upload_image_post(tags=["evie_(stellar_blade)"])

        detail = self.client.get(f"/api/posts/{post['id']}")
        by_name = {row["name"]: row for row in detail.json()["tagDetails"]}
        self.assertIn("evie_stellar_blade", by_name)
        self.assertEqual(by_name["evie_stellar_blade"]["displayName"], "evie (stellar blade)")

        # Either spelling finds it, since both normalize to the stored name.
        for query in ("evie_(stellar_blade)", "evie_stellar_blade"):
            found = self.client.get("/api/posts", params={"q": query})
            self.assertEqual(found.status_code, 200, found.text)
            self.assertIn(post["id"], [row["id"] for row in found.json()["results"]], query)

    def test_duplicate_post_response_includes_existing_post_link_data(self):
        from PIL import Image

        stamp = time.time_ns()
        image_path = Path(self.tmp.name) / f"duplicate-{stamp}.png"
        color = (stamp % 255, (stamp // 255) % 255, (stamp // 65025) % 255)
        Image.new("RGB", (32, 32), color).save(image_path)

        first_token = self._upload_specific_image_token(image_path)
        created = self.client.post(
            "/api/posts",
            json={"contentToken": first_token, "tags": [], "safety": "safe", "autoTag": False},
        )
        self.assertEqual(created.status_code, 200, created.text)
        post = created.json()

        second_token = self._upload_specific_image_token(image_path)
        duplicate = self.client.post(
            "/api/posts",
            json={"contentToken": second_token, "tags": [], "safety": "safe", "autoTag": False},
        )

        self.assertEqual(duplicate.status_code, 409, duplicate.text)
        detail = duplicate.json()["detail"]
        self.assertEqual(detail["code"], "duplicate_post")
        self.assertEqual(detail["postId"], post["id"])
        self.assertEqual(detail["postUrl"], f"/post/{post['id']}")
        self.assertEqual(detail["post"]["id"], post["id"])

    def test_duplicate_soft_deleted_post_does_not_leak_integrity_error(self):
        from PIL import Image

        stamp = time.time_ns()
        image_path = Path(self.tmp.name) / f"deleted-duplicate-{stamp}.png"
        color = (stamp % 255, (stamp // 255) % 255, (stamp // 65025) % 255)
        Image.new("RGB", (32, 32), color).save(image_path)

        first_token = self._upload_specific_image_token(image_path)
        created = self.client.post(
            "/api/posts",
            json={"contentToken": first_token, "tags": [], "safety": "safe", "autoTag": False},
        )
        self.assertEqual(created.status_code, 200, created.text)
        post = created.json()

        deleted = self.client.delete(f"/api/posts/{post['id']}")
        self.assertEqual(deleted.status_code, 200, deleted.text)

        second_token = self._upload_specific_image_token(image_path)
        duplicate = self.client.post(
            "/api/posts",
            json={"contentToken": second_token, "tags": [], "safety": "safe", "autoTag": False},
        )

        self.assertEqual(duplicate.status_code, 409, duplicate.text)
        detail = duplicate.json()["detail"]
        self.assertEqual(detail["code"], "duplicate_post")
        self.assertEqual(detail["postId"], post["id"])
        self.assertTrue(detail["deleted"])
        self.assertNotIn("sqlite", duplicate.text.lower())

        restored = self.client.post(f"/api/posts/{post['id']}/restore")
        self.assertEqual(restored.status_code, 200, restored.text)
        self.assertIsNone(restored.json()["deletedAt"])

        visible = self.client.get(f"/api/posts/{post['id']}")
        self.assertEqual(visible.status_code, 200, visible.text)

    def test_bulk_update_can_clear_tags_and_set_safety(self):
        first = self._upload_image_post(tags=["old_tag", "shared"], safety="safe")
        second = self._upload_image_post(tags=["another_tag", "shared"], safety="safe")

        response = self.client.post(
            "/api/posts/bulk-update",
            json={
                "postIds": [first["id"], second["id"]],
                "tagMode": "clear",
                "tags": [],
                "safety": "unsafe",
            },
        )

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["updated"], 2)
        first_after = self.client.get(f"/api/posts/{first['id']}").json()
        second_after = self.client.get(f"/api/posts/{second['id']}").json()
        self.assertEqual(first_after["tags"], [])
        self.assertEqual(second_after["tags"], [])
        self.assertEqual(first_after["safety"], "unsafe")
        self.assertEqual(second_after["safety"], "unsafe")

    def test_per_post_apply_adds_tags_categories_and_promotes_unsafe(self):
        self._enable_auto_tags()
        post = self._upload_image_post(tags=["manual_tag"], safety="safe")

        with patch("app.ai.post_tagging.tag_media", return_value=self._fake_result()):
            applied = self.client.post(f"/api/posts/{post['id']}/auto-tags/apply", json={})

        self.assertEqual(applied.status_code, 200, applied.text)
        body = applied.json()
        self.assertEqual(body["safety"], "unsafe")
        self.assertIn("manual_tag", body["tags"])
        self.assertIn("red_eyes", body["tags"])
        self.assertIn("hatsune_miku", body["tags"])
        self.assertIn("auto_tagged", body["tags"])

        tag = self.client.get("/api/tags/hatsune_miku")
        self.assertEqual(tag.status_code, 200, tag.text)
        self.assertEqual(tag.json()["category"], "character")

    def test_an_upload_rated_unsafe_stays_so_when_only_some_models_disagree(self):
        self._enable_auto_tags()
        result = self._fake_result()
        for unsafe_seen, expected in ((True, "unsafe"), (False, "sketchy")):
            result.safety, result.unsafe_seen = "sketchy", unsafe_seen
            token = self._upload_image_token()
            with patch("app.ai.post_tagging.tag_media", return_value=result):
                preview = self.client.post(f"/api/uploads/{token}/auto-tags/preview", json={"safety": "unsafe"}).json()
                post = self.client.post("/api/posts", json={"contentToken": token, "safety": "unsafe", "autoTag": True}).json()
            self.assertEqual((preview["suggestedSafety"], post["safety"]), (expected, expected))

    def test_a_reviewed_suggestion_can_say_what_to_add_and_remove_instead_of_every_tag(self):
        for alias, target in (("removed_alias", "removed"), ("added_alias", "added")):
            self._upload_image_post(tags=[target])
            self.client.post("/api/tag-aliases", json={"alias": alias, "target": target})
        post = self._upload_image_post(tags=["kept", "removed", "meanwhile"], safety="safe")
        path = f"/api/posts/{post['id']}/auto-tags/apply"
        uses = self.client.get("/api/tags/removed").json()["usageCount"]

        with patch("app.ai.post_tagging.tag_media", side_effect=AssertionError("the models were asked")):
            changed = self.client.post(path, json={
                "addTags": ["New Hero", "added_alias"], "removeTags": ["removed_alias", "not_there"], "safety": "sketchy",
                "categories": {"new_hero": "character"}, "displayNames": {"new_hero": "new (hero)"},
            })
            self.assertEqual(changed.status_code, 200, changed.text)
            body = changed.json()
            self.assertEqual((set(body["tags"]), body["safety"]), ({"kept", "meanwhile", "new_hero", "added"}, "sketchy"))
            (hero,) = [tag for tag in body["tagDetails"] if tag["name"] == "new_hero"]
            self.assertEqual((hero["category"], hero["displayName"]), ("character", "new (hero)"))
            self.assertEqual(self.client.get("/api/tags/removed").json()["usageCount"], uses - 1)

            only_removed = self.client.post(path, json={"removeTags": ["kept"]}).json()
            self.assertEqual((set(only_removed["tags"]), only_removed["safety"]), ({"meanwhile", "new_hero", "added"}, "sketchy"))
            for wrong in ("kept", [1]):
                self.assertEqual(self.client.post(path, json={"addTags": wrong}).status_code, 422)

    def test_a_request_cannot_choose_the_worker_or_keyword_rules(self):
        # Its own worker address would be sent the file and the worker token; its
        # own path rules would answer whether a server folder has a given name.
        self._enable_auto_tags()
        token = self._upload_image_token()
        post = self._upload_image_post(tags=[], safety="safe")
        asked = {
            "maxTags": 7,
            "remoteEnabled": True,
            "remoteUrl": "http://attacker.example",
            "keywordRules": [{"contains": "users", "tag": "leak", "scope": "path"}],
        }
        for path in (f"/api/uploads/{token}/auto-tags/preview", f"/api/posts/{post['id']}/auto-tags/preview",
                     f"/api/posts/{post['id']}/auto-tags/apply"):
            with self.subTest(path=path), patch("app.ai.post_tagging.tag_media", return_value=self._fake_result()) as tag:
                response = self.client.post(path, json={"settings": asked})
                self.assertEqual(response.status_code, 200, response.text)
                opts = tag.call_args.args[1]
                self.assertEqual((opts.maxTags, opts.remoteEnabled, opts.remoteUrl, opts.keywordRules), (7, False, "", []))

    def test_upload_token_preview_does_not_create_post(self):
        self._enable_auto_tags()
        token = self._upload_image_token()
        before_total = self.client.get("/api/posts").json()["total"]

        result = self._fake_result()
        result.character_tags.append("tokai_teio_peak_joy_umamusume")
        result.categories["tokai_teio_peak_joy_umamusume"] = "character"
        result.display_names["tokai_teio_peak_joy_umamusume"] = "tokai teio (peak joy) (umamusume)"
        with patch("app.ai.post_tagging.tag_media", return_value=result):
            preview = self.client.post(
                f"/api/uploads/{token}/auto-tags/preview",
                json={"tags": ["manual_tag"], "safety": "safe", "settings": {}},
            )

        self.assertEqual(preview.status_code, 200, preview.text)
        body = preview.json()
        self.assertIsNone(body["postId"])
        self.assertIn("manual_tag", body["suggestedTags"])
        self.assertIn("red_eyes", body["suggestedTags"])
        self.assertEqual(body["suggestedSafety"], "unsafe")
        # The client needs the model's spelling: the flattened tag lost its parentheses.
        self.assertEqual(
            body["displayNames"]["tokai_teio_peak_joy_umamusume"], "tokai teio (peak joy) (umamusume)"
        )
        self.assertEqual(self.client.get("/api/posts").json()["total"], before_total)

    def test_bulk_preview_job_can_apply_saved_suggestions(self):
        self._enable_auto_tags()
        post = self._upload_image_post(tags=[], safety="safe")

        with patch("app.ai.post_tagging.tag_media", return_value=self._fake_result()), \
                patch("app.ai.jobs._model_unready", return_value=None):
            job_response = self.client.post(
                "/api/auto-tags/jobs",
                json={"mode": "selected", "dryRun": True, "postIds": [post["id"]], "settings": {}},
            )
            self.assertEqual(job_response.status_code, 200, job_response.text)
            job_id = job_response.json()["id"]
            for _ in range(20):
                job = self.client.get(f"/api/auto-tags/jobs/{job_id}").json()
                if job["status"] not in {"queued", "running"}:
                    break
                time.sleep(0.05)

        self.assertEqual(job["status"], "completed")
        self.assertEqual(job["processed"], 1)
        self.assertEqual(job["tagged"], 1)

        unchanged = self.client.get(f"/api/posts/{post['id']}").json()
        self.assertEqual(unchanged["tags"], [])
        self.assertEqual(unchanged["safety"], "safe")

        with patch("app.ai.jobs.backup_before_job", side_effect=OSError("disk full")):
            refused = self.client.post(f"/api/auto-tags/jobs/{job_id}/apply")
        self.assertEqual((refused.status_code, "Copying the database" in refused.text), (409, True), refused.text)

        apply_response = self.client.post(f"/api/auto-tags/jobs/{job_id}/apply")
        self.assertEqual(apply_response.status_code, 200, apply_response.text)
        self.assertEqual(apply_response.json()["applied"], 1)

        changed = self.client.get(f"/api/posts/{post['id']}").json()
        self.assertIn("red_eyes", changed["tags"])
        self.assertIn("hatsune_miku", changed["tags"])
        self.assertEqual(changed["safety"], "unsafe")


if __name__ == "__main__":
    unittest.main()
