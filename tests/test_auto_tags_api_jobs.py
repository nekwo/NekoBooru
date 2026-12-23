import os
import shutil
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import auto_tag_support as support


class AutoTagBulkJobApiTests(support.AutoTagApiTestCase):
    """Bulk library jobs: refusing to start without a runnable model, and never writing a post no model analysed."""

    def _wait_for_job(self, job_id):
        for _ in range(60):
            job = self.client.get(f"/api/auto-tags/jobs/{job_id}").json()
            if job["status"] not in {"queued", "running"}:
                return job
            time.sleep(0.05)
        self.fail(f"job {job_id} did not finish")

    def _start_job(self, post_ids, dry_run=False):
        return self.client.post(
            "/api/auto-tags/jobs",
            json={"mode": "selected", "dryRun": dry_run, "postIds": post_ids, "settings": {}},
        )

    def _failed_result(self):
        from app.ai.auto_tagger import AutoTagResult

        # What dispatch returns when WD cannot run: an error, plus the media-type
        # tag post-processing appends regardless.
        return AutoTagResult(
            tags=["image"],
            categories={"image": "meta"},
            model="WD Tagger",
            error="WD Tagger: missing_runtime_dependency",
            enabled=True,
        )

    def test_job_refuses_to_start_when_no_enabled_model_can_run(self):
        self._enable_auto_tags()
        post = self._upload_image_post()

        with patch("app.ai.jobs._model_unready", return_value="missing_runtime_dependency"):
            response = self._start_job([post["id"]])

        self.assertEqual(response.status_code, 409, response.text)
        self.assertIn("None of the enabled models can run", response.json()["detail"])

    def test_post_no_model_analysed_is_failed_and_left_untouched(self):
        self._enable_auto_tags()
        post = self._upload_image_post(tags=["kept_tag"], safety="unsafe")

        with patch("app.ai.post_tagging.tag_media", return_value=self._failed_result()), \
                patch("app.ai.jobs._model_unready", return_value=None):
            response = self._start_job([post["id"]])
            self.assertEqual(response.status_code, 200, response.text)
            job = self._wait_for_job(response.json()["id"])

        self.assertEqual((job["processed"], job["failed"], job["tagged"]), (1, 1, 0))
        self.assertIn("missing_runtime_dependency", job["error"])
        after = self.client.get(f"/api/posts/{post['id']}").json()
        self.assertEqual(after["tags"], ["kept_tag"])
        self.assertEqual(after["safety"], "unsafe")

    def test_a_job_cut_off_by_a_restart_is_closed(self):
        import sqlite3
        from contextlib import closing

        from app.core import settings

        me = self.client.get("/api/auth/me").json()["id"]
        with closing(sqlite3.connect(settings.database_path)) as con:
            cut_off, cancelled, waiting = (
                con.execute(
                    "INSERT INTO auto_tag_jobs (owner_id, status, mode, settings_snapshot, cancel_requested, total)"
                    " VALUES (?, ?, 'all', '{}', ?, 9)",
                    (me, status, requested),
                ).lastrowid
                for status, requested in (("running", 0), ("cancelling", 1), ("queued", 0))
            )
            con.commit()

        self.assertIsNone(self.client.get("/api/auto-tags/jobs/current").json())
        for job_id in (cut_off, waiting):
            job = self.client.get(f"/api/auto-tags/jobs/{job_id}").json()
            self.assertEqual(job["status"], "failed")
            self.assertIn("Interrupted", job["error"])
        self.assertEqual(self.client.get(f"/api/auto-tags/jobs/{cancelled}").json()["status"], "cancelled")

    def test_only_one_of_two_simultaneous_jobs_of_an_account_starts_and_a_failed_start_frees_the_slot(self):
        import asyncio
        from concurrent.futures import ThreadPoolExecutor

        from app.ai import jobs

        self._enable_auto_tags()
        post = self._upload_image_post()
        find_posts = jobs.candidate_post_ids

        async def slowly(*args, **options):
            await asyncio.sleep(0.5)
            return await find_posts(*args, **options)

        with patch("app.ai.post_tagging.tag_media", return_value=self._fake_result()), \
                patch("app.ai.jobs._model_unready", return_value=None):
            with patch("app.ai.jobs._model_unready", return_value="model_not_downloaded"):
                self.assertEqual(self._start_job([post["id"]]).status_code, 409)
            with patch("app.ai.jobs.candidate_post_ids", slowly), ThreadPoolExecutor(2) as pool:
                started = list(pool.map(self._start_job, [[post["id"]]] * 2))
            for response in started:
                if response.status_code == 200:
                    self._wait_for_job(response.json()["id"])

        self.assertEqual(sorted(response.status_code for response in started), [200, 409])

    def test_a_job_makes_its_own_backup_and_keeps_those_made_by_hand_and_of_the_last_days(self):
        from app.core import DiskFull, create_backup

        self._enable_auto_tags()
        post = self._upload_image_post()
        by_hand = self.client.portal.call(create_backup, "by-hand")

        def copies_after(jobs):
            for _ in range(jobs):
                response = self._start_job([post["id"]])
                self.assertEqual(response.status_code, 200, response.text)
                self._wait_for_job(response.json()["id"])
            return set(by_hand.parent.glob("nekobooru-pre-autotag-*.db"))

        with patch("app.ai.post_tagging.tag_media", return_value=self._fake_result()), \
                patch("app.ai.jobs._model_unready", return_value=None):
            first = copies_after(1)
            second = copies_after(1)
            self.assertEqual(len(second - first), 1)
            # Two copies a day before today, none three days ago.
            earlier = {}
            for days in (1, 2, 4, 5, 6, 7, 8):
                for hour in (11, 12):
                    made = datetime.now().replace(hour=hour) - timedelta(days=days)
                    earlier[days, hour] = by_hand.with_name(f"nekobooru-pre-autotag-{made:%Y%m%d-%H%M%S-%f}.db")
                    shutil.copyfile(by_hand, earlier[days, hour])
                    os.utime(earlier[days, hour], (made.timestamp(),) * 2)
            kept = copies_after(11)
            self.assertEqual(kept & set(earlier.values()), {earlier[days, 12] for days in (1, 2, 4, 5, 6, 7)})
            self.assertEqual((len(kept - set(earlier.values())), kept & first), (10, set()))
            # The copy never takes the room the server itself needs, and the job does not run without one.
            with patch("app.core.backup.require_disk_room", side_effect=DiskFull()):
                refused = self._wait_for_job(self._start_job([post["id"]]).json()["id"])
            self.assertEqual((refused["status"], refused["processed"]), ("failed", 0), refused)
            self.assertIn("out of disk space", refused["error"])
            self.assertEqual(copies_after(0), kept)
        self.assertTrue(by_hand.exists())

    def test_a_job_that_waited_copies_the_database_when_it_starts(self):
        import sqlite3
        import threading
        from contextlib import closing

        from fastapi.testclient import TestClient

        from app.core import settings

        self._enable_auto_tags()
        login = {"username": "dora", "password": "hunter2222"}
        self.assertEqual(self.client.post("/api/auth/users", json=login).status_code, 200)
        dora = TestClient(self.client.app)
        self.assertEqual(dora.post("/api/auth/login", json=login).status_code, 200)
        first = self._upload_image_post()
        self.client, admin = dora, self.client
        try:
            hers = self._upload_image_post()
        finally:
            self.client = admin

        running, go_on = threading.Event(), threading.Event()
        self.addCleanup(go_on.set)

        def tag(_path, _opts):
            running.set()
            go_on.wait(timeout=10)
            return self._fake_result()

        with patch("app.ai.post_tagging.tag_media", side_effect=tag), patch("app.ai.jobs._model_unready", return_value=None):
            before = self._start_job([first["id"]], dry_run=True).json()["id"]
            self.assertTrue(running.wait(timeout=5))
            waiting = dora.post("/api/auto-tags/jobs", json={
                "mode": "selected", "dryRun": False, "postIds": [hers["id"]], "settings": {},
            }).json()
            self._upload_image_post(tags=["added_while_it_waited"])
            go_on.set()
            self._wait_for_job(before)
            for _ in range(100):
                if dora.get(f"/api/auto-tags/jobs/{waiting['id']}").json()["status"] == "completed":
                    break
                time.sleep(0.05)
        newest = max((settings.data_dir / "backups").glob("nekobooru-pre-autotag-*.db"), key=lambda copy: copy.stat().st_mtime)
        with closing(sqlite3.connect(newest)) as copy:
            found = copy.execute("SELECT 1 FROM tags WHERE name = 'added_while_it_waited'").fetchall()
        self.assertEqual(found, [(1,)])

    def test_accounts_take_turns_and_only_see_and_stop_their_own_job(self):
        import threading

        from fastapi.testclient import TestClient

        self._enable_auto_tags()
        people = {"admin": self.client}
        for name in ("bob", "carol"):
            login = {"username": name, "password": "hunter2222"}
            created = self.client.post("/api/auth/users", json=login)
            self.assertEqual(created.status_code, 200, created.text)
            people[name] = TestClient(self.client.app)
            self.assertEqual(people[name].post("/api/auth/login", json=login).status_code, 200)

        go_on, running, order = threading.Event(), threading.Event(), []
        self.addCleanup(go_on.set)
        posts = {}
        for name, client in people.items():
            self.client, mine = client, self.client
            try:
                posts[name] = self._upload_image_post()
            finally:
                self.client = mine
        paths = {Path(post["contentUrl"]).name: name for name, post in posts.items()}

        def tag(path, _opts):
            order.append(paths[Path(path).name])
            running.set()
            go_on.wait(timeout=10)
            return self._fake_result()

        def start(name):
            return people[name].post("/api/auto-tags/jobs", json={
                "mode": "selected", "dryRun": True, "postIds": [posts[name]["id"]], "settings": {},
            })

        def current(name):
            return people[name].get("/api/auto-tags/jobs/current").json()

        with patch("app.ai.post_tagging.tag_media", side_effect=tag), patch("app.ai.jobs._model_unready", return_value=None):
            jobs = {}
            for name in people:
                response = start(name)
                self.assertEqual(response.status_code, 200, response.text)
                jobs[name] = response.json()["id"]
                self.assertTrue(running.wait(timeout=5))
            # One job per account, whether it runs or waits.
            self.assertEqual([start(name).status_code for name in ("admin", "bob")], [409, 409])
            self.assertEqual({name: current(name)["id"] for name in people}, jobs)
            self.assertEqual([current(name)["status"] for name in people], ["running", "queued", "queued"])
            self.assertEqual(people["carol"].post(f"/api/auto-tags/jobs/{jobs['bob']}/cancel").status_code, 404)

            # A waiting job stops at once and frees its account, whose next job goes to the back.
            stopped = people["bob"].post(f"/api/auto-tags/jobs/{jobs['bob']}/cancel").json()
            self.assertEqual(stopped["status"], "cancelled")
            self.assertIsNone(current("bob"))
            again = start("bob")
            self.assertEqual(again.status_code, 200, again.text)
            jobs["bob"] = again.json()["id"]
            go_on.set()
            ended = {}
            for _ in range(100):
                ended = {name: people[name].get(f"/api/auto-tags/jobs/{jobs[name]}").json()["status"] for name in people}
                if set(ended.values()) == {"completed"}:
                    break
                time.sleep(0.05)

        self.assertEqual(set(ended.values()), {"completed"}, ended)
        self.assertEqual(order, ["admin", "carol", "bob"])

    def test_a_library_with_more_posts_than_a_query_may_name(self):
        import sqlite3
        from contextlib import closing

        from app.core import settings

        self._enable_auto_tags()
        post = self._upload_image_post()
        many = 33_000

        def in_database(statement, *values):
            with closing(sqlite3.connect(settings.database_path)) as database:
                rows = database.execute(statement, values).fetchall()
                database.commit()
                return rows

        columns = [row[1] for row in in_database("PRAGMA table_info(posts)") if row[1] not in ("id", "sha256")]
        self.addCleanup(in_database, "DELETE FROM posts WHERE sha256 LIKE 'copy-%'")
        in_database(
            f"WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < {many})"
            f" INSERT INTO posts (sha256, {', '.join(columns)})"
            f" SELECT 'copy-' || i, {', '.join(columns)} FROM n, posts WHERE posts.id = ?", post["id"],
        )
        for mode in ("images", "all", "lightly_tagged"):
            counted = self.client.get(f"/api/auto-tags/estimate?mode={mode}")
            self.assertEqual(counted.status_code, 200, counted.text)
            self.assertGreaterEqual(counted.json()["images"], many)
            self.assertEqual(counted.json()["total"], sum(counted.json()[kind] for kind in ("images", "videos", "gifs")))
        self.assertEqual(self.client.get("/api/auto-tags/estimate?mode=videos").json()["total"], 0)

        ids = [row[0] for row in in_database("SELECT id FROM posts WHERE sha256 LIKE 'copy-%'")]
        with patch("app.ai.post_tagging.tag_media", return_value=self._fake_result()), \
                patch("app.ai.jobs._model_unready", return_value=None):
            started = self._start_job(ids, dry_run=True)
            self.assertEqual((started.status_code, started.json().get("total")), (200, many), started.text[:300])
            self.client.post(f"/api/auto-tags/jobs/{started.json()['id']}/cancel")
            for _ in range(100):
                if self.client.get("/api/auto-tags/jobs/current").json() is None:
                    break
                time.sleep(0.05)

    def test_job_stops_when_its_first_posts_all_fail(self):
        self._enable_auto_tags()
        posts = [self._upload_image_post() for _ in range(3)]

        with patch("app.ai.post_tagging.tag_media", return_value=self._failed_result()), \
                patch("app.ai.jobs._model_unready", return_value=None), \
                patch("app.ai.jobs.EARLY_FAILURE_LIMIT", 2):
            response = self._start_job([p["id"] for p in posts])
            self.assertEqual(response.status_code, 200, response.text)
            job = self._wait_for_job(response.json()["id"])

        self.assertEqual(job["status"], "failed")
        self.assertEqual(job["processed"], 2)
        self.assertIn("Stopped after the first 2 posts all failed", job["error"])

    def test_everything_turns_on_each_ready_model_and_every_write(self):
        from app.ai.jobs import everything_overrides
        from app.ai.auto_tagger import AutoTagOptions

        ready = {"wd", "cl", "ocr", "qwen_gguf_q4"}
        with patch("app.ai.jobs._model_unready",
                   side_effect=lambda m: None if m in ready else "model_not_downloaded"):
            overrides = everything_overrides(AutoTagOptions(semanticModelId="qwen"))

        for key in ("wdEnabled", "clEnabled", "ocrEnabled", "qwenEnabled",
                    "applySafety", "inheritSimilarTags", "saveSemanticAnalysis", "enabled"):
            self.assertTrue(overrides.get(key), key)
        for key in ("pixaiEnabled", "characterModelEnabled", "whisperEnabled"):
            self.assertNotIn(key, overrides)
        # The selected Qwen backend is not downloaded, so a ready one runs instead.
        self.assertEqual(overrides["semanticModelId"], "qwen_gguf_q4")

    def test_everything_estimate_names_only_models_that_can_run(self):
        self._enable_auto_tags()
        with patch("app.ai.jobs._model_unready", return_value="missing_runtime_dependency"):
            none_ready = self.client.get("/api/auto-tags/estimate?mode=everything").json()
        with patch("app.ai.jobs._model_unready",
                   side_effect=lambda m: None if m in {"wd", "ocr"} else "model_not_downloaded"):
            some_ready = self.client.get("/api/auto-tags/estimate?mode=everything").json()

        # WD is on by default, but it must not be listed when it cannot run.
        self.assertEqual(none_ready["models"], [])
        self.assertEqual(some_ready["models"], ["WD Tagger", "TrOCR Printed"])

    def test_everything_job_adds_tags_and_rating_to_every_post_without_removing_any(self):
        self._enable_auto_tags()
        light = self._upload_image_post(tags=[], safety="unsafe")
        heavy = self._upload_image_post(tags=[f"kept_{i}" for i in range(6)] + ["red_eyes", "highres"], safety="safe")
        seen_opts = []

        def fake_tag_media(path, opts):
            seen_opts.append(opts)
            return self._fake_result()  # red_eyes, close-up, hatsune_miku; rated unsafe

        with patch("app.ai.post_tagging.tag_media", side_effect=fake_tag_media), \
                patch("app.ai.jobs._model_unready", return_value=None):
            response = self.client.post(
                "/api/auto-tags/jobs",
                json={"mode": "everything", "dryRun": False, "settings": {}},
            )
            self.assertEqual(response.status_code, 200, response.text)
            job = self._wait_for_job(response.json()["id"])

        self.assertEqual(job["status"], "completed", job)
        self.assertGreaterEqual(job["processed"], 2)  # heavily tagged posts are not filtered out
        self.assertTrue(all(o.wdEnabled and o.pixaiEnabled and o.qwenEnabled and o.applySafety for o in seen_opts))

        after = self.client.get(f"/api/posts/{heavy['id']}").json()
        for tag in [f"kept_{i}" for i in range(6)] + ["red_eyes", "hatsune_miku", "highres"]:
            self.assertIn(tag, after["tags"])
        self.assertEqual(after["tags"].count("red_eyes"), 1)
        self.assertEqual(after["safety"], "unsafe")
        inherits = self.client.get(f"/api/posts/{light['id']}").json()  # the pictures are alike
        self.assertEqual(inherits["safety"], "unsafe")
        self.assertIn("kept_0", inherits["tags"])
        self.assertNotIn("highres", inherits["tags"])

    def _tagged_while(self, dry_run, change, tags=("kept", "taken_off"), safety="safe", start=None):
        """A post that ``change`` edits while the models look at it, and its finished job, unless ``start`` is no job."""
        from app.ai.auto_tagger import AutoTagResult

        self._enable_auto_tags()
        post = self._upload_image_post(tags=list(tags), safety=safety)
        found = AutoTagResult(
            tags=["taken_off", "other_name", "red_eyes"], categories={"red_eyes": "general", "taken_off": "general"},
            safety="unsafe", model="fake-wd", enabled=True,
        )

        def tag(_path, _opts):
            change(post["id"])
            return found

        with patch("app.ai.post_tagging.tag_media", side_effect=tag), patch("app.ai.jobs._model_unready", return_value=None):
            settings = {"inheritSimilarTags": False, "addProvenanceTag": False}
            started = start(post["id"], settings) if start else self.client.post("/api/auto-tags/jobs", json={
                "mode": "selected", "dryRun": dry_run, "postIds": [post["id"]], "settings": settings,
            })
            self.assertEqual(started.status_code, 200, started.text)
            if start:
                return post["id"], None
            job = self._wait_for_job(started.json()["id"])
        self.assertEqual(job["status"], "completed", job)
        return post["id"], job["id"]

    def _edit(self, post_id, tags=("kept", "added"), safety="sketchy"):
        edited = self.client.put(f"/api/posts/{post_id}", json={"tags": list(tags), "safety": safety})
        self.assertEqual(edited.status_code, 200, edited.text)

    def _tags_and_rating(self, post_id):
        post = self.client.get(f"/api/posts/{post_id}").json()
        return set(post["tags"]), post["safety"]

    def _apply(self, job_id):
        applied = self.client.post(f"/api/auto-tags/jobs/{job_id}/apply")
        self.assertEqual((applied.status_code, applied.json().get("applied")), (200, 1), applied.text)

    def test_a_job_keeps_what_somebody_changed_while_it_ran_or_waited_to_be_applied(self):
        self._upload_image_post(tags=["taken_off"])
        alias = self.client.post("/api/tag-aliases", json={"alias": "other_name", "target": "taken_off"})
        self.assertEqual(alias.status_code, 200, alias.text)
        theirs = ({"kept", "added", "red_eyes"}, "sketchy")

        # One post tagged without a preview, as older extensions ask for it.
        one = self._tagged_while(False, self._edit, start=lambda post_id, settings: self.client.post(
            f"/api/posts/{post_id}/auto-tags/apply", json={"settings": settings},
        ))
        self.assertEqual(self._tags_and_rating(one[0]), theirs)

        live, _ = self._tagged_while(False, self._edit)
        self.assertEqual(self._tags_and_rating(live), theirs)

        changed_before, job = self._tagged_while(True, self._edit)
        self._apply(job)
        self.assertEqual(self._tags_and_rating(changed_before), theirs)

        changed_after, job = self._tagged_while(True, lambda _post_id: None)
        (suggestion,) = self.client.get(f"/api/auto-tags/jobs/{job}/suggestions").json()
        self.assertEqual((set(suggestion["suggestedTags"]), suggestion["suggestedSafety"]),
                         ({"kept", "taken_off", "red_eyes"}, "unsafe"))
        self._edit(changed_after)
        self._apply(job)
        self.assertEqual(self._tags_and_rating(changed_after), theirs)

    def test_models_that_disagree_never_lower_a_post_rated_unsafe(self):
        from app.ai.auto_tagger.core import AutoTagResult
        from app.ai.auto_tagger.results import combine_results

        def models(*verdicts):
            return combine_results([AutoTagResult(tags=["x"], safety=verdict, model="m", enabled=True) for verdict in verdicts])

        def one_post(post):
            self.assertEqual(self.client.post(f"/api/posts/{post['id']}/auto-tags/apply", json={}).status_code, 200)

        def live_job(post):
            self._wait_for_job(self._start_job([post["id"]]).json()["id"])

        def preview_then_apply(post):
            job = self._start_job([post["id"]], dry_run=True).json()["id"]
            self._wait_for_job(job)
            self._apply(job)

        self._enable_auto_tags()
        for tag_it in (one_post, live_job, preview_then_apply):
            for verdicts, rated, expected in (
                (("safe", "safe", "unsafe"), "unsafe", "unsafe"),
                (("safe", "safe", "unsafe"), "safe", "sketchy"),
                (("safe", "sketchy", "sketchy"), "unsafe", "sketchy"),
            ):
                with self.subTest(tag_it.__name__, verdicts=verdicts, rated=rated), \
                        patch("app.ai.post_tagging.tag_media", return_value=models(*verdicts)), \
                        patch("app.ai.jobs._model_unready", return_value=None):
                    post = self._upload_image_post(safety=rated)
                    tag_it(post)
                    self.assertEqual(self._tags_and_rating(post["id"])[1], expected)

    def test_suggestions_of_an_older_version_only_add_what_the_models_named(self):
        import json
        import sqlite3
        from contextlib import closing

        from app.core import settings

        def as_stored_before(job_id, safety="unsafe"):
            """The whole merged list, and nothing about the post as it was."""
            with closing(sqlite3.connect(settings.database_path)) as database:
                evidence = {"categories": {"red_eyes": "general"}, "displayNames": {}}
                database.execute(
                    "UPDATE auto_tag_suggestions SET suggested_tags = ?, evidence = ?, suggested_safety = ? WHERE job_id = ?",
                    (json.dumps(["kept", "taken_off", "red_eyes", "no_category"]), json.dumps(evidence), safety, job_id),
                )
                database.commit()

        untouched, job = self._tagged_while(True, lambda _post_id: None)
        as_stored_before(job)
        self._apply(job)
        self.assertEqual(self._tags_and_rating(untouched), ({"kept", "taken_off", "red_eyes", "no_category"}, "unsafe"))

        edited, job = self._tagged_while(True, lambda _post_id: None)
        as_stored_before(job)
        self._edit(edited, safety="safe")
        self._apply(job)
        self.assertEqual(self._tags_and_rating(edited), ({"kept", "added", "red_eyes"}, "safe"))

        # Whether a model had said "unsafe" was not stored either.
        rated_unsafe, job = self._tagged_while(True, lambda _post_id: None, safety="unsafe")
        as_stored_before(job, safety="sketchy")
        self._apply(job)
        self.assertEqual(self._tags_and_rating(rated_unsafe)[1], "unsafe")

    def test_a_job_files_a_tag_the_post_has_already_under_what_the_models_know(self):
        self._enable_auto_tags()
        post = self._upload_image_post(tags=["typed_by_hand"])
        result = self._fake_result()
        result.character_tags, result.categories = ["typed_by_hand"], {"typed_by_hand": "character"}
        with patch("app.ai.post_tagging.tag_media", return_value=result), \
                patch("app.ai.jobs._model_unready", return_value=None):
            self._wait_for_job(self._start_job([post["id"]]).json()["id"])
        details = self.client.get(f"/api/posts/{post['id']}").json()["tagDetails"]
        self.assertIn("character", [tag["category"] for tag in details if tag["name"] == "typed_by_hand"])

    def test_a_post_that_gains_no_tag_still_keeps_its_description(self):
        from app.ai.auto_tagger import AutoTagResult

        self._enable_auto_tags()
        described = AutoTagResult(
            tags=["red_eyes"], model="Qwen", enabled=True,
            evidence={"kind": "qwen", "parsed": {"summary": "A portrait by a window."}},
        )
        post = self._upload_image_post(tags=["red_eyes", "auto_tagged"])
        with patch("app.ai.post_tagging.tag_media", return_value=described), \
                patch("app.ai.jobs._model_unready", return_value=None):
            response = self.client.post("/api/auto-tags/jobs", json={
                "mode": "selected", "dryRun": False, "postIds": [post["id"]],
                "settings": {"saveSemanticAnalysis": True, "provenanceTag": "auto_tagged", "inheritSimilarTags": False},
            })
            job = self._wait_for_job(response.json()["id"])

        self.assertEqual((job["skipped"], job["tagged"]), (1, 0))
        saved = self.client.get(f"/api/posts/{post['id']}/ai-analysis").json()["results"]
        self.assertEqual([row["summary"] for row in saved], ["A portrait by a window."])

    def test_near_duplicate_inheritance_skips_the_other_copy_source_ids(self):
        self._enable_auto_tags()
        # Flat images all hash alike, so the two posts are near-duplicates.
        self._upload_image_post(tags=[
            "gelbooru_14244262", "twitter_2112787051968172404", "twitter_user_someone", "instagram_user_someone",
            "itsumi_erika",
        ])
        target = self._upload_image_post()

        with patch("app.ai.post_tagging.tag_media", return_value=self._fake_result()), \
                patch("app.ai.jobs._model_unready", return_value=None):
            response = self.client.post(
                "/api/auto-tags/jobs",
                json={"mode": "selected", "dryRun": False, "postIds": [target["id"]],
                      "settings": {"inheritSimilarTags": True}},
            )
            self.assertEqual(response.status_code, 200, response.text)
            self._wait_for_job(response.json()["id"])

        tags = self.client.get(f"/api/posts/{target['id']}").json()["tags"]
        self.assertIn("itsumi_erika", tags)
        for source_id in ("gelbooru_14244262", "twitter_2112787051968172404", "twitter_user_someone",
                          "instagram_user_someone"):
            self.assertNotIn(source_id, tags)

    def test_near_hash_of_a_different_shape_is_not_inherited_from(self):
        from PIL import Image

        self._enable_auto_tags()
        # Flat images hash alike at any size; only the shape tells these apart.
        portrait = Path(self.tmp.name) / f"portrait-{time.time_ns()}.png"
        Image.new("RGB", (32, 48), (40, 50, 60)).save(portrait)
        created = self.client.post("/api/posts", json={
            "contentToken": self._upload_specific_image_token(portrait),
            "tags": ["portrait_only_tag"], "safety": "safe", "autoTag": False,
        })
        self.assertEqual(created.status_code, 200, created.text)
        target = self._upload_image_post()  # 32x32

        with patch("app.ai.post_tagging.tag_media", return_value=self._fake_result()), \
                patch("app.ai.jobs._model_unready", return_value=None):
            response = self.client.post(
                "/api/auto-tags/jobs",
                json={"mode": "selected", "dryRun": False, "postIds": [target["id"]],
                      "settings": {"inheritSimilarTags": True}},
            )
            self.assertEqual(response.status_code, 200, response.text)
            self._wait_for_job(response.json()["id"])

        tags = self.client.get(f"/api/posts/{target['id']}").json()["tags"]
        self.assertNotIn("portrait_only_tag", tags)


if __name__ == "__main__":
    unittest.main()
