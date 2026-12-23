"""Who gets in: the first account of a new server, and signing in against guessing."""
from __future__ import annotations

import asyncio
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path
from time import monotonic
from types import SimpleNamespace
from unittest.mock import patch

ADMIN = {"username": "admin", "password": "correct horse battery staple"}


class ServerTestCase(unittest.TestCase):
    """A throwaway server without accounts."""

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name)
        folders = {f"NEKO_{name}_DIR": str(root / name.lower())
                   for name in ("CONFIG", "DATA", "LOGS", "MODELS", "RUNTIMES", "CACHE")}
        environment = patch.dict(os.environ, {**folders, "NEKO_CONFIG_FILE": str(root / "config" / "settings.json")})
        environment.start()
        cls.addClassCleanup(environment.stop)
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

        from app import core
        from app.core.database import reset_engine_for_tests
        from app.main import app
        from fastapi.testclient import TestClient

        reset_engine_for_tests()
        cls.addClassCleanup(lambda: asyncio.run(core.get_engine().dispose()))
        cls.settings = core.settings
        cls.server = cls.enterClassContext(TestClient(app))

    def visitor(self, address: str = "testclient", **headers: str):
        """Someone else's browser: no cookies yet, at an address of its own."""
        from fastapi.testclient import TestClient

        # Shares the running server's event loop, as every visitor of a real one does.
        visitor = TestClient(self.server.app, client=(address, 50000), headers=headers)
        visitor.portal = self.server.portal
        return visitor


@contextmanager
def clock(*, waiting_takes_time=False):
    """Time as the limits see it, moved by hand; the waits they ask for are noted down, and only take time if told to."""
    # From the real time on: what is counted here stays counted for the tests that follow,
    # which is why each of these uses names and addresses of its own.
    now, waits = SimpleNamespace(seconds=monotonic()), []

    async def note(seconds):
        waits.append(seconds)
        now.seconds += seconds if waiting_takes_time else 0

    with patch("app.core.attempts.monotonic", lambda: now.seconds), patch("app.core.attempts.sleep", note):
        yield now, waits


class FirstAccountTests(ServerTestCase):
    def setUp(self):
        from app.core import async_session
        from app.models import User
        from sqlalchemy import delete

        async def forget_everyone():
            async with async_session() as db:
                await db.execute(delete(User))
                await db.commit()

        self.server.portal.call(forget_everyone)

    def test_two_people_at_once_do_not_both_become_the_admin(self):
        def claim(name):
            return self.visitor().post("/api/auth/bootstrap-admin", json={**ADMIN, "username": name}).status_code

        with ThreadPoolExecutor(2) as both:
            self.assertEqual(sorted(both.map(claim, ("one", "two"))), [200, 409])

    def test_a_stranger_needs_the_setup_code_to_become_the_admin(self):
        from app.accounts import setup_code

        setup_code._random_code.cache_clear()  # as in a server that just started

        def claim(address, code=None, **headers):
            browser = self.visitor(address, **headers)
            asked = browser.get("/api/auth/status").json()["setupCodeNeeded"]
            answer = browser.post("/api/auth/bootstrap-admin", json=ADMIN if code is None else {**ADMIN, "setupCode": code})
            return asked, answer.status_code

        # Reachable by others: directly, or through a proxy on this machine.
        proxied = {"X-Forwarded-For": "198.51.100.30"}
        with patch.object(self.settings, "setup_code", ""), clock():
            with patch.object(self.settings, "host", "0.0.0.0"), self.assertLogs("app.accounts.setup_code") as log:
                self.assertEqual(claim("198.51.100.31"), (True, 403))
            self.assertEqual(claim("127.0.0.1", **proxied), (True, 403))
            code = log.records[0].getMessage().split()[-1]
            for wrong in ("", code[:-1], "0" * len(code)):
                self.assertEqual(claim("127.0.0.1", wrong, **proxied), (True, 403), wrong)
            guesses = [claim("127.0.0.1", "guess", **proxied)[1] for _ in range(10)]
            self.assertEqual(guesses[-1], 429)
            with patch.object(self.settings, "host", "0.0.0.0"):
                self.assertEqual(claim("198.51.100.31", code), (True, 200))
                # Of no interest to anyone once there is an account.
                self.assertEqual(claim("198.51.100.32"), (False, 409))

        self.setUp()
        with patch.object(self.settings, "host", "0.0.0.0"), patch.object(self.settings, "setup_code", "my own"):
            refused = self.visitor().post("/api/auth/bootstrap-admin", json={**ADMIN, "setupCode": code})
            self.assertEqual((refused.status_code, refused.json()["detail"]["code"]), (403, "setup_code_wrong"))
            self.assertEqual(claim("198.51.100.31", "my own"), (True, 200))

        # At home nothing is asked.
        self.setUp()
        self.assertEqual(claim("127.0.0.1"), (False, 200))

    def test_a_short_password_is_refused_wherever_one_is_set(self):
        least = self.server.get("/api/auth/status").json()["minPasswordLength"]
        self.assertEqual(least, 8)
        short = {"username": "someone", "password": "x" * (least - 1)}
        browser = self.visitor()
        refused = [browser.post("/api/auth/bootstrap-admin", json=short)]
        admin = browser.post("/api/auth/bootstrap-admin", json=ADMIN).json()
        refused.append(browser.post("/api/auth/users", json=short))
        refused.append(browser.patch(f"/api/auth/users/{admin['id']}", json={"password": short["password"]}))
        for answer in refused:
            self.assertEqual((answer.status_code, answer.json()["detail"]["code"]), (422, "password_too_short"))

        # One from before the rule still opens its account.
        with patch("app.accounts.passwords.MIN_PASSWORD_LENGTH", 1):
            self.assertEqual(browser.post("/api/auth/users", json=short).status_code, 200)
        self.assertEqual(self.visitor().post("/api/auth/login", json=short).status_code, 200)


class SignInTests(ServerTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        assert cls.server.post("/api/auth/bootstrap-admin", json=ADMIN).status_code == 200

    def test_everyone_else_is_answered_while_a_password_is_checked(self):
        checking, answered = threading.Event(), threading.Event()

        def slow_check(_raw, _stored):
            checking.set()
            return answered.wait(10)

        with patch("app.accounts.passwords.verify_password", slow_check), ThreadPoolExecutor(1) as elsewhere:
            sign_in = elsewhere.submit(self.visitor().post, "/api/auth/login", json=ADMIN)
            self.assertTrue(checking.wait(10))
            self.assertEqual(self.server.get("/api/auth/me").status_code, 200)
            self.assertFalse(sign_in.done())
            answered.set()
            self.assertEqual(sign_in.result().status_code, 200)

    def test_a_name_nobody_has_takes_the_same_work_as_a_wrong_password(self):
        import hashlib

        work = {}
        for name in ("admin", "nobody"):
            with patch("hashlib.pbkdf2_hmac", side_effect=hashlib.pbkdf2_hmac) as hashed:
                refused = self.visitor().post("/api/auth/login", json={"username": name, "password": "wrong"})
            work[name] = (refused.status_code, refused.json(), [call.args[3] for call in hashed.call_args_list])
        self.assertEqual(work["admin"][0], 401)
        self.assertEqual(work["nobody"], work["admin"])

    def account(self, name: str) -> dict:
        """A new account to sign in to, its password quick to check."""
        login = {"username": name, "password": f"password of {name}"}
        with patch("app.accounts.passwords._PBKDF2_ITERATIONS", 1):
            self.assertEqual(self.server.post("/api/auth/users", json=login).status_code, 200)
        return login

    def sign_in(self, address: str, username: str, password: str = "wrong", path: str = "login", **headers):
        return self.visitor(address, **headers).post(
            f"/api/auth/{path}", json={"username": username, "password": password}
        )

    def test_two_names_that_look_the_same_are_not_both_given_out(self):
        self.account("Nora \u00c4")

        def name_given(name):
            answer = self.server.post("/api/auth/users", json={"username": name, "password": "a password"})
            return answer.status_code, (answer.json().get("detail") or {}).get("code")

        for same in ("Nora \u00c4", " nora \u00e4 ", "NORA A\u0308"):
            self.assertEqual(name_given(same), (409, "username_taken"), same)
        for refused in ("", "  ", "x" * 65, "no\nra", "nora\u200b", "\u202earon"):
            self.assertEqual(name_given(refused), (422, "username_invalid"), ascii(refused))
        self.assertEqual(name_given("x" * 64), (200, None))

    def test_a_stranger_is_slowed_then_refused_and_the_owner_is_not(self):
        olga = self.account("olga")
        with clock() as (now, waits):
            signed_in = self.visitor("192.0.2.1")
            self.assertEqual(signed_in.post("/api/auth/login", json=olga).status_code, 200)

            answers = [self.sign_in("198.51.100.1", "olga").status_code for _ in range(10)]
            self.assertEqual(answers, [401] * 10)
            self.assertGreater(len(waits), 2)
            self.assertEqual(waits, sorted(waits))
            # Neither the right password nor another name or door helps any more.
            for attempt in (olga, {"username": "nobody"}, {"username": "olga", "path": "token-login"}):
                refused = self.sign_in("198.51.100.1", **attempt)
                self.assertEqual(refused.status_code, 429, attempt)
            detail = refused.json()["detail"]
            self.assertEqual((detail["code"], detail["retryAfter"]), ("too_many_attempts", 60))
            self.assertEqual(refused.headers["Retry-After"], "60")

            self.assertEqual(signed_in.get("/api/auth/me").status_code, 200)
            self.assertEqual(self.sign_in("192.0.2.2", **olga).status_code, 200)

            now.seconds += 60
            self.assertEqual(self.sign_in("198.51.100.1", **olga).status_code, 200)

    def test_guessing_from_many_addresses_gets_slow_and_keeps_nobody_out(self):
        peter = self.account("peter")
        with clock(waiting_takes_time=True) as (now, _waits):
            def seconds_for(*attempts):
                before = now.seconds
                for address, login, expected in attempts:
                    self.assertEqual(self.sign_in(address, **login).status_code, expected)
                return now.seconds - before

            wrong = {"username": "peter", "password": "wrong"}
            self.assertEqual(seconds_for(("192.0.2.11", peter, 200)), 0)
            seconds_for(*((f"203.0.113.{n}", wrong, 401) for n in range(50)))
            self.assertGreaterEqual(seconds_for(*((f"203.0.113.{n}", wrong, 401) for n in range(50, 100))), 49 * 4)
            # From somewhere new they wait for one turn, from where they were before not at all.
            self.assertLessEqual(seconds_for(("192.0.2.12", peter, 200)), 4.1)
            self.assertEqual(seconds_for(("192.0.2.11", peter, 200)), 0)

            # Nor with a browser that was here before, from anywhere and after a restart. It gets ten tries.
            browser = self.visitor("192.0.2.13")
            self.assertEqual(browser.post("/api/auth/login", json=peter).status_code, 200)
            browser.post("/api/auth/logout")
            browser = self.visitor("192.0.2.14", Cookie=f"neko_been_here={browser.cookies['neko_been_here']}")
            before = now.seconds
            self.assertEqual(browser.post("/api/auth/login", json=peter).status_code, 200)
            self.assertEqual(now.seconds, before)
            answers = [browser.post("/api/auth/login", json={**wrong, "username": name}).status_code
                       for name in ["peter"] * 12]
            self.assertEqual(answers, [401] * 10 + [429] * 2)

    def test_visitors_behind_a_trusted_proxy_are_counted_apart(self):
        rita = self.account("rita")
        with clock(), patch.object(self.settings, "trusted_proxies", "10.0.0.2"):
            for _ in range(11):
                stranger = self.sign_in("10.0.0.2", "rita", **{"X-Forwarded-For": "198.51.100.9"})
            self.assertEqual(stranger.status_code, 429)
            someone_else = self.sign_in("10.0.0.2", **rita, **{"X-Forwarded-For": "198.51.100.10"})
            self.assertEqual(someone_else.status_code, 200)

    def test_changing_your_password_needs_the_old_one_and_signs_out_everywhere_else(self):
        sara = self.account("sara")
        here, elsewhere = self.visitor("192.0.2.21"), self.visitor("192.0.2.22")
        for browser in (here, elsewhere):
            self.assertEqual(browser.post("/api/auth/login", json=sara).status_code, 200)
        token = self.sign_in("192.0.2.22", **sara, path="token-login").json()["token"]
        phone = self.visitor("192.0.2.23", Authorization=f"Bearer {token}")
        self.assertEqual(phone.get("/api/auth/me").status_code, 200)

        def change(current, new="another password", browser=here):
            answer = browser.post("/api/auth/password", json={"current": current, "new": new})
            return answer.status_code, (answer.json().get("detail") or {})

        self.assertEqual(self.visitor().post("/api/auth/password", json={"current": "", "new": ""}).status_code, 401)
        with clock():
            status, detail = change("wrong")
            self.assertEqual((status, detail["code"]), (403, "wrong_password"))
            status, detail = change(sara["password"], new="short")
            self.assertEqual((status, detail["code"]), (422, "password_too_short"))
            self.assertEqual(elsewhere.get("/api/auth/me").status_code, 200)

            self.assertEqual(change(sara["password"])[0], 200)
            self.assertEqual([browser.get("/api/auth/me").status_code for browser in (here, elsewhere, phone)], [200, 401, 401])
            self.assertEqual(self.sign_in("192.0.2.24", **sara).status_code, 401)
            self.assertEqual(self.sign_in("192.0.2.24", "sara", "another password").status_code, 200)

            guesses = [change("wrong")[0] for _ in range(10)]
            self.assertEqual((guesses[0], guesses[-1]), (403, 429))

    def test_what_the_database_keeps_signs_nobody_in(self):
        from app.accounts import SESSION_COOKIE_NAME
        from app.models import create_schema

        def query(statement, *values):
            with closing(sqlite3.connect(self.settings.database_path)) as database, database:
                return database.execute(statement, values).fetchall()

        def who(cookie):
            browser = self.visitor()
            browser.cookies.set(SESSION_COOKIE_NAME, cookie)
            return browser.get("/api/auth/me").json().get("username")

        browser = self.visitor("192.0.2.45")
        user_id = browser.post("/api/auth/login", json=self.account("vera")).json()["id"]
        held = browser.cookies[SESSION_COOKIE_NAME]
        ((kept,),) = query("SELECT id FROM sessions WHERE user_id = ?", user_id)
        self.assertEqual((who(held), who(kept)), ("vera", None))

        # As an older version left it: whoever is signed in stays so.
        query("UPDATE sessions SET id = ? WHERE id = ?", held, kept)
        self.server.portal.call(create_schema)
        self.assertEqual((who(held), who(kept)), ("vera", None))

        query("UPDATE sessions SET expires_at = '2020-01-01 00:00:00.000000' WHERE id = ?", kept)
        self.assertIsNone(who(held))
        self.assertEqual(self.visitor("192.0.2.45").post("/api/auth/login", json=ADMIN).status_code, 200)
        self.assertEqual(query("SELECT id FROM sessions WHERE user_id = ?", user_id), [])

    def test_the_password_script_also_ends_what_the_old_password_opened(self):
        import runpy

        uma = self.account("uma")
        browser = self.visitor("192.0.2.41")
        self.assertEqual(browser.post("/api/auth/login", json=uma).status_code, 200)
        token = self.sign_in("192.0.2.41", **uma, path="token-login").json()["token"]
        phone = self.visitor("192.0.2.42", Authorization=f"Bearer {token}")
        user_id = phone.get("/api/auth/me").json()["id"]

        script = Path(__file__).resolve().parents[1] / "scripts" / "set-password.py"
        with patch("builtins.input", return_value=str(user_id)), patch("builtins.print"), \
                patch("getpass.getpass", return_value="the new password"):
            runpy.run_path(str(script))
        self.assertEqual([visitor.get("/api/auth/me").status_code for visitor in (browser, phone)], [401, 401])
        self.assertEqual(self.sign_in("192.0.2.43", "uma", "the new password").status_code, 200)

    def test_another_website_changes_nothing_with_the_cookie(self):
        lena, browser = self.account("lena"), self.visitor()
        browser.post("/api/auth/login", json=lena)
        token = browser.post("/api/auth/token-login", json=lena).json()["token"]

        def change(**headers):
            headers = {name.replace("_", "-"): value for name, value in headers.items()}
            return browser.put("/api/auth/shares", json={"granteeUsernames": []}, headers=headers).status_code

        there = "https://elsewhere.test"
        for headers in (
            {"Sec_Fetch_Site": "cross-site", "Origin": there}, {"Sec_Fetch_Site": "same-site", "Origin": "http://testserver:3000"},
            {"Sec_Fetch_Site": "cross-site"}, {"Origin": there}, {"Origin": "http://testserver:3000"}, {"Origin": "null"},
            {"Origin": there, "Authorization": "Basic YTpi"},
        ):
            self.assertEqual(change(**headers), 403, headers)
        for headers in (
            {}, {"Origin": "http://testserver"}, {"Origin": "https://testserver"}, {"Origin": "http://localhost:5173"},
            {"Sec_Fetch_Site": "same-origin", "Origin": "https://behind-a-proxy.test"},
            # The extension: no page can send a token without being let in first.
            {"Sec_Fetch_Site": "cross-site", "Origin": "chrome-extension://abc", "Authorization": f"Bearer {token}"},
        ):
            self.assertEqual(change(**headers), 200, headers)
        self.assertEqual(browser.get("/api/auth/me", headers={"Origin": there}).status_code, 200)

    def test_the_cookie_only_travels_over_https_when_the_browser_came_that_way(self):
        tina = self.account("tina")

        def cookies_are_secure(address="192.0.2.31", scheme="http", **headers):
            browser = self.visitor(address, **headers)
            browser.base_url = f"{scheme}://testserver"
            answers = [browser.post("/api/auth/login", json=tina), browser.post("/api/auth/logout")]
            return ["; secure" in answer.headers["set-cookie"].lower() for answer in answers]

        said = {"X-Forwarded-Proto": "https"}
        self.assertEqual(cookies_are_secure(scheme="https"), [True, True])
        self.assertEqual(cookies_are_secure(), [False, False])
        self.assertEqual(cookies_are_secure(**said), [False, False])
        with patch.object(self.settings, "trusted_proxies", "10.0.0.2"):
            self.assertEqual(cookies_are_secure("10.0.0.2", **said), [True, True])
        with patch.object(self.settings, "session_cookie_secure", True):
            self.assertEqual(cookies_are_secure(), [True, True])


if __name__ == "__main__":
    unittest.main()
