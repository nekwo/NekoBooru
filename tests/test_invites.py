"""Inviting somebody on another server to a whole library, and everything that ends it."""
import json
import unittest
from concurrent.futures import ThreadPoolExecutor

from other_servers_support import OtherServersTestCase
from publishing_support import API


class InviteTests(OtherServersTestCase):
    def setUp(self):
        super().setUp()
        self._allow_invites(True)
        self.addCleanup(self._allow_invites, False)

    def _forget_visitors(self):
        from app.publishing.routes import shared

        super()._forget_visitors()
        for limit in (shared._SEARCHES, shared._PICTURES, shared._REFUSED):
            limit._clean_at.clear()

    def _allow_invites(self, enabled):
        self.assertEqual(self.client.put("/api/admin/invites", json={"enabled": enabled}).status_code, 200)

    def _invite(self, person=None, library="mine", **body):
        """The invite and its link, as the other server is reached at."""
        person = person or self.ann
        made = person.post(f"/api/publishing/invites?library={library}", json=body)
        self.assertEqual(made.status_code, 200, made.text)
        self.addCleanup(person.delete, f"/api/publishing/invites/{made.json()['id']}")
        address, _, code = made.json()["link"].partition("#")
        self.assertEqual(address, "http://testserver/invite")
        return made.json(), f"https://cats.example/invite#{code}"

    def _redeem(self, link):
        return self.stranger.post(f"{API}/invites/redeem", json={"code": link.partition("#")[2]})

    def _guest(self, link):
        """What the token opens: (path) -> the answer."""
        given = self._redeem(link)
        self.assertEqual(given.status_code, 200, given.text)
        headers = {"Authorization": f"Bearer {given.json()['token']}"}
        return lambda path="": self.stranger.get(f"{API}/shared{path}", headers=headers)

    def test_a_friend_adds_a_whole_library_by_its_link_and_loses_it_when_it_is_taken_back(self):
        photo = self._added(self.ann, self._photo("The garden"), tags=["never_public"], safety="unsafe")
        invite, link = self._invite(label="Ben", days=3)
        self.assertEqual((invite["label"], invite["redeemedAt"]), ("Ben", None))

        shown = self.ben.post("/api/boorus/preview", json={"address": link}).json()
        self.assertEqual((shown["private"], shown["posts"], shown["samples"]), (True, None, []))
        saved = self._save(address=link)  # looking first did not use it up
        self.assertEqual((saved["private"], saved["adult"], saved["title"]), (True, True, "Library of ann"))
        booru = f"/api/boorus/{saved['id']}"
        (post,) = self.ben.get(f"{booru}/posts?q=never_public").json()["posts"]
        self.assertEqual(self.ben.get(f"{booru}/tags?q=never").json()["tags"][0]["count"], 1)
        self.assertEqual(self.ben.get(post["thumbUrl"]).status_code, 200)
        file = self.ben.get(post["fileUrl"])
        self.assertEqual((post["id"], file.status_code), (photo["id"], 200))
        self.assertNotIn(b"The garden", file.content)

        (listed,) = self.ann.get("/api/publishing/invites").json()["invites"]
        self.assertTrue(listed["redeemedAt"] and listed["lastUsedAt"])
        code, token = link.partition("#")[2], self._token_of(saved)
        said = [self.ann.get("/api/publishing/invites").text, *(self.ben.get(path).text for path in ("/api/boorus", f"{booru}/posts"))]
        for secret in (code, token):
            self.assertNotIn(secret, json.dumps([saved, shown, *said]))
        self.assertNotIn(token, [str(request.url) for request in self.asked])

        self.ann.delete(f"/api/publishing/invites/{invite['id']}")
        self.assertEqual(self._code(self.ben.get(f"{booru}/posts?q=other")), (404, "booru_gone"))
        self.assertEqual(self._code(self.ben.post("/api/boorus", json={"address": link})), (404, "booru_gone"))

    def _token_of(self, saved):
        import sqlite3
        from contextlib import closing

        from app.core import settings

        with closing(sqlite3.connect(settings.database_path)) as database:
            (token,) = database.execute("SELECT token FROM saved_boorus WHERE id = ?", (saved["id"],)).fetchone()
            hashes = str(database.execute("SELECT * FROM booru_grants").fetchall())
        self.assertNotIn(token, hashes)
        return token

    def test_an_invite_works_once_and_not_after_its_time(self):
        import sqlite3
        from contextlib import closing

        from app.core import settings

        _, link = self._invite()
        with ThreadPoolExecutor(4) as at_once:
            answers = list(at_once.map(lambda _: self._redeem(link).status_code, range(4)))
        self.assertEqual(sorted(answers), [200, 404, 404, 404])
        late, link = self._invite(days=1)
        with closing(sqlite3.connect(settings.database_path)) as database:
            database.execute("UPDATE booru_grants SET expires_at = '2026-01-01 00:00:00.000000' WHERE id = ?", (late["id"],))
            database.commit()
        for wrong in (link, "#", "#" + "a" * 32):
            self.assertEqual(self._redeem(wrong).status_code, 404)

    def test_everything_that_ends_a_grant_ends_it_with_the_next_request(self):
        post = self._added(self.ann)
        paths = ("", "/posts", f"/posts/{post['id']}", "/tags?q=a", f"/media/thumbs/{post['sha256']}.jpg", f"/media/posts/{post['sha256']}.png")
        invite, link = self._invite()
        guest = self._guest(link)

        def opens():
            statuses = {guest(path).status_code for path in paths}
            self.assertEqual(len(statuses), 1)
            return statuses == {200}

        self.assertTrue(opens())
        for path in paths[4:]:
            self.assertIn("private", guest(path).headers["cache-control"])
        _, unused = self._invite()
        self._allow_invites(False)
        self.assertFalse(opens())
        self.assertEqual(self._redeem(unused).status_code, 404)
        self.assertEqual(self._code(self.ann.post("/api/publishing/invites", json={})), (403, "invites_off"))
        self.assertFalse(self.ann.get("/api/auth/me").json()["mayInvite"])
        self._allow_invites(True)
        self.assertTrue(opens())
        # Its library becomes the admins' to offer, and hers again.
        self._choose("ann")
        self.assertFalse(opens())
        self._choose("gallery")
        self.assertTrue(opens())
        for active in (False, True):
            self.client.patch(f"/api/auth/users/{self.ann.user_id}", json={"isActive": active})
            self.assertEqual(opens(), active)
        self._sign_in("ann")
        self.assertEqual(self.ben.delete(f"/api/publishing/invites/{invite['id']}").status_code, 404)
        self.assertTrue(opens())
        self.assertEqual(self.ann.delete(f"/api/publishing/invites/{invite['id']}").status_code, 200)
        self.assertFalse(opens())
        for headers in ({}, {"Authorization": "Bearer "}, {"Authorization": "Bearer x"}):
            self.assertEqual(self.stranger.get(f"{API}/shared", headers=headers).status_code, 404)
        self.assertEqual(self.ann.get(f"{API}/shared").status_code, 404)  # her session is not read here

    def test_only_an_admin_turns_invites_on_and_invites_to_the_server_library(self):
        self.assertEqual(self.ann.put("/api/admin/invites", json={"enabled": True}).status_code, 403)
        for person, library in ((self.ann, "server"), (self.gallery, "mine"), (self.gallery, "server")):
            for asked in (person.get, person.post):
                answer = asked(f"/api/publishing/invites?library={library}", **({"json": {}} if asked == person.post else {}))
                self.assertEqual(self._code(answer), (403, "not_allowed"))
        self.assertEqual(self.stranger.post("/api/publishing/invites", json={}).status_code, 401)
        post = self._added(self.gallery)
        self._added(self.ann)
        invite, link = self._invite(self.client, "server")
        guest = self._guest(link)
        self.assertEqual([each["id"] for each in guest("/posts").json()["posts"]], [post["id"]])
        for person, status, left in ((self.gallery, 404, 200), (self.client, 200, 404)):
            self.assertEqual(person.delete(f"/api/publishing/invites/{invite['id']}").status_code, status)
            self.assertEqual(guest().status_code, left)
        log = [entry["action"] for entry in self.client.get("/api/admin/log").json()["entries"][:2]]
        self.assertEqual(log, ["server_library_invite_removed", "server_library_invite_made"])

    def test_one_guest_cannot_ask_without_end(self):
        from unittest.mock import patch

        from app.publishing.routes import shared

        one, other = self._guest(self._invite()[1]), self._guest(self._invite()[1])
        with patch.multiple(shared._SEARCHES, _allowed=3, _forget_every=60):
            self.assertEqual([one("/posts").status_code for _ in range(4)], [200] * 3 + [429])
            self.assertEqual(other("/posts").status_code, 200)


if __name__ == "__main__":
    unittest.main()
