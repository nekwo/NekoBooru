"""Shared by the tests of the server library and of moderation (not a test module itself)."""
import io
import sqlite3
import time
from contextlib import closing
from unittest.mock import patch

from PIL import Image

import auto_tag_support as support
from media_files import picture


class ServerLibraryTestCase(support.AutoTagApiTestCase):
    """The admin is test-admin; "gallery" is the account whose library is chosen."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.people = {"admin": cls.client}
        for name in ("gallery", "ann", "ben"):
            made = cls.client.post("/api/auth/users", json={"username": name, "password": f"{name}-password"})
            assert made.status_code == 200, made.text
            person = cls.people[name] = type(cls.client)(cls.client.app)
            person.portal = cls.client.portal  # one server for all, which goes on with a job after its request
            person.user_id = made.json()["id"]
            cls._sign_in(name)
        cls.colors = iter((red, green, 7) for red in range(256) for green in range(256))

    @classmethod
    def _sign_in(cls, name):
        signed_in = cls.people[name].post("/api/auth/login", json={"username": name, "password": f"{name}-password"})
        assert signed_in.status_code == 200, signed_in.text

    def setUp(self):
        for name in ("gallery", "ann", "ben"):
            setattr(self, name, self.people[name])
        self._choose("gallery")
        self.addCleanup(self._choose, None)

    def _choose(self, name, **options):
        chosen = self.client.put("/api/admin/server-library", json={"name": name, **options})
        self.assertEqual(chosen.status_code, 200, chosen.text)
        return chosen.json()

    def _add(self, person, content=None, **body):
        content = content or picture(next(self.colors))
        token = person.post("/api/uploads", files={"content": ("a.png", content)}).json()["token"]
        return person.post("/api/posts", json={"contentToken": token, "autoTag": False, **body})

    def _added(self, person, content=None, **body):
        answer = self._add(person, content, **body)
        self.assertEqual(answer.status_code, 200, answer.text)
        return answer.json()

    def _sees(self, person, post):
        return person.get(f"/api/posts/{post['id']}").status_code == 200

    def _allow(self, person, allowed=True):
        """The tick on the Users page."""
        from app.core import settings

        with closing(sqlite3.connect(settings.database_path)) as database:
            database.execute("UPDATE users SET can_add_to_server_library = ? WHERE id = ?", (allowed, person.user_id))
            database.commit()

    def _refusal(self, answer):
        self.assertEqual(answer.status_code, 403, answer.text)
        return answer.json()["detail"]["code"]

    def _every_way_to_add(self, person, content=None):
        """(how, add) for each: ``add`` takes the library and returns (post id, refusal). Without ``content`` a new file each time."""
        def file():
            return content or picture(next(self.colors))

        def token():
            return person.post("/api/uploads", files={"content": ("a.png", file())}).json()["token"]

        def post(**library):
            answer = person.post("/api/posts", json={"contentToken": token(), "autoTag": False, **library})
            return (answer.json()["id"], None) if answer.status_code == 200 else (None, self._refusal(answer))

        def push(**library):
            change = {"type": "post", "contentToken": token(), **library}
            result = person.post("/api/sync/push", json={"changes": [change]}).json()["results"][0]
            return result.get("serverId"), result.get("code")

        def job(at_publishing=False, **library):
            content = file()
            made = person.post("/api/upload-jobs", json={
                "kind": "local", "filename": "a.png", "size": len(content), **({} if at_publishing else library),
            })
            if made.status_code != 202:
                return None, self._refusal(made)
            path = f"/api/upload-jobs/{made.json()['id']}"
            ready = person.put(f"{path}/content", content=content).json()
            published = person.post(f"{path}/publish", json={
                "artifactId": ready["artifacts"][0]["id"], "revision": ready["revision"], **(library if at_publishing else {}),
            })
            if published.status_code != 202:
                return None, self._refusal(published)
            job = self._wait_for_job(person, path)
            return job["resultPostId"], job["error"] and job["error"]["code"]

        return [("post", post), ("push", push), ("job", job), ("publish", lambda **library: job(True, **library))]

    def _wait_for_job(self, person, path):
        for _ in range(200):
            job = person.get(path).json()
            if job["status"] in ("completed", "failed"):
                return job
            time.sleep(0.05)
        self.fail(f"The job did not end: {job}")

    def _photo(self, place):
        """A photo that says where it was taken, and is to be turned."""
        exif = Image.Exif()
        exif[0x0112] = 6
        exif.get_ifd(0x8825)[29] = place
        content = io.BytesIO()
        Image.new("RGB", (40, 20), next(self.colors)).save(content, "JPEG", exif=exif)
        return content.getvalue()

    def _no_waiting(self):
        """Repeated attempts are answered ever more slowly; here at once."""
        return patch("app.core.attempts._LONGEST_WAIT", 0)
