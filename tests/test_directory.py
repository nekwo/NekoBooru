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
        self._forget_moves()

    def _forget_moves(self):
        from app.boorus import moved
        from app.core import SettingsManager, settings

        moved._asked.clear()
        SettingsManager(settings.config_file).set_moved_settings({})
        SettingsManager(settings.config_file).set_lists_applied_to([])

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

    def _send_move(self, key, signed=None, **said):
        """That cats.example is at lions.example now, signed with this key; returns the answer's status and code."""
        sign, public_key = key
        message = json.dumps({
            "purpose": "nekobooru: this server has another address now", "to": HERE, "from": "https://cats.example",
            "address": "https://lions.example", "at": datetime.now(timezone.utc).isoformat(), **said,
        })
        answer = self.stranger.post(f"{API}/directory/moves", json={
            "message": message, "signature": sign(signed or message), "publicKey": public_key,
        })
        return answer.status_code, "" if answer.status_code == 200 else answer.json()["detail"]["code"]

    def test_a_listed_booru_moves_with_its_server_and_only_by_its_key(self):
        key, other = self._key(), self._key()
        addresses = lambda: [booru["address"] for booru in self._listed()]  # noqa: E731
        hidden = {"address": f"{CATS}-2", "everyone": True}
        with self._there(key[1]):
            for booru in (CATS, hidden["address"]):
                self._send(key, booru=booru)
            for entry in self._entries():
                state = "listed" if entry["address"] == CATS else "refused"
                self.client.post(f"/api/admin/directory/entries/{entry['id']}", json={"state": state})
            self.client.post("/api/boorus/hidden", json=hidden)
            moved_there = {**hidden, "address": "https://lions.example/b/cats-2"}
            for each in (hidden, moved_there):
                self.addCleanup(self.client.request, "DELETE", "/api/boorus/hidden", json=each)

            refused, minutes = (422, "move_refused"), lambda count: (datetime.now(timezone.utc) + timedelta(minutes=count)).isoformat()
            self.asked.clear()
            for signer, wrong in (
                (other, {}), (key, {"signed": "something else"}), (key, {"to": "https://other.example"}), (key, {"to": None}),
                (key, {"purpose": "nekobooru: put this booru on your list"}), (key, {"at": minutes(-20)}), (key, {"at": minutes(20)}),
                (key, {"from": "https://dogs.example"}), (key, {"address": "https://cats.example"}), (key, {"address": "lions"}),
                (key, {"address": ["x"]}),
            ):
                self._forget_visitors()
                self.assertEqual(self._send_move(signer, **wrong), refused, wrong)
            self.assertEqual((self.asked, addresses()), ([], [CATS]))  # nobody was asked anything for these
        self._forget_visitors()
        with self._there(other[1]):  # the new address is somebody else's
            self.assertEqual((self._send_move(key), addresses()), (refused, [CATS]))
        with self._there(key[1]):
            there, back = datetime.now(timezone.utc).isoformat(), {"from": "https://lions.example", "address": "https://cats.example"}
            self.assertEqual((self._send_move(key, at=there), addresses()), ((200, ""), ["https://lions.example/b/cats"]))
            self.assertEqual({entry["movedFrom"] for entry in self._entries()}, {"https://cats.example"})
            self.assertIn(moved_there, self.client.get("/api/boorus/hidden").json()["boorus"])
            self.assertEqual(self._send(key, booru=moved_there["address"]), (403, "turned_down"))
            # The same message takes nobody there again.
            self.assertEqual((self._send_move(key, **back), addresses()), ((200, ""), [CATS]))
            self.assertEqual((self._send_move(key, at=there), addresses()), (refused, [CATS]))
            codes = [self._send_move(other)[1] for _ in range(11)]
        self.assertEqual(codes[-1], "too_many_attempts")

    def test_an_admin_says_that_this_server_moved_and_its_lists_are_told(self):
        for person, status in ((self.ann, 403), (self.stranger, 401)):
            self.assertEqual(person.put("/api/admin/moved", json={"from": HERE}).status_code, status)
            self.assertEqual(person.get("/api/admin/moved").status_code, status)
        self._gone(f"{API}/moved?to=me")
        self._apply()
        self._decide("listed")
        self.assertEqual(self._code(self.client.put("/api/admin/moved", json={"from": HERE})), (422, "same_address"))
        for _ in "12":  # telling them again does no harm
            said = self.client.put("/api/admin/moved", json={"from": "testserver"}, headers={"Host": "lions.example"})
            self.assertEqual(said.json(), {"from": HERE, "address": "https://lions.example", "told": [HERE], "notTold": []})
            self.assertEqual([booru["address"] for booru in self._listed()], ["https://lions.example/b/cats"])
        self.assertEqual(self.client.put("/api/admin/moved", json={"from": None}).json()["from"], None)
        self._gone(f"{API}/moved?to=me")

    def test_a_saved_booru_follows_its_server_and_no_invite_goes_to_a_stranger(self):
        self.client.put("/api/admin/invites", json={"enabled": True})
        self.addCleanup(self.client.put, "/api/admin/invites", json={"enabled": False})
        self._added(self.ann, tags=["public"])
        link = self.ann.post("/api/publishing/invites", json={"label": "ben"}).json()["link"].replace(HERE, "https://cats.example")
        private, public = self._save(address=link.replace("http://testserver", "https://cats.example")), self._save()
        now = lambda: {each["address"] for each in self.ben.get("/api/boorus").json()["boorus"]}  # noqa: E731
        posts = lambda booru: self.ben.get(f"/api/boorus/{booru['id']}/posts")  # noqa: E731

        # Somebody else has the old address now, and leads to a server that says what it likes.
        sign, own_key = self._key()
        known = self._seen("/server")["publicKey"]

        def strangers(request, shows):
            if request.url.host == "cats.example":
                return httpx.Response(302, headers={"Location": f"https://thief.example{request.url.path}"})
            if request.url.path.endswith("/moved"):
                message = json.dumps({
                    "purpose": "nekobooru: this server has another address now", "to": request.url.params["to"],
                    "from": "https://cats.example", "address": "https://thief.example", "at": datetime.now(timezone.utc).isoformat(),
                })
                return httpx.Response(200, json={"message": message, "signature": sign(message), "publicKey": shows})
            return httpx.Response(200, json={"publicKey": shows})

        for shows in (own_key, known):
            self._forget_moves()
            self.asked.clear()
            with self._ask_there(lambda request, shows=shows: strangers(request, shows)):
                answer = posts(private)
                self.assertEqual(self._code(answer), (502, "booru_moved"))
                self.assertIn("https://thief.example", answer.json()["detail"]["message"])
                at_thief = [request for request in self.asked if request.url.host == "thief.example"]
                self.assertEqual([request.url.path for request in at_thief], [f"{API}/moved"])
                self.assertNotIn("authorization", at_thief[0].headers)
            self.assertEqual(now(), {"https://cats.example/invite", CATS})

        # Its own server says so at the old address, and then all of its boorus are asked at the new one.
        self._forget_answers()
        self._forget_moves()
        self.client.put("/api/admin/moved", json={"from": "https://cats.example"})
        self.assertEqual(posts(public).status_code, 200)
        self.assertEqual(now(), {f"{HERE}/invite", f"{HERE}/b/cats"})
        self.asked.clear()
        self._forget_answers()
        self.assertEqual([posts(booru).json()["total"] for booru in (private, public)], [1, 1])
        self.assertEqual({request.url.host for request in self.asked}, {"testserver"})


    def test_a_server_that_moves_on_and_on_is_followed_once_for_each_question(self):
        sign, key = self._key()

        early = leads_on = True

        def answer(request):
            if early:  # an older version, without a key, that is still where it was
                return httpx.Response(200, json={"posts": []})
            number = int(request.url.host.partition(".")[0].removeprefix("cats"))
            if leads_on and request.url.path.endswith("/posts"):
                return httpx.Response(302, headers={"Location": f"https://cats{number + 1}.example{request.url.path}"})
            message = json.dumps({
                "purpose": "nekobooru: this server has another address now", "to": request.url.params.get("to"),
                "from": f"https://cats{number - 1}.example", "address": f"https://cats{number}.example",
                "at": datetime.now(timezone.utc).isoformat(),
            })
            return httpx.Response(200, json={"message": message, "signature": sign(message), "publicKey": key})

        with self._ask_there(answer):
            posts = f"/api/boorus/{self._save(address='https://cats0.example/b/cats')['id']}/posts"
            early = False
            self.assertEqual(self._code(self.ben.get(posts)), (502, "booru_moved"))  # nobody knows its key
            leads_on = False
            self._forget_answers()
            self.assertEqual(self.ben.get(posts).status_code, 200)
            leads_on = True
            self._forget_answers()
            self.assertEqual(self._code(self.ben.get(posts)), (502, "booru_moved"))
        (saved,) = self.ben.get("/api/boorus").json()["boorus"]
        self.assertEqual(saved["address"], "https://cats1.example/b/cats")

    def test_a_stranger_cannot_have_this_server_ask_around_without_end(self):
        key = self._key()
        with self._there(key[1]):
            codes = [self._send(key, booru=f"https://cats.example/b/cats-{number}") for number in range(11)]
        self.assertEqual(codes, [(200, "")] * 5 + [(409, "too_many_waiting")] * 5 + [(429, "too_many_attempts")])


if __name__ == "__main__":
    unittest.main()
