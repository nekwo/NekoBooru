"""Files sent in pieces: they survive broken connections, belong to one account and count from the start."""
import os
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from functools import partial
from unittest.mock import patch

from media_files import picture
from server_library_support import ServerLibraryTestCase
from test_disk_room import GB, disk_with

PIECES = "/api/uploads/pieces"


def settings_uploads():
    from app.core import settings

    return settings.uploads_dir


@contextmanager
def saving_takes_a_while(person, content):
    """A POST /api/posts that is under way inside the block and ends with it."""
    from app.library.stored_files import place_file

    storing, go_on = threading.Event(), threading.Event()

    def place(*args):
        storing.set()
        go_on.wait(10)
        place_file(*args)

    token = person.post("/api/uploads", files={"content": ("a.png", content)}).json()["token"]
    with patch("app.library.posts.place_file", place), ThreadPoolExecutor(1) as pool:
        saved = pool.submit(person.post, "/api/posts", json={"contentToken": token, "autoTag": False})
        storing.wait(10)
        try:
            yield saved
        finally:
            go_on.set()


class UploadPiecesTests(ServerLibraryTestCase):
    def _begin(self, person, size, name="My cat.png"):
        begun = person.post(PIECES, json={"name": name, "size": size})
        self.assertEqual(begun.status_code, 200, begun.text)
        return f"{PIECES}/{begun.json()['id']}"

    def _put(self, person, upload, offset, content):
        answer = person.put(f"{upload}?offset={offset}", content=content)
        return answer.json()["received"] if answer.status_code == 200 else self._refused(answer)

    def _refused(self, answer):
        detail = answer.json()["detail"]
        return (answer.status_code, detail["code"], *([detail["received"]] if "received" in detail else []))

    def _put_and_break_off(self, person, upload, offset, content):
        """The connection ends in the middle of the body."""
        arriving = [
            {"type": "http.request", "body": content, "more_body": True},
            {"type": "http.disconnect"},
        ]

        async def receive():
            return arriving.pop(0)

        async def send(_message):
            pass

        cookie = "; ".join(f"{name}={value}" for name, value in person.cookies.items())
        scope = {
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "PUT", "scheme": "http",
            "path": upload, "raw_path": upload.encode(), "query_string": f"offset={offset}".encode(), "root_path": "",
            "headers": [(b"host", b"testserver"), (b"cookie", cookie.encode()), (b"content-length", b"%d" % (len(content) + 50))],
            "client": ("testclient", 50000), "server": ("testserver", 80),
        }
        person.portal.call(person.app, scope, receive, send)

    def _uploads(self):
        from app.core import settings

        return {path.name for path in settings.uploads_dir.iterdir()}

    def test_a_file_arrives_whole_over_a_bad_connection(self):
        content = picture(next(self.colors), (300, 300))
        upload = self._begin(self.ann, len(content))
        self.assertEqual(self._put(self.ann, upload, 0, content[:100]), 100)
        self._put_and_break_off(self.ann, upload, 100, content[100:250])
        self.assertEqual(self.ann.get(upload).json()["received"], 250)
        # What is there already is not written again, whoever sends it.
        self.assertEqual(self._put(self.ann, upload, 100, content[100:400]), (409, "wrong_offset", 250))
        self.assertEqual(self._put(self.ann, upload, 300, content[300:]), (409, "wrong_offset", 250))
        self.assertEqual(self._refused(self.ann.post(f"{upload}/finish")), (409, "wrong_offset", 250))
        self.assertEqual(self._put(self.ann, upload, 250, content[250:]), len(content))
        token = self.ann.post(f"{upload}/finish").json()["token"]
        self.assertEqual(self.ann.post(f"{upload}/finish").json()["token"], token)  # the first answer got lost
        post = self.ann.post("/api/posts", json={"contentToken": token, "autoTag": False}).json()
        self.assertEqual((self.ann.get(post["contentUrl"]).content, post["originalName"]), (content, "My cat.png"))

    def test_two_writers_do_not_mix(self):
        """Both were at the same place when they began; the slower one finds that it was taken."""
        from app.uploads import pieces

        content = picture(next(self.colors), (300, 300))
        upload = self._begin(self.ann, len(content))
        append = pieces._append

        def after_the_other(*args):
            with patch.object(pieces, "_append", append):
                self.assertEqual(self._put(self.ann, upload, 0, content[:300]), 300)
            return append(*args)

        with patch.object(pieces, "_append", after_the_other):
            self.assertEqual(self._put(self.ann, upload, 0, b"x" * 200), (409, "wrong_offset", 300))
        self.assertEqual(self._put(self.ann, upload, 300, content[300:]), len(content))
        self.assertEqual(self.ann.post(f"{upload}/finish").status_code, 200)

    def test_an_upload_belongs_to_one_account(self):
        content = picture(next(self.colors))
        upload = self._begin(self.ann, len(content))
        token = upload.rpartition("/")[2]
        self._put(self.ann, upload, 0, content)
        job = self.ben.post("/api/upload-jobs", json={"kind": "local", "filename": "a.png"}).json()
        for answer in (
            self.ben.get(upload), self.ben.put(f"{upload}?offset={len(content)}", content=b""), self.ben.delete(upload),
            self.ben.post(f"{upload}/finish"),
            self.ben.post(f"/api/upload-jobs/{job['id']}/content-from", json={"piecesId": token}),
        ):
            self.assertEqual(self._refused(answer), (404, "upload_not_found"))
        # Nor does its owner get around the check of the whole file.
        for person in (self.ann, self.ben):
            self.assertEqual(person.get(f"/api/uploads/{token}/content").status_code, 404)
        self.assertEqual(type(self.client)(self.client.app).get(upload).status_code, 401)
        self.assertEqual(self.ann.delete(upload).status_code, 204)
        self.assertEqual(self._refused(self.ann.get(upload)), (404, "upload_not_found"))

    def test_what_was_declared_counts_from_the_start(self):
        from app.core import settings

        def begin(size, name="a.png"):
            answer = self.ann.post(PIECES, json={"name": name, "size": size})
            return 200 if answer.status_code == 200 else self._refused(answer)

        before = self._uploads()
        self.assertEqual(begin(10, "a.exe"), (400, "unsupported_file_type"))
        self.assertEqual(begin(settings.max_direct_upload_size + 1), (413, "upload_too_large"))
        with disk_with(2 * GB):  # of which one stays free
            self.assertEqual(begin(GB), 200)
            self.assertEqual(begin(GB), (507, "disk_full"))
            # What is only promised takes the room from nobody but for one piece.
            theirs = self._begin(self.ben, GB - 16 * 1024**2)
        self.ben.delete(theirs)
        with patch.object(settings, "max_unfinished_upload_jobs", 1):
            self.assertEqual(begin(10), (429, "too_many_uploads"))
            job = self.ann.post("/api/upload-jobs", json={"kind": "local", "filename": "a.png"})
            self.assertEqual(self._refused(job), (429, "too_many_jobs"))
        self.client.patch(f"/api/auth/users/{self.ann.user_id}", json={"storageLimit": 2 * GB})
        self.addCleanup(self.client.patch, f"/api/auth/users/{self.ann.user_id}", json={"storageLimit": None})
        self.assertEqual(begin(GB + 1), (403, "storage_limit_reached"))
        job = self.ann.post("/api/upload-jobs", json={"kind": "local", "filename": "a.png"}).json()
        sent = self.ann.put(f"/api/upload-jobs/{job['id']}/content", content=b"x", headers={"content-length": str(2 * GB + 1)})
        self.assertEqual(self._refused(sent), (403, "storage_limit_reached"))
        self.assertEqual(len(self._uploads() - before), 1)

        with patch("app.uploads.pieces.PIECE_BYTES", 100):
            upload = self._begin(self.ben, 150)
            self.assertEqual(self._put(self.ben, upload, 0, b"x" * 101), (413, "piece_too_large"))
            self.assertEqual(self._put(self.ben, upload, 0, b"x" * 100), 100)
            self.assertEqual(self._put(self.ben, upload, 100, b"x" * 51), (413, "upload_too_large"))
            self.assertEqual(self._put(self.ben, upload, 100, b"x" * 50), 150)
        self.assertEqual(self._refused(self.ben.post(f"{upload}/finish")), (400, "unsupported_file_type"))
        self.assertEqual(self._refused(self.ben.get(upload)), (404, "upload_not_found"))

        from app.uploads import recover_and_cleanup

        self.client.portal.call(recover_and_cleanup)
        self.assertEqual(len(self._uploads() - before), 1)
        with patch("app.uploads.pieces.time.time", return_value=time.time() + 25 * 3600):
            self.client.portal.call(recover_and_cleanup)
        self.assertEqual(self._uploads() - before, set())

    def test_what_became_no_post_can_be_deleted_by_its_own_account(self):
        def left_over(person):
            return tuple(person.get("/api/uploads/left-over").json().values())

        def upload(person):
            return person.post("/api/uploads", files={"content": ("a.png", contents[-1])}).json()["token"]

        def job(status="created"):
            made = self.ann.post("/api/upload-jobs", json={"kind": "local", "filename": "a.png"}).json()["id"]
            if status != "created":
                self.ann.put(f"/api/upload-jobs/{made}/content", content=contents[0])
            if status == "publishing":
                self.ann.portal.call(partial(update_job, made, status=status))
            return f"/api/upload-jobs/{made}"

        from fastapi.testclient import TestClient

        from app.uploads.job_state import update_job

        self.ann.delete("/api/uploads/left-over")
        nobody = TestClient(self.client.app)
        nobody.portal = self.client.portal
        self.assertEqual(nobody.get("/api/uploads/left-over").status_code, 401)
        self.assertEqual(nobody.delete("/api/uploads/left-over").status_code, 401)
        contents = [picture(next(self.colors), size=(8, 8 + n)) for n in range(2)]
        forgotten, bens = upload(self.ann), upload(self.ben)
        ready, waits, busy = job("content_ready"), job(), job("publishing")
        broken_off, arriving = self._begin(self.ann, 100), self._begin(self.ann, 200)
        self.addCleanup(self.ann.delete, arriving)
        self._put(self.ann, broken_off, 0, b"x" * 10)
        path = next(settings_uploads().glob(f"{broken_off.rpartition('/')[2]}.*"))
        os.utime(path, (time.time() - 3600,) * 2)
        self.assertEqual(left_over(self.ann), (3, len(contents[0]) + len(contents[1]) + 100))

        self.assertEqual(self.ben.delete("/api/uploads/left-over").json(), {"count": 0, "bytes": 0})
        self.assertEqual(self.ben.get(f"/api/uploads/{bens}/content").status_code, 404)
        self.assertEqual(left_over(self.ann)[0], 3)

        with saving_takes_a_while(self.ann, picture(next(self.colors))) as saved:
            self.assertEqual(self.ann.delete("/api/uploads/left-over").json(), {"count": 0, "bytes": 0})
        self.assertEqual(saved.result().status_code, 200, saved.result().text)
        gone = (f"/api/uploads/{forgotten}/content", ready, broken_off)
        self.assertEqual([self.ann.get(each).status_code for each in gone], [404] * 3)
        self.assertEqual([self.ann.get(each).status_code for each in (waits, busy, arriving)], [200] * 3)

    def test_a_job_takes_as_large_a_file_and_one_that_came_in_pieces(self):
        from app.core import settings

        content = picture(next(self.colors))

        def job(size):
            made = self.ann.post("/api/upload-jobs", json={"kind": "local", "filename": "a.png", "size": size}).json()
            return f"/api/upload-jobs/{made['id']}"

        upload = self._begin(self.ann, len(content))
        pieces = {"piecesId": upload.rpartition("/")[2]}
        limits = patch.multiple(settings, max_upload_size=10, max_direct_upload_size=len(content))
        limits.start()  # the same as without a job
        self.addCleanup(limits.stop)
        too_large = self.ann.post("/api/upload-jobs", json={"kind": "local", "filename": "a.png", "size": len(content) + 1})
        self.assertEqual(self._refused(too_large), (400, "upload_too_large"))
        sent = self.ann.put(f"{job(None)}/content", content=content + b"x")
        self.assertEqual(self._refused(sent), (400, "upload_too_large"))
        self.assertEqual(self.ann.put(f"{job(len(content))}/content", content=content).json()["status"], "content_ready")
        path = job(len(content))
        self.assertEqual(self._refused(self.ann.post(f"{path}/content-from", json=pieces)), (409, "wrong_offset", 0))
        self._put(self.ann, upload, 0, content)
        ready = self.ann.post(f"{path}/content-from", json=pieces).json()
        self.assertEqual(ready["status"], "content_ready", ready)
        self.assertEqual(self.ann.get(ready["artifacts"][0]["contentUrl"]).content, content)
        self.assertEqual(self._refused(self.ann.get(upload)), (404, "upload_not_found"))

    def test_a_large_file_is_saved_by_a_job_for_who_can_wait(self):
        from app.library.stored_files import place_file

        content = picture(next(self.colors))

        def ask(sent=content, **body):
            token = self.ann.post("/api/uploads", files={"content": ("My cat.png", sent)}).json()["token"]
            return token, self.ann.post("/api/posts", json={"contentToken": token, "tags": ["big_file"], **body})

        def ended(answer):
            self.assertEqual(answer.status_code, 202, answer.text)
            return self._wait_for_job(self.ann, f"/api/upload-jobs/{answer.json()['job']['id']}")

        _, small = ask(picture(next(self.colors)), mayAnswerLater=True)
        self.assertEqual(small.status_code, 200, small.text)
        with patch("app.uploads.saving._LARGE_BYTES", 1):
            with patch("app.library.posts.place_file", side_effect=OSError("disk full")):
                token, answer = ask(mayAnswerLater=True)
                self.assertEqual(ended(answer)["status"], "failed")
            again = {"contentToken": token, "tags": ["big_file"], "mayAnswerLater": True}  # the file is there still
            with patch("app.library.posts.place_file") as placed:
                placed.side_effect = lambda *args: (time.sleep(0.3), place_file(*args))
                answer = self.ann.post("/api/posts", json=again)
                meanwhile = self.ann.post("/api/posts", json=again)
                saved = ended(answer)
            self.assertEqual((meanwhile.status_code, meanwhile.json()["detail"]["code"]), (409, "upload_used"))
            post = self.ann.get(f"/api/posts/{saved['resultPostId']}").json()
            self.assertEqual((post["originalName"], post["tags"]), ("My cat.png", ["big_file"]))
            self.assertEqual(self.ann.get(post["contentUrl"]).content, content)
            self.assertEqual(self.ann.get(f"/api/uploads/{token}/content").status_code, 404)

            error = ended(ask(mayAnswerLater=True)[1])["error"]
            self.assertEqual((error["code"], error["postId"], error["deleted"]), ("duplicate_post", post["id"], False))
            _, as_before = ask(picture(next(self.colors)))
            self.assertEqual((as_before.status_code, as_before.json()["tags"]), (200, ["big_file"]))

    def test_a_job_takes_an_upload_of_its_own_account(self):
        content = picture(next(self.colors))
        token = self.ann.post("/api/uploads", files={"content": ("My cat.png", content)}).json()["token"]

        def job_with_it(person):
            job = person.post("/api/upload-jobs", json={"kind": "local", "filename": "a.png"}).json()
            path = f"/api/upload-jobs/{job['id']}"
            return path, person.post(f"{path}/content-from", json={"token": token})

        self.assertEqual(self._refused(job_with_it(self.ben)[1]), (404, "upload_not_found"))
        path, taken = job_with_it(self.ann)
        ready = taken.json()
        self.assertEqual(self.ann.get(f"/api/uploads/{token}/content").status_code, 404)
        self.ann.post(
            f"{path}/publish", json={"artifactId": ready["artifacts"][0]["id"], "revision": ready["revision"], "library": "mine"}
        )
        post = self.ann.get(f"/api/posts/{self._wait_for_job(self.ann, path)['resultPostId']}").json()
        self.assertEqual((self.ann.get(post["contentUrl"]).content, post["originalName"]), (content, "My cat.png"))


if __name__ == "__main__":
    unittest.main()
