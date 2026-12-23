"""A server's list of boorus: applying to be on it, what is not believed, and who decides."""
import importlib.util
import json
import unittest
from datetime import datetime, timedelta, timezone

import httpx

from other_servers_support import CATS, OtherServersTestCase
from publishing_support import API

HERE = "https://testserver"


@unittest.skipUnless(importlib.util.find_spec("cryptography"), "The cryptography package is not installed")
class DirectoryTests(OtherServersTestCase):
    """This server applies to itself. As cats.example it is another one, with the same key unless a test says otherwise."""

    def setUp(self):
        super().setUp()
        self._publish(title="Ann's cats")
        self._take(True)
        self.addCleanup(self._take, False)

    def tearDown(self):
        import sqlite3
        from contextlib import closing

        from app.core import settings

        with closing(sqlite3.connect(settings.database_path)) as database:
            database.execute("DELETE FROM directory_entries")
            database.commit()

    def _forget_visitors(self):
        from app.publishing.routes import directory

        super()._forget_visitors()
        for limit in (directory._APPLICATIONS, directory._ALL_APPLICATIONS, directory._SENT):
            limit._clean_at.clear()

    def _take(self, taking):
        answer = self.client.put("/api/admin/directory", json={"taking": taking})
        self.assertEqual((answer.status_code, answer.json()), (200, {"taking": taking, "address": HERE}))

    def _apply(self, person=None, **body):
        return (person or self.ann).post("/api/publishing/applications", json={"server": "testserver", "note": "Cats only", **body})

    def _entries(self):
        return self.client.get("/api/admin/directory/entries").json()

    def _decide(self, state):
        (entry,) = self._entries()
        answer = self.client.post(f"/api/admin/directory/entries/{entry['id']}", json={"state": state})
        self.assertEqual(answer.status_code, 200, answer.text)

    def _listed(self):
        return self._seen("/directory")["boorus"]

    def _key(self):
        """A key of another server: ``sign(message) -> signature`` and its public half."""
        import base64

        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        key = Ed25519PrivateKey.generate()
        text = lambda data: base64.b64encode(data).decode()  # noqa: E731
        return lambda message: text(key.sign(message.encode())), text(key.public_key().public_bytes_raw())

    def _send(self, key, signed=None, **said):
        """An application for CATS, signed with this key; returns the answer's status and code."""
        sign, public_key = key
        message = json.dumps({
            "purpose": "nekobooru: put this booru on your list", "to": HERE, "booru": CATS, "note": "Hello",
            "at": datetime.now(timezone.utc).isoformat(), **said,
        })
        answer = self.stranger.post(f"{API}/directory/applications", json={
            "message": message, "signature": sign(signed or message), "publicKey": public_key,
        })
        return answer.status_code, "" if answer.status_code == 200 else answer.json()["detail"]["code"]

    def _there(self, public_key):
        """cats.example answers with this key and a booru."""
        def answer(request):
            says = {"publicKey": public_key} if request.url.path.endswith("/server") else {"title": "Cats", "adult": True}
            return httpx.Response(200, json=says)

        return self._ask_there(answer)

    def test_a_booru_is_listed_once_an_admin_says_so(self):
        self.assertEqual(self._apply().status_code, 200)
        self.assertEqual(self._code(self._apply()), (409, "already_asked"))
        (entry,) = self._entries()
        self.assertEqual(
            (entry["address"], entry["title"], entry["note"], entry["state"], entry["keyChanged"], entry["decidedBy"]),
            (f"{HERE}/b/cats", "Ann's cats", "Cats only", "asked", False, None),
        )
        self.assertEqual(self._listed(), [])
        self._decide("listed")
        self.assertEqual(self._listed(), [{"address": f"{HERE}/b/cats", "title": "Ann's cats", "note": "Cats only", "adult": False}])
        self.assertEqual(self._code(self._apply()), (409, "already_listed"))
        self._decide("removed")
        self.assertEqual((self._listed(), self._code(self._apply())), ([], (409, "turned_down")))
        log = [(each["action"], each["about"]) for each in self.client.get("/api/admin/log").json()["entries"][:2]]
        self.assertEqual(log, [("booru_taken_off_list", f"{HERE}/b/cats"), ("booru_listed", f"{HERE}/b/cats")])

    def test_only_admins_see_and_decide_applications(self):
        self._apply()
        (entry,) = self._entries()
        for person, status in ((self.ann, 403), (self.stranger, 401)):
            for method, path, body in (
                ("GET", "/api/admin/directory", None), ("PUT", "/api/admin/directory", {"taking": False}),
                ("GET", "/api/admin/directory/entries", None),
                ("POST", f"/api/admin/directory/entries/{entry['id']}", {"state": "listed"}),
            ):
                self.assertEqual(person.request(method, path, json=body).status_code, status)
        self.assertEqual(self._entries(), [entry])
        self.assertEqual(self._apply(self.stranger).status_code, 401)
        self.assertEqual(self._code(self._apply(library="server")), (403, "not_allowed"))
        self._take(False)
        self.assertEqual(self._code(self._apply()), (409, "not_taking"))
        self._publish(enabled=False)
        self.assertEqual(self._code(self._apply()), (409, "booru_closed"))

    def test_an_application_that_proves_nothing_is_dropped(self):
        mine, theirs = self._key(), self._key()
        refused = (422, "application_refused")
        with self._there(theirs[1]):
            # Its own key says nothing about an address that answers with another.
            self.assertEqual(self._send(mine), refused)
            self.asked.clear()
            minutes = lambda count: (datetime.now(timezone.utc) + timedelta(minutes=count)).isoformat()  # noqa: E731
            for wrong in (
                {"signed": "something else"}, {"to": "https://other.example"}, {"to": None}, {"purpose": "to say hello"},
                {"at": minutes(-20)}, {"at": minutes(20)}, {"at": "now"}, {"booru": "https://cats.example/"}, {"note": ["x"]},
                {"note": "\ud800", "at": 1},
            ):
                self._forget_visitors()
                self.assertEqual(self._send(theirs, **wrong), refused, wrong)
            self.assertEqual((self.asked, self._entries()), ([], []))  # nobody was asked anything for these

            # The same one is not taken twice, whatever was decided about it.
            at = datetime.now(timezone.utc).isoformat()
            self.assertEqual(self._send(theirs, at=at), (200, ""))
            self.assertEqual(self._send(theirs, at=at), refused)
            self._decide("refused")
            self.assertEqual(self._send(theirs, at=at), refused)
            self.assertEqual(self._send(theirs), (403, "turned_down"))
        self.assertEqual([(entry["state"], entry["note"], entry["adult"]) for entry in self._entries()], [("refused", "Hello", True)])

    def test_another_key_at_a_known_address_waits_for_the_admin(self):
        before, after = self._key(), self._key()
        with self._there(before[1]):
            self._send(before)
            self._decide("listed")
            self.assertEqual(self._send(after), (422, "application_refused"))
            self.assertEqual(len(self._listed()), 1)
        with self._there(after[1]):
            self.assertEqual(self._send(after), (200, ""))
            (entry,) = self._entries()
            self.assertEqual((entry["state"], entry["keyChanged"], self._listed()), ("asked", True, []))
            self._decide("listed")
            self.assertEqual((self._entries()[0]["keyChanged"], len(self._listed())), (False, 1))

    def test_a_stranger_cannot_have_this_server_ask_around_without_end(self):
        key = self._key()
        with self._there(key[1]):
            codes = [self._send(key, booru=f"https://cats.example/b/cats-{number}") for number in range(11)]
        self.assertEqual(codes, [(200, "")] * 5 + [(409, "too_many_waiting")] * 5 + [(429, "too_many_attempts")])


if __name__ == "__main__":
    unittest.main()
