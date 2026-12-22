import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import auto_tag_support as support


class SeedTagImplicationsTests(support.AutoTagApiTestCase):
    def _login(self, username, password):
        response = self.client.post("/api/auth/login", json={"username": username, "password": password})
        self.assertEqual(response.status_code, 200, response.text)

    def _seed(self, *args):
        with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]), *sys.path]):
            import seed_tag_implications

        # The lookup asks Danbooru and Safebooru.
        series = lambda names, **_kwargs: {name: "fate_(series)" for name in names}  # noqa: E731
        with patch("app.boorus.copyrights_for_characters", series), \
             patch.object(sys, "argv", ["seed", "--delay", "0", *args]), \
             contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return seed_tag_implications.main()

    def test_a_run_changes_only_the_named_accounts_library(self):
        admin, bob = ("test-admin", "test-admin-password"), ("bob", "hunter2222")
        created = self.client.post("/api/auth/users", json={"username": bob[0], "password": bob[1]})
        self.assertEqual(created.status_code, 200, created.text)
        for account in (admin, bob):
            self._login(*account)
            tag = self.client.post("/api/tags", json={"name": "saber", "category": "character"})
            self.assertEqual(tag.status_code, 200, tag.text)

        self.assertEqual(self._seed("--apply"), 1, "two accounts and none named")
        self.assertEqual(self._seed("--user", "bob"), 0)
        self.assertEqual(self.client.get("/api/tag-implications").json(), [], "a dry run writes nothing")
        self.assertEqual(self._seed("--user", "bob", "--apply"), 0)

        implied = self.client.get("/api/tag-implications").json()
        self.assertEqual([(row["antecedent"], row["consequent"]) for row in implied], [("saber", "fate_series")])
        series = self.client.get("/api/tags/fate_series").json()
        self.assertEqual((series["category"], series["displayName"]), ("copyright", "fate (series)"))

        self._login(*admin)
        self.assertEqual(self.client.get("/api/tag-implications").json(), [])
        self.assertEqual(self.client.get("/api/tags/fate_series").status_code, 404)


if __name__ == "__main__":
    unittest.main()
