"""Publishing part of a library: who may, what is let out, and what closes it."""
import time
import unittest

from publishing_support import API, PublishingTestCase


class PublishingTests(PublishingTestCase):
    def _put(self, person, library="mine", **form):
        form = {"name": "cats", "ratings": ["safe"], "requiredTags": ["public"], "enabled": True, **form}
        return person.put(f"/api/publishing/booru?library={library}", json=form)

    def _code(self, answer):
        return answer.status_code, answer.json()["detail"]["code"]

    def _log(self):
        return [entry["action"] for entry in self.client.get("/api/admin/log").json()["entries"]]

    def test_an_owner_publishes_after_seeing_what_it_shows(self):
        shown = self._added(self.ann, tags=["public", "cat"])
        self._added(self.ann, tags=["cat"])
        self.assertIsNone(self.ann.get("/api/publishing/booru").json())
        choice = {"ratings": ["safe"], "requiredTags": ["Public"]}
        preview = self.ann.post("/api/publishing/booru/preview", json=choice).json()
        self.assertEqual(([post["id"] for post in preview["posts"]], preview["total"], preview["pages"]), ([shown["id"]], 1, 1))
        self.assertEqual(self.ann.get(preview["posts"][0]["fileUrl"]).status_code, 200)
        self.assertEqual(self.ann.post("/api/publishing/booru/preview", json={"ratings": ["safe"]}).json()["total"], 0)

        saved = self._publish(title="Ann's cats", excludedTags=["not yet used"])
        self.assertEqual(self.ann.get("/api/publishing/booru").json(), saved)
        self.assertEqual((saved["address"], saved["requiredTags"], saved["excludedTags"]), ("/b/cats", ["public"], ["not_yet_used"]))
        self.assertEqual((saved["enabled"], saved["keepMetadata"], saved["listed"], saved["searchEngines"]), (True, False, False, False))
        self.assertEqual(self._seen("/boorus/cats")["posts"], 1)

    def test_nothing_is_published_by_half_a_choice(self):
        for form, code in (
            ({"requiredTags": []}, "nothing_chosen"),
            ({"ratings": []}, "nothing_chosen"),
            ({"ratings": [], "everything": True}, "nothing_chosen"),
            ({"requiredTags": ["!?"]}, "bad_tag"),
            ({"name": "Cats"}, "bad_name"),
            ({"name": "a/../b"}, "bad_name"),
            ({"contact": " JavaScript:alert(1)"}, "bad_contact"),
        ):
            with self.subTest(form):
                self.assertEqual(self._code(self._put(self.ann, **form)), (422, code))
        self._publish()
        self.assertEqual(self._code(self._put(self.ben)), (409, "name_taken"))

    def test_only_an_admin_lets_accounts_publish(self):
        self._publish()
        self.assertEqual(self.ann.put("/api/admin/publishing", json={"enabled": True}).status_code, 403)
        self.assertTrue(self.ann.get("/api/auth/me").json()["mayPublish"])
        self._switch(False)
        self.assertFalse(self.ann.get("/api/auth/me").json()["mayPublish"])
        self.assertEqual(self._code(self._put(self.ann)), (403, "publishing_off"))
        self.assertEqual(self._code(self.ann.post("/api/publishing/booru/preview", json={})), (403, "publishing_off"))
        self.assertEqual(self._log()[0], "publishing_off")
        for method in ("get", "put", "delete"):
            self.assertEqual(getattr(self.stranger, method)("/api/publishing/booru").status_code, 401)

    def test_the_server_library_is_published_by_admins_only(self):
        post = self._added(self.gallery, tags=["public"])
        for person, library in ((self.ann, "server"), (self.gallery, "server"), (self.gallery, "mine")):
            self.assertEqual(self._code(self._put(person, library)), (403, "not_allowed"))
        self._publish(self.client, "server")
        self.assertEqual(self._seen_ids(), {post["id"]})
        self.assertIsNone(self.client.get("/api/publishing/booru").json())
        self.assertEqual(self._log()[0], "server_booru_published")
        self._publish(self.client, "server", enabled=False)
        self.assertEqual(self._log()[0], "server_booru_closed")
        self._gone(f"{API}/boorus/cats")

    def test_a_library_that_changes_hands_is_not_published_until_its_new_owner_says_so(self):
        self._added(self.ann, tags=["public"])
        self._publish()
        self._choose("ann")
        self._gone(f"{API}/boorus/cats")
        self.assertFalse(self.client.get("/api/publishing/booru?library=server").json()["enabled"])
        self._publish(self.client, "server")
        self.assertEqual(len(self._seen_ids()), 1)
        self._choose("gallery")
        self._gone(f"{API}/boorus/cats")
        self.assertFalse(self.ann.get("/api/publishing/booru").json()["enabled"])

    def test_a_deactivated_or_deleted_account_has_no_booru(self):
        account = {"username": "leaver", "password": "leaver-password"}
        made = self.client.post("/api/auth/users", json=account).json()
        leaver = type(self.client)(self.client.app)
        leaver.portal = self.client.portal
        leaver.post("/api/auth/login", json=account)
        self._publish(leaver, everything=True)
        self._seen("/boorus/cats")
        self.client.patch(f"/api/auth/users/{made['id']}", json={"isActive": False})
        self._gone(f"{API}/boorus/cats")
        self.client.patch(f"/api/auth/users/{made['id']}", json={"isActive": True})
        self.assertEqual(self.client.delete(f"/api/admin/users/{made['id']}").status_code, 200)
        self._gone(f"{API}/boorus/cats")
        for _ in range(100):  # the name is free once the rows are gone
            answer = self._put(self.ann)
            if answer.status_code == 200:
                break
            time.sleep(0.05)
        self.addCleanup(self.ann.delete, "/api/publishing/booru")
        self.assertEqual(answer.status_code, 200, answer.text)


if __name__ == "__main__":
    unittest.main()
