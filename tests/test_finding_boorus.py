"""Boorus to look at: those of this server, those on its list and those other owners added, but not what is hidden."""
import sqlite3
import unittest
from contextlib import closing

import httpx

from other_servers_support import OtherServersTestCase

DOGS, LAKES = "https://cats.example/b/dogs", "https://lakes.example/b/lake"


class FindingBoorusTests(OtherServersTestCase):
    def setUp(self):
        super().setUp()
        self._publish(title="Ann's cats", showAdded=True)
        self._publish(self.client, "server", name="dogs", title="Dogs")
        self._save()
        self._save(self.ann, DOGS)

    def _database(self, statement):
        from app.core import settings

        with closing(sqlite3.connect(settings.database_path)) as database:
            database.execute(statement)
            database.commit()

    def _find(self, person=None):
        found = (person or self.ben).get("/api/boorus/find").json()
        return {kind: [booru["address"] for booru in boorus] for kind, boorus in found.items()}

    def _hide(self, person, address, method="POST", **body):
        answer = person.request(method, "/api/boorus/hidden", json={"address": address, **body})
        if answer.status_code == 200 and method == "POST":
            self.addCleanup(self._hide, person, address, "DELETE", **body)
        return answer

    def test_the_boorus_an_owner_added_are_shown_when_they_say_so(self):
        found = self.ben.get("/api/boorus/find").json()
        self.assertEqual(found, {"here": [], "listed": [], "neighbours": [
            {"address": DOGS, "title": "Dogs", "adult": False, "via": "Ann's cats", "added": False},
        ]})
        self._publish(title="Ann's cats")
        self._forget_answers()
        self.assertEqual(self._find(), {"here": [], "listed": [], "neighbours": []})
        self.assertEqual(self._seen("/boorus/cats/neighbours"), {"boorus": []})
        self._publish(showAdded=True, enabled=False)
        self._gone("/api/public/v1/boorus/cats/neighbours")

    def test_the_listed_boorus_of_this_server_are_found_but_not_ones_own_or_hidden_ones(self):
        self._publish(title="Ann's cats", description="Only cats", listed=True)
        self.asked.clear()
        self.assertEqual(self.client.get("/api/boorus/find").json(), {"listed": [], "neighbours": [], "here": [
            {"address": "/b/cats", "title": "Ann's cats", "note": "Only cats", "adult": False, "added": False},
        ]})
        self.assertEqual(self.asked, [])
        self.assertEqual(self._find(self.ann)["here"], [])

        # Somebody else's list names it by the address of this server.
        named = {"boorus": [{"address": "https://testserver/b/cats", "title": "Cats"}]}
        with self._ask_there(lambda _: httpx.Response(200, json=named)):
            self.assertEqual(self._find(), {"here": ["/b/cats"], "listed": [], "neighbours": []})
            self._hide(self.ben, "/b/cats")
            self.assertEqual(self._find(), {"here": [], "listed": [], "neighbours": []})
        self.assertEqual(self._find(self.client)["here"], ["/b/cats"])
        self._hide(self.client, "/b/cats", everyone=True)
        self.assertEqual(self._find(self.client)["here"], [])
        self._hide(self.client, "/b/cats", "DELETE", everyone=True)
        self._publish(listed=True, enabled=False)
        self.assertEqual(self._find(self.client)["here"], [])

    def test_a_library_somebody_was_invited_to_is_told_to_nobody(self):
        self.client.put("/api/admin/invites", json={"enabled": True})
        self.addCleanup(self.client.put, "/api/admin/invites", json={"enabled": False})
        link = self.ben.post("/api/publishing/invites", json={}).json()["link"]
        self._save(self.ann, link.replace("http://testserver", "https://cats.example"))
        self.assertEqual([booru["address"] for booru in self._seen("/boorus/cats/neighbours")["boorus"]], [DOGS])

    def test_hiding_is_for_oneself_or_by_an_admin_for_everybody(self):
        for address, state in ((LAKES, "listed"), ("https://wait.example/b/a-b", "asked")):
            self._database(
                "INSERT INTO directory_entries (address, origin, title, adult, note, public_key, key_changed, signed_at, state, at)"
                f" VALUES ('{address}', '', 'x', 0, '', '', 0, '2026-01-01', '{state}', '2026-01-01')"
            )
        self.addCleanup(self._database, "DELETE FROM directory_entries")
        self.assertEqual(self.client.get("/api/admin/notices").json()["waitingBoorus"], 1)
        self.assertEqual(self._find(), {"here": [], "listed": [LAKES], "neighbours": [DOGS]})
        self.assertEqual(self._hide(self.ben, f"{LAKES}/").status_code, 200)
        self.assertEqual((self._find()["listed"], self._find(self.ann)["listed"]), ([], [LAKES]))
        self.assertEqual(self._code(self._hide(self.ben, DOGS, everyone=True)), (403, "not_allowed"))
        self.assertEqual(self._find()["neighbours"], [DOGS])
        self._hide(self.client, DOGS, everyone=True)
        self.assertEqual(self.client.get("/api/admin/log").json()["entries"][0]["action"], "booru_hidden")
        self.assertEqual(self._find()["neighbours"], [])
        self.assertEqual(self._code(self._hide(self.ben, DOGS, "DELETE", everyone=True)), (403, "not_allowed"))
        self._hide(self.ben, DOGS, "DELETE")
        self.assertEqual(self._find()["neighbours"], [])
        self.assertEqual(self.client.get("/api/boorus/hidden").json(), {"boorus": [{"address": DOGS, "everyone": True}]})
        self.assertEqual(self.ben.get("/api/boorus/hidden").json(), {"boorus": [{"address": LAKES, "everyone": False}]})

    def test_what_a_neighbour_is_called_is_checked(self):
        said = {"boorus": [
            {"address": "javascript:alert(1)", "title": "a"}, {"address": "https://lakes.example/invite#" + "a" * 32}, "x",
            {"address": LAKES + "/post/1?x", "title": "\u202eLakes", "secret": 1},
        ]}
        with self._ask_there(lambda _: httpx.Response(200, json=said)):
            found = self.ben.get("/api/boorus/find").json()["neighbours"]
        self.assertEqual(found, [{"address": LAKES, "title": "Lakes", "adult": True, "via": "Ann's cats", "added": False}])
        # One whose server does not answer takes nothing from the others.
        with self._ask_there(lambda _: httpx.Response(500)):
            self.assertEqual(self._find(), {"here": [], "listed": [], "neighbours": []})


if __name__ == "__main__":
    unittest.main()
