"""Reporting a post, taking it off the server, and keeping its file from coming back."""
import unittest

from media_files import picture
from server_library_support import ServerLibraryTestCase


class ModerationTests(ServerLibraryTestCase):
    def _remove(self, post, **options):
        return self.client.post(f"/api/admin/posts/{post['id']}/remove", json=options)

    def _report(self, person, post, reason="Not for here"):
        return person.post(f"/api/posts/{post['id']}/report", json={"reason": reason})

    def _reports(self):
        return self.client.get("/api/admin/reports").json()

    def _share(self, person, *names):
        person.put("/api/auth/shares", json={"granteeUsernames": list(names)})
        owner = person.get("/api/auth/me").json()["username"]
        for name in names:
            self.people[name.removeprefix("test-")].put("/api/auth/shares/declined", json={"username": owner, "declined": False})
        self.addCleanup(person.put, "/api/auth/shares", json={"granteeUsernames": []})

    def _files_of(self, *posts):
        from app.core import settings

        names = tuple(post["sha256"] for post in posts)
        folders = (settings.posts_dir, settings.thumbs_dir, settings.cache_dir)
        return [path for folder in folders for path in folder.rglob("*") if path.name.startswith(names)]

    def test_a_report_shows_the_admin_that_one_picture_and_nothing_else(self):
        post, private = self._added(self.ann, tags=["anns_secret_word"], source="https://example.com/ann"), self._added(self.ann)
        self.assertEqual(self._report(self.ben, post).status_code, 404)
        self._share(self.ann, "ben")
        self.assertEqual(self._report(self.ann, post).json()["detail"]["code"], "own_post")
        self.assertEqual(self._report(self.ben, post, " ").status_code, 422)
        self.assertEqual(self._report(self.ben, post).status_code, 200)
        self.assertEqual(self._report(self.ben, post).json()["detail"]["code"], "already_reported")

        (report,) = self._reports()
        notices = self.client.get("/api/admin/notices").json()
        self.assertEqual((notices["openReports"], notices["disk"]["warning"]), (1, None))
        self.assertEqual(self.ben.get("/api/admin/notices").status_code, 403)
        self.assertEqual(
            (report["post"]["id"], report["owner"], report["reportedBy"], report["reason"]),
            (post["id"], "ann", "ben", "Not for here"),
        )
        for secret in ("anns_secret_word", "example.com", post["filename"]):
            self.assertNotIn(secret, str(report))
        file = f"/api/admin/reports/{report['id']}/file"
        self.assertEqual(self.client.get(file).content, self.ann.get(post["contentUrl"]).content)
        for path in (f"/api/posts/{post['id']}", post["contentUrl"], f"/api/posts/{private['id']}"):
            self.assertEqual(self.client.get(path).status_code, 404, path)
        self.assertEqual(self._remove(private).status_code, 404)

        self.assertEqual(self.client.post(f"/api/admin/reports/{report['id']}/dismiss").status_code, 200)
        self.assertEqual((self._reports(), self.client.get(file).status_code), ([], 404))
        self.assertEqual((self._remove(post).status_code, self._sees(self.ann, post)), (404, True))
        self.assertEqual(self._report(self.ben, post).status_code, 409)

    def test_only_admins_take_down_and_block(self):
        post = self._added(self.gallery)
        for method, path in (
            ("GET", "/api/admin/reports"),
            ("GET", "/api/admin/reports/1/file"),
            ("POST", "/api/admin/reports/1/dismiss"),
            ("POST", f"/api/admin/posts/{post['id']}/remove"),
            ("GET", "/api/admin/blocked-files"),
            ("DELETE", f"/api/admin/blocked-files/{post['sha256']}"),
        ):
            answer = self.ann.request(method, path, json={} if method == "POST" else None)
            self.assertEqual(answer.status_code, 403, path)
        self.assertTrue(self._sees(self.ann, post))

    def test_somebody_who_reports_everything_is_slowed_down_and_refused(self):
        from app.library.routes import moderation

        self.addCleanup(moderation._REPORTS._clean_at.clear)
        with self._no_waiting():
            answers = [self._report(self.ben, {"id": 0}).status_code for _ in range(21)]
        self.assertEqual((answers[0], answers[-1]), (404, 429))

    def test_what_an_admin_removes_is_gone_for_good(self):
        self._allow(self.ann)
        self.addCleanup(self._allow, self.ann, False)
        content = picture(next(self.colors))
        size = {"kind": "local", "filename": "a.png", "size": len(content), "library": "server"}
        path = f"/api/upload-jobs/{self.ann.post('/api/upload-jobs', json=size).json()['id']}"
        ready = self.ann.put(f"{path}/content", content=content).json()
        body = {"artifactId": ready["artifacts"][0]["id"], "revision": ready["revision"], "tags": ["removed_word"]}
        self.ann.post(f"{path}/publish", json=body)
        post = self.ann.get(f"/api/posts/{self._wait_for_job(self.ann, path)['resultPostId']}").json()
        self._report(self.ben, post)
        cursor = self.gallery.get("/api/sync/changes?limit=2000").json()["cursor"]
        self.assertTrue(self._files_of(post))

        removed = self._remove(post).json()
        self.assertEqual(removed, {"removed": 1, "otherCopies": 0})
        self.assertEqual((self._files_of(post), self._reports()), ([], []))
        self.assertEqual(self.ann.get(ready["artifacts"][0]["contentUrl"]).status_code, 404)
        for person in (self.ann, self.gallery, self.client):
            self.assertEqual(person.post(f"/api/posts/{post['id']}/restore").status_code, 404)
        self.assertEqual(self.gallery.get("/api/tags/removed_word").json()["usageCount"], 0)
        changes = self.gallery.get(f"/api/sync/changes?since={cursor}").json()["changes"]
        self.assertIn({"type": "post", "op": "delete", "key": post["sha256"]}, changes)
        self.assertEqual(self.client.get("/api/admin/log").json()["entries"][0]["action"], "post_removed")
        self._added(self.ann, content, library="server")  # not blocked, so it may come back

    def test_a_post_its_owner_has_deleted_can_still_be_removed(self):
        private, unreported = self._added(self.ann), self._added(self.ann)
        shown = self._added(self.gallery)
        self._share(self.ann, "ben")
        self._report(self.ben, private)
        for person, post in ((self.ann, private), (self.ann, unreported), (self.gallery, shown)):
            person.delete(f"/api/posts/{post['id']}")
        self.assertEqual(self._remove(unreported).status_code, 404)
        for post in (private, shown):
            self.assertTrue(self._files_of(post))
            self.assertEqual(self._remove(post).json(), {"removed": 1, "otherCopies": 0})
            self.assertEqual(self._files_of(post), [])
        self.assertEqual(self.ann.post(f"/api/posts/{private['id']}/restore").status_code, 404)

    def test_a_blocked_file_is_refused_for_everybody_and_everywhere(self):
        photo = self._photo("Anns bench")
        private, deleted = self._added(self.ann, photo), self._added(self.ben, photo)
        self.ben.delete(f"/api/posts/{deleted['id']}")
        shown = self._added(self.client, photo, library="server")
        self._report(self.ann, shown, "It is me")
        self.assertEqual(self._remove(shown, block=True).json(), {"removed": 1, "otherCopies": 2})
        self.assertTrue(self._sees(self.ann, private))
        (blocked,) = self.client.get("/api/admin/blocked-files").json()
        self.assertEqual(
            (blocked["sha256"], blocked["blockedBy"], blocked["reason"]), (shown["sha256"], "test-admin", "It is me")
        )

        # Both what was sent and what became of it, on every way in, and back in.
        for person, library in ((self.ben, "mine"), (self.client, "server"), (self.gallery, "mine")):
            for how, add in self._every_way_to_add(person, content=photo):
                self.assertEqual(add(library=library), (None, "file_blocked"), (library, how))
        self.assertEqual(self._refusal(self.ben.post(f"/api/posts/{deleted['id']}/restore")), "file_blocked")
        self._allow(self.ann)
        self.addCleanup(self._allow, self.ann, False)
        moved = self.ann.post("/api/posts/to-server-library", json={"postIds": [private["id"]]}).json()
        self.assertEqual(moved["skipped"], [{"postId": private["id"], "reason": "file_blocked"}])

        # And out of the libraries that have it, when the admin says so.
        again = self._added(self.gallery)
        self._share(self.ann, "test-admin")
        self.assertEqual(self._remove(private, everywhere=True).json(), {"removed": 2, "otherCopies": 1})
        self.assertEqual((self._files_of(private, deleted), self._sees(self.ann, private)), ([], False))
        self.assertTrue(self._sees(self.ann, again))

        self.assertEqual(self.client.delete(f"/api/admin/blocked-files/{shown['sha256']}").status_code, 200)
        self.assertEqual(self.client.get("/api/admin/blocked-files").json(), [])
        self._added(self.ben, photo)
        actions = [entry["action"] for entry in self.client.get("/api/admin/log").json()["entries"]]
        self.assertEqual(actions[:4], ["file_unblocked", "post_removed", "file_blocked", "post_removed"])


if __name__ == "__main__":
    unittest.main()
