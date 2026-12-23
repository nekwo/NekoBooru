"""Making an account without an admin: only when the server allows it, and never more than a plain one."""
from __future__ import annotations

import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from test_sign_in import ADMIN, ServerTestCase, clock


class SignUpTests(ServerTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        assert cls.server.post("/api/auth/bootstrap-admin", json=ADMIN).status_code == 200

    def setUp(self):
        # For the whole test: people who sign up at once would each put back what another had set.
        quick_passwords = patch("app.accounts.passwords._PBKDF2_ITERATIONS", 1)
        quick_passwords.start()
        self.addCleanup(quick_passwords.stop)

    def let_people_sign_up(self, mode: str) -> None:
        chosen = self.server.put("/api/admin/sign-up", json={"mode": mode, "newAccounts": {"storageLimit": 10**9}})
        self.assertEqual(chosen.status_code, 200, chosen.text)
        self.addCleanup(self.server.put, "/api/admin/sign-up", json={"mode": "off", "newAccounts": {"storageLimit": None}})

    def code(self, **limits) -> dict:
        made = self.server.post("/api/admin/sign-up-codes", json={"label": "friends", **limits})
        self.assertEqual(made.status_code, 200, made.text)
        return made.json()

    def sign_up(self, name: str, address: str, **more):
        """Their browser and what it was told."""
        browser = self.visitor(address)
        answer = browser.post("/api/auth/sign-up", json={"username": name, "password": "a long password", **more})
        return browser, answer.status_code, (answer.json().get("detail") or {}).get("code")

    def test_nobody_signs_up_while_it_is_off(self):
        self.assertEqual(self.server.get("/api/auth/status").json()["signUp"], "off")
        code = self.code()["code"]
        self.assertEqual(self.sign_up("too-early", "192.0.2.50", code=code)[1:], (403, "sign_up_off"))

    def test_an_open_server_makes_a_standard_account_and_signs_it_in(self):
        self.let_people_sign_up("open")
        self.assertEqual(self.visitor().get("/api/auth/status").json()["signUp"], "open")
        browser, status, _ = self.sign_up("newcomer", "192.0.2.51", isAdmin=True)
        self.assertEqual(status, 200)
        me = browser.get("/api/auth/me").json()
        self.assertEqual((me["username"], me["isAdmin"]), ("newcomer", False))

        self.assertEqual(self.sign_up("Newcomer", "192.0.2.52")[1:], (409, "username_taken"))
        self.assertEqual(self.sign_up("short", "192.0.2.52", password="short")[1:], (422, "password_too_short"))

    def test_a_code_opens_only_as_often_and_as_long_as_it_says(self):
        self.let_people_sign_up("code")
        once = self.code(uses=1)
        self.assertEqual((once["usesLeft"], once["expiresAt"]), (1, None))
        self.assertEqual(self.sign_up("no-code", "192.0.2.53")[1:], (403, "sign_up_code_wrong"))
        self.assertEqual(self.sign_up("guesser", "192.0.2.53", code="0" * 20)[1:], (403, "sign_up_code_wrong"))
        # A name that is taken does not cost the use.
        self.assertEqual(self.sign_up("ADMIN", "192.0.2.53", code=once["code"])[1:], (409, "username_taken"))
        self.assertEqual(self.sign_up("invited", "192.0.2.53", code=once["code"])[1], 200)
        self.assertEqual(self.sign_up("one-more", "192.0.2.53", code=once["code"])[1:], (403, "sign_up_code_wrong"))

        listed = next(row for row in self.server.get("/api/admin/sign-up-codes").json() if row["id"] == once["id"])
        self.assertEqual((listed["usesLeft"], "code" in listed), (0, False))

        withdrawn, late = self.code(), self.code(days=1)
        self.assertEqual(self.server.delete(f"/api/admin/sign-up-codes/{withdrawn['id']}").status_code, 200)
        self.assertEqual(self.sign_up("uninvited", "192.0.2.54", code=withdrawn["code"])[1:], (403, "sign_up_code_wrong"))
        from datetime import datetime, timedelta

        with patch("app.accounts.sign_up.datetime") as later:
            later.utcnow.return_value = datetime.utcnow() + timedelta(days=1, seconds=1)
            self.assertEqual(self.sign_up("late", "192.0.2.54", code=late["code"])[1:], (403, "sign_up_code_wrong"))

    def test_two_people_at_once_do_not_both_take_the_last_use(self):
        self.let_people_sign_up("code")
        code = self.code(uses=1)["code"]
        with ThreadPoolExecutor(4) as people:
            answers = people.map(lambda n: self.sign_up(f"at-once-{n}", f"192.0.2.6{n}", code=code)[1], range(4))
            self.assertEqual(sorted(answers), [200, 403, 403, 403])

    def test_one_address_can_neither_try_names_nor_make_accounts_without_end(self):
        self.let_people_sign_up("open")
        with clock():
            answers = [self.sign_up(name, "198.51.100.70")[1] for name in ["admin"] * 5 + [f"many-{n}" for n in range(7)]]
            self.assertEqual(answers, [409] * 5 + [200] * 5 + [429] * 2)
            self.assertEqual(self.sign_up("someone-else", "198.51.100.71")[1], 200)

    def test_a_new_account_starts_with_what_the_admins_chose(self):
        usual = {"browseBoorus": True, "downloadLinks": True, "useAi": True, "addToServerLibrary": False}
        self.assertEqual(
            self.server.get("/api/admin/sign-up").json(),
            {"mode": "off", "newAccounts": {"storageLimit": None, "permissions": usual}},
        )
        chosen = {"storageLimit": 5000, "permissions": {**usual, "useAi": False, "addToServerLibrary": True}}
        answer = self.server.put("/api/admin/sign-up", json={"mode": "open", "newAccounts": chosen})
        self.assertEqual(answer.json(), {"mode": "open", "newAccounts": chosen})
        self.addCleanup(self.server.put, "/api/admin/sign-up", json={
            "mode": "off", "newAccounts": {"storageLimit": None, "permissions": usual},
        })
        log = [(entry["action"], entry["about"]) for entry in self.server.get("/api/admin/log").json()["entries"][:4]]
        self.assertEqual(sorted(log), [
            ("account_may_changed", "new accounts: addToServerLibrary allowed"),
            ("account_may_changed", "new accounts: useAi not allowed"),
            ("sign_up_mode_set", "open"),
            ("storage_limit_set", "new accounts: 5000 bytes"),
        ])

        self.assertEqual(self.sign_up("starting", "192.0.2.80")[1], 200)
        for name, is_admin in (("added", False), ("added-admin", True)):
            made = {"username": name, "password": "a long password", "isAdmin": is_admin}
            self.assertEqual(self.server.post("/api/auth/users", json=made).status_code, 200)
        accounts = {user["username"]: user for user in self.server.get("/api/auth/users").json()}
        for name in ("starting", "added"):
            self.assertEqual((accounts[name]["storageLimit"], accounts[name]["may"]), tuple(chosen.values()), name)
        self.assertEqual((accounts["added-admin"]["storageLimit"], accounts["added-admin"]["may"]), (None, usual))

        # What is left out stays.
        changed = self.server.put("/api/admin/sign-up", json={"newAccounts": {"permissions": {"useAi": True}}}).json()
        self.assertEqual((changed["mode"], changed["newAccounts"]["storageLimit"]), ("open", 5000))
        self.assertEqual(changed["newAccounts"]["permissions"], {**usual, "addToServerLibrary": True})

    def test_strangers_are_only_let_in_with_a_storage_limit(self):
        def choose(**choice):
            answer = self.server.put("/api/admin/sign-up", json=choice)
            return answer.status_code, (answer.json().get("detail") or {}).get("code")

        needed, no_limit = (400, "storage_limit_needed"), {"storageLimit": None}
        self.assertEqual(choose(mode="open"), needed)
        self.assertEqual(self.server.get("/api/admin/sign-up").json()["mode"], "off")
        self.assertEqual(choose(mode="code"), (200, None))
        self.let_people_sign_up("open")
        self.assertEqual(choose(newAccounts=no_limit), needed)
        self.assertEqual(self.server.get("/api/admin/sign-up").json()["newAccounts"]["storageLimit"], 10**9)
        self.assertEqual(choose(mode="off", newAccounts=no_limit), (200, None))

        # Open since before there was a limit to choose: it stays open, and its admins can change the rest.
        from app.core import SettingsManager

        SettingsManager(self.settings.config_file).set_sign_up_settings({"mode": "open"})
        self.assertEqual(self.sign_up("after-the-update", "192.0.2.81")[1], 200)
        self.assertEqual(choose(newAccounts={"permissions": {"useAi": True}}), (200, None))
        self.assertEqual(choose(mode="open", newAccounts={"storageLimit": 5000}), (200, None))

    def test_everyone_can_read_the_terms_once_they_are_shown(self):
        text = "Be kind.\n<b>No bold.</b>"
        reader = self.visitor()

        def shown():
            return reader.get("/api/auth/status").json()["hasTerms"], reader.get("/api/auth/terms").json()["text"]

        self.assertEqual(shown(), (False, None))
        for enabled, seen in ((False, (False, None)), (True, (True, text))):
            saved = self.server.put("/api/admin/terms", json={"enabled": enabled, "text": text})
            self.assertEqual(saved.json(), {"enabled": enabled, "text": text})
            self.assertEqual(shown(), seen)
        self.assertEqual(reader.get("/api/admin/terms").status_code, 401)

    def test_only_an_admin_decides_about_it(self):
        self.let_people_sign_up("open")
        browser, *_ = self.sign_up("curious", "192.0.2.55")
        for method, path in (
            ("GET", "/api/admin/sign-up"), ("PUT", "/api/admin/sign-up"),
            ("GET", "/api/admin/sign-up-codes"), ("POST", "/api/admin/sign-up-codes"),
            ("DELETE", "/api/admin/sign-up-codes/1"),
            ("GET", "/api/admin/terms"), ("PUT", "/api/admin/terms"),
        ):
            self.assertEqual(browser.request(method, path, json={"mode": "open"}).status_code, 403, path)


if __name__ == "__main__":
    unittest.main()
