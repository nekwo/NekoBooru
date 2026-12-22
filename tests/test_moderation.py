"""Reporting a post to the admins."""
import unittest

from server_library_support import ServerLibraryTestCase


class ModerationTests(ServerLibraryTestCase):
    def _report(self, person, post, reason="Not for here"):
        return person.post(f"/api/posts/{post['id']}/report", json={"reason": reason})

    def _reports(self):
        return self.client.get("/api/admin/reports").json()

    def _share(self, person, *names):
        person.put("/api/auth/shares", json={"granteeUsernames": list(names)})
        self.addCleanup(person.put, "/api/auth/shares", json={"granteeUsernames": []})

    def test_a_report_shows_the_admin_that_one_picture_and_nothing_else(self):
        post, private = self._added(self.ann, tags=["anns_secret_word"], source="https://example.com/ann"), self._added(self.ann)
        self.assertEqual(self._report(self.ben, post).status_code, 404)
        self._share(self.ann, "ben")
        self.assertEqual(self._report(self.ann, post).json()["detail"]["code"], "own_post")
        self.assertEqual(self._report(self.ben, post, " ").status_code, 422)
        self.assertEqual(self._report(self.ben, post).status_code, 200)
        self.assertEqual(self._report(self.ben, post).json()["detail"]["code"], "already_reported")

        (report,) = self._reports()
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

        self.assertEqual(self.client.post(f"/api/admin/reports/{report['id']}/dismiss").status_code, 200)
        self.assertEqual((self._reports(), self.client.get(file).status_code), ([], 404))
        self.assertEqual(self._report(self.ben, post).status_code, 409)

    def test_only_admins_see_and_close_reports(self):
        for method, path in (
            ("GET", "/api/admin/reports"),
            ("GET", "/api/admin/reports/1/file"),
            ("POST", "/api/admin/reports/1/dismiss"),
        ):
            answer = self.ann.request(method, path, json={} if method == "POST" else None)
            self.assertEqual(answer.status_code, 403, path)

    def test_somebody_who_reports_everything_is_slowed_down_and_refused(self):
        from app.library.routes import moderation

        self.addCleanup(moderation._REPORTS._clean_at.clear)
        with self._no_waiting():
            answers = [self._report(self.ben, {"id": 0}).status_code for _ in range(21)]
        self.assertEqual((answers[0], answers[-1]), (404, 429))


if __name__ == "__main__":
    unittest.main()
