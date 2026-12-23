"""Posts that are saved at once and tagged when their turn comes."""
import sqlite3
import threading
import time
import unittest
from contextlib import closing
from unittest.mock import patch

import auto_tag_support as support
from media_files import picture
from server_library_support import ServerLibraryTestCase

MODELS = "app.ai.post_tagging.tag_media"


def tagging(person, *posts):
    answer = person.get("/api/posts/tagging", params={"ids": ",".join(str(post["id"]) for post in posts)})
    assert answer.status_code == 200, answer.text
    found = answer.json()["posts"]
    return [found.get(str(post["id"]), {}).get("state") for post in posts]


def until_tagged(person, *posts, states=("done",)):
    for _ in range(300):
        if set(now := tagging(person, *posts)) <= set(states):
            return
        time.sleep(0.02)
    raise AssertionError(f"still {now}")


class TagLaterTests(ServerLibraryTestCase):
    def setUp(self):
        super().setUp()
        self._enable_auto_tags()
        self.may_go, self.seen = threading.Event(), []
        self.addCleanup(self.may_go.set)

    def _models(self, *results):
        """They wait for ``may_go``, and then answer with these results, the last one again and again."""
        left = list(results) or [self._fake_result()]

        def tag(path, _opts):
            self.seen.append(path.stem)
            self.may_go.wait(10)
            return left.pop(0) if len(left) > 1 else left[0]

        return patch(MODELS, side_effect=tag)

    def _save(self, person, **body):
        post = self._added(person, library="mine", autoTag=True, tagAfterwards=True, **body)
        self.assertEqual(post["tagging"], "waiting")
        return post

    def _until_seen(self, count):
        for _ in range(300):
            if len(self.seen) >= count:
                return
            time.sleep(0.02)
        self.fail(f"only {len(self.seen)} posts reached the models")

    def test_the_answer_comes_first_and_what_somebody_changes_meanwhile_stays(self):
        result = self._fake_result()
        result.tags.append("taken_off")
        with self._models(result):
            post = self._save(self.ann, tags=["kept", "taken_off"])
            other = self._save(self.ann, tags=["kept"])
            self._until_seen(1)
            self.assertEqual((tagging(self.ann, post, other), post["tags"]), (["running", "waiting"], ["kept", "taken_off"]))
            self.ann.put(f"/api/posts/{post['id']}", json={"tags": ["kept", "added"], "safety": "sketchy"})
            self.may_go.set()
            until_tagged(self.ann, post, other)
        changed, untouched = (self.ann.get(f"/api/posts/{each['id']}").json() for each in (post, other))
        self.assertGreaterEqual(set(changed["tags"]), {"kept", "added", "hatsune_miku"})
        self.assertNotIn("taken_off", changed["tags"])
        self.assertEqual((changed["safety"], untouched["safety"]), ("sketchy", "unsafe"))
        self.assertIn("character", [tag["category"] for tag in untouched["tagDetails"] if tag["name"] == "hatsune_miku"])

    def test_accounts_take_turns(self):
        with self._models():
            first = [self._save(self.ann) for _ in range(3)]
            self._until_seen(1)
            theirs = self._save(self.ben)
            self.may_go.set()
            until_tagged(self.ann, *first)
            until_tagged(self.ben, theirs)
        self.assertEqual(self.seen, [post["sha256"] for post in (first[0], theirs, first[1], first[2])])

    def test_a_failure_says_why_and_can_be_tried_again_by_who_may_change_the_post(self):
        self.may_go.set()
        failed = type(self._fake_result())(error="the worker is offline")
        with self._models(failed, self._fake_result()), patch("app.ai.jobs._model_unready", return_value=None):
            post = self._save(self.ann, tags=["mine"])
            until_tagged(self.ann, post, states=("failed",))
            self.ann.put("/api/auth/shares", json={"granteeUsernames": ["ben"]})
            self.ben.put("/api/auth/shares/declined", json={"username": "ann", "declined": False})
            self.addCleanup(self.ann.put, "/api/auth/shares", json={"granteeUsernames": []})
            (told,) = self.ann.get(f"/api/posts/tagging?ids={post['id']}").json()["posts"].values()
            self.assertEqual(told, {"state": "failed", "message": "the worker is offline"})
            self.assertEqual(self.ann.get(f"/api/posts/{post['id']}").json()["tags"], ["mine"])

            self.assertEqual(self.ben.post("/api/posts/tagging/retry", json={"postIds": [post["id"]]}).json(), {"posts": {}})
            self.assertEqual((tagging(self.ben, post), tagging(self.ann, post)), ([None], ["failed"]))
            self.ann.post("/api/posts/tagging/retry", json={"postIds": [post["id"]]})
            until_tagged(self.ann, post)
        self.assertIn("hatsune_miku", self.ann.get(f"/api/posts/{post['id']}").json()["tags"])

    def test_posts_wait_while_the_worker_is_off_and_fail_only_for_their_own_error(self):
        import json

        import httpx

        from app.ai.auto_tagger import result_to_json

        self._set_auto_tag_settings(remoteEnabled=True, remoteUrl="http://worker.test")
        ready, asked = [], []
        found = json.loads(result_to_json(self._fake_result()))

        def status(_url, **_options):
            if not ready:
                raise httpx.ConnectError("no route to worker.test")
            return httpx.Response(200, json={"models": [{"id": "wd", "downloaded": True, "runtimeAvailable": True}]})

        def infer(_url, files=None, **_options):
            asked.append(files["file"][0])
            if not ready:
                raise httpx.ConnectError("no route to worker.test")
            return httpx.Response(500) if len(asked) == 2 else httpx.Response(200, json=found)

        with patch("httpx.get", status), patch("httpx.post", infer), patch("app.ai.tag_later._FIRST_PAUSE_SECONDS", 0.05):
            broken, good = (self._save(self.ann, tags=["mine"]) for _ in range(2))
            for _ in range(300):
                told = self.ann.get(f"/api/posts/tagging?ids={broken['id']},{good['id']}").json()["posts"]
                if all(each["message"] for each in told.values()):
                    break
                time.sleep(0.02)
            time.sleep(0.2)  # several pauses
            waiting = {"state": "waiting", "message": "The AI worker does not answer."}
            self.assertEqual(list(told.values()), [waiting] * 2)
            self.assertEqual(len(asked), 1)  # the files are not sent again and again
            ready.append(True)
            until_tagged(self.ann, broken, good, states=("done", "failed"))
        told = self.ann.get(f"/api/posts/tagging?ids={broken['id']},{good['id']}").json()["posts"]
        self.assertEqual(told[str(broken["id"])], {"state": "failed", "message": "The AI worker answered this post with error 500."})
        self.assertEqual(told[str(good["id"])]["state"], "done")

    def test_nothing_is_tagged_for_a_deleted_post_or_without_the_tick(self):
        with self._models():
            first, deleted, last = (self._save(self.ann) for _ in range(3))
            self._until_seen(1)
            self.ann.delete(f"/api/posts/{deleted['id']}")
            self.client.patch(f"/api/auth/users/{self.ann.user_id}", json={"may": {"useAi": False}})
            self.addCleanup(self.client.patch, f"/api/auth/users/{self.ann.user_id}", json={"may": {"useAi": True}})
            self.may_go.set()
            until_tagged(self.ann, first, last, states=("failed",))
            refused = self.ann.post("/api/posts/tagging/retry", json={"postIds": [last["id"]]})
            self.assertEqual(self._refusal(refused), "not_allowed")
        self.assertEqual(self.seen, [first["sha256"]])
        self.assertEqual([self.ann.get(f"/api/posts/{post['id']}").json()["tags"] for post in (first, last)], [[], []])

    def test_every_way_to_add_a_post_can_leave_the_tags_for_later(self):
        self.may_go.set()
        with self._models():
            token = self.ann.post("/api/uploads", files={"content": ("a.png", picture(next(self.colors)))}).json()["token"]
            change = {"type": "post", "contentToken": token, "tagAfterwards": True}
            (pushed,) = self.ann.post("/api/sync/push", json={"changes": [change]}).json()["results"]
            job = self.ann.post("/api/upload-jobs", json={"kind": "local", "filename": "a.png"}).json()
            path = f"/api/upload-jobs/{job['id']}"
            ready = self.ann.put(f"{path}/content", content=picture(next(self.colors))).json()
            self.ann.post(f"{path}/publish", json={
                "artifactId": ready["artifacts"][0]["id"], "revision": ready["revision"], "autoTag": True, "tagAfterwards": True,
            })
            published = self._wait_for_job(self.ann, path)
            self.assertEqual((pushed["tagging"], published["tagging"]), ("waiting", "waiting"))
            until_tagged(self.ann, {"id": pushed["serverId"]}, {"id": published["resultPostId"]})


    def test_a_post_that_is_there_already_can_wait_for_its_tags_too(self):
        self.may_go.set()
        post = self._added(self.ann, library="mine", tags=["mine"])
        self.ann.put("/api/auth/shares", json={"granteeUsernames": ["ben"]})
        self.ben.put("/api/auth/shares/declined", json={"username": "ann", "declined": False})
        self.addCleanup(self.ann.put, "/api/auth/shares", json={"granteeUsernames": []})

        def ask(person):
            return person.post("/api/posts/tagging", json={"postIds": [post["id"]], "profile": "pixiv_import"})

        with self._models():
            self.assertEqual(ask(self.ben).json(), {"posts": {}})
            self.client.patch(f"/api/auth/users/{self.ann.user_id}", json={"may": {"useAi": False}})
            refused = ask(self.ann)
            self.client.patch(f"/api/auth/users/{self.ann.user_id}", json={"may": {"useAi": True}})
            self.assertEqual(self._refusal(refused), "not_allowed")
            self.assertEqual((tagging(self.ann, post), self.seen), ([None], []))
            for times in (1, 2):  # also when it was tagged before
                self.assertEqual(list(ask(self.ann).json()["posts"]), [str(post["id"])])
                until_tagged(self.ann, post)
                self.assertEqual(self.seen, [post["sha256"]] * times)
        self.assertGreaterEqual(set(self.ann.get(f"/api/posts/{post['id']}").json()["tags"]), {"mine", "hatsune_miku"})


class RestartTests(support.AutoTagApiTestCase):
    def test_what_a_restart_cut_off_or_an_older_version_gave_up_begins_again(self):
        from fastapi.testclient import TestClient

        from app.core import settings

        self._enable_auto_tags()
        with patch(MODELS, side_effect=RuntimeError("stopped")):
            post = self.client.post("/api/posts", json={
                "contentToken": self._upload_image_token(), "autoTag": True, "tagAfterwards": True,
            }).json()
            until_tagged(self.client, post, states=("failed",))
        # Older versions failed every post while the worker was off.
        for state, message in (("running", None), ("failed", "worker_unreachable"), ("failed", "worker_error_502")):
            with closing(sqlite3.connect(settings.database_path)) as database:
                database.execute("UPDATE post_tagging SET state = ?, message = ?", (state, message))
                database.commit()
            with self.subTest(state, message=message), patch(MODELS, return_value=self._fake_result()), \
                    TestClient(self.client.app, cookies=self.client.cookies) as restarted:
                until_tagged(restarted, post)


if __name__ == "__main__":
    unittest.main()
