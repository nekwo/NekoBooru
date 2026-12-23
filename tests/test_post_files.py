"""A post's stored file when something goes wrong, or two requests bring the same file."""
import asyncio
import errno
import io
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import auto_tag_support as support


@contextmanager
def disk_full_once_a_file_is_stored():
    """The database cannot commit any more after a file reached storage."""
    from sqlalchemy import event

    from app.core import get_engine
    from app.library.stored_files import place_file

    full = threading.Event()

    def store(*args):
        place_file(*args)
        full.set()

    def commit(_connection):
        if full.is_set():
            full.clear()
            raise OSError("disk full")

    engine = get_engine().sync_engine
    event.listen(engine, "commit", commit)
    try:
        with patch("app.library.posts.place_file", side_effect=store):
            yield
    finally:
        event.remove(engine, "commit", commit)


class PostFileTests(support.AutoTagApiTestCase):
    def _files(self):
        from app.core import settings

        return {path for root in (settings.posts_dir, settings.thumbs_dir) for path in root.rglob("*") if path.is_file()}

    def _noise(self):
        from PIL import Image

        content = io.BytesIO()
        Image.effect_noise((400, 400), 80).convert("RGB").save(content, "JPEG", quality=95)
        return content.getvalue()

    def _token(self, content, name="noise.jpg"):
        upload = self.client.post("/api/uploads", files={"content": (name, content)})
        self.assertEqual(upload.status_code, 200, upload.text)
        return upload.json()["token"]

    def _create(self, content, name="noise.jpg"):
        return self.client.post("/api/posts", json={"contentToken": self._token(content, name), "autoTag": False})

    def test_optimized_copy_becomes_a_post_of_its_own(self):
        content = self._noise()
        original = self.client.post(
            "/api/posts", json={"contentToken": self._token(content), "autoTag": False, "tags": ["kept_tag"], "safety": "sketchy"}
        ).json()
        job = self.client.post(
            "/api/posts/optimize-jobs", json={"postIds": [original["id"]], "imageMaxDimension": 100, "applyMode": "create"}
        ).json()
        deadline = time.monotonic() + 10
        while job["status"] in {"queued", "running"} and time.monotonic() < deadline:
            time.sleep(0.05)
            job = self.client.get(f"/api/posts/optimize-jobs/{job['id']}").json()
        self.assertEqual((job["status"], job["optimized"]), ("completed", 1), job)
        copy = self.client.get(f"/api/posts/{job['results'][0]['newPostId']}").json()
        self.assertEqual((copy["tags"], copy["safety"], copy["width"]), (["kept_tag"], "sketchy", 100))
        self.assertEqual(self.client.get(copy["thumbUrl"]).status_code, 200)
        self.assertEqual(self.client.get(original["contentUrl"]).content, content)

    def test_an_optimiser_job_that_ended_is_forgotten_after_a_while(self):
        with patch("app.library.optimize._KEEP_ENDED_SECONDS", 0.5):
            job = self.client.post("/api/posts/optimize-jobs", json={"postIds": []}).json()
            answers = []
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline and 404 not in answers:
                time.sleep(0.05)
                answers.append(self.client.get(f"/api/posts/optimize-jobs/{job['id']}").status_code)
        self.assertEqual({*answers}, {200, 404})

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is not installed")
    def test_a_playlist_named_as_a_video_opens_no_other_file(self):
        with tempfile.TemporaryDirectory() as raw:
            subprocess.run(
                ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x48:duration=1", "-pix_fmt", "yuv420p",
                 "-f", "dash", "-init_seg_name", "init.mp4", "-media_seg_name", "part$Number$.mp4", "list.mpd"],
                check=True, timeout=60, cwd=raw,
            )
            folder = Path(raw).as_posix()
            manifest = (Path(raw) / "list.mpd").read_text(encoding="utf-8")
            manifest = manifest.replace('"init.mp4', f'"{folder}/init.mp4').replace('"part$', f'"{folder}/part$')
            upload = self.client.post(
                "/api/uploads", files={"content": ("clip.mp4", manifest.encode(), "video/mp4")}
            )
        self.assertEqual(upload.status_code, 400, upload.text)

    def _turned_video(self, seconds=1):
        with tempfile.TemporaryDirectory() as raw:
            for args in (
                ["-f", "lavfi", "-i", f"testsrc=size=96x48:duration={seconds}", "-pix_fmt", "yuv420p", "stored.mp4"],
                ["-display_rotation", "90", "-i", "stored.mp4", "-c", "copy", "phone.mp4"],
            ):
                subprocess.run(["ffmpeg", "-v", "error", *args], check=True, timeout=60, cwd=raw)
            return (Path(raw) / "phone.mp4").read_bytes()

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is not installed")
    def test_a_rotated_video_has_its_upright_size(self):
        from PIL import Image

        post = self._create(self._turned_video(), "phone.mp4").json()
        self.assertEqual((post["width"], post["height"]), (48, 96))
        with Image.open(io.BytesIO(self.client.get(post["thumbUrl"]).content)) as thumb:
            self.assertLess(thumb.width, thumb.height)

    def test_only_uploads_left_for_a_week_are_removed(self):
        from app.core import settings
        from app.media import pending_uploads, remove_abandoned_uploads

        token = self.client.post("/api/uploads", files={"content": ("a.jpg", self._turned_photo(), "image/jpeg")}).json()["token"]
        path = pending_uploads.get_upload_path(token)
        kept = settings.uploads_dir / "notes.txt"
        kept.write_text("not an upload")
        os.utime(path, (0, 0))  # as yt-dlp dates an old video it has just downloaded
        remove_abandoned_uploads()
        self.assertEqual(self.client.get(f"/api/uploads/{token}/content").status_code, 200)

        with patch.object(pending_uploads.time, "time", return_value=time.time() + 8 * 24 * 3600):
            remove_abandoned_uploads()
        self.assertEqual(self.client.get(f"/api/uploads/{token}/content").status_code, 404)
        self.assertEqual([item.name for item in settings.uploads_dir.iterdir()], ["notes.txt"])

    def test_a_turned_photo_is_similar_to_its_upright_copy(self):
        from PIL import Image, ImageOps

        turned = self._turned_photo(green=90)
        with Image.open(io.BytesIO(turned)) as photo:
            upright = io.BytesIO()
            ImageOps.exif_transpose(photo).save(upright, "PNG")
        first = self._create(turned, "phone.jpg").json()
        second = self._create(upright.getvalue(), "edited.png").json()
        similar = self.client.get(f"/api/posts/{first['id']}/similar").json()
        self.assertIn((second["id"], 0), [(row["post"]["id"], row["distance"]) for row in similar["results"]])

    def _turned_photo(self, green=200):
        """A photo stored lying down, red on its left, which its EXIF note puts on top."""
        from PIL import Image

        photo = Image.new("RGB", (400, 200), (0, green, 0))
        photo.paste((250, 0, 0), (0, 0, 200, 200))
        exif = Image.Exif()
        exif[0x0112] = 6
        content = io.BytesIO()
        photo.save(content, "JPEG", exif=exif)
        return content.getvalue()

    def _assert_shown_upright(self, url):
        from PIL import Image

        with Image.open(io.BytesIO(self.client.get(url).content)) as shown:
            self.assertEqual(shown.width * 2, shown.height)
            self.assertNotIn(0x0112, shown.getexif())
            self.assertGreater(shown.getpixel((shown.width // 2, 5))[0], 200)

    def test_a_turned_photo_is_upright(self):
        post = self._create(self._turned_photo(), "phone.jpg").json()
        self.assertEqual((post["width"], post["height"]), (200, 400))
        self._assert_shown_upright(post["thumbUrl"])

    def test_a_smaller_copy_of_a_turned_photo_is_upright(self):
        post = self._create(self._turned_photo(), "phone.jpg").json()
        self.client.post("/api/posts/bulk-optimize", json={"postIds": [post["id"]], "imageMaxDimension": 100})
        smaller = self.client.get(f"/api/posts/{post['id']}").json()
        self.assertEqual((smaller["width"], smaller["height"]), (50, 100))
        self._assert_shown_upright(smaller["contentUrl"])

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is not installed")
    def test_turned_posts_of_an_older_version_are_corrected_once(self):
        from PIL import Image
        from sqlalchemy import text

        from app.core import async_session, settings
        from app.library import run_backfill

        photo = self._create(self._turned_photo(green=150), "phone.jpg").json()
        video = self._create(self._turned_video(seconds=2), "phone.mp4").json()
        self.assertEqual([photo["width"], video["width"]], [200, 48])
        thumb = settings.thumbs_dir / photo["thumbUrl"].removeprefix("/api/media/thumbs/")

        async def as_an_older_version_left_them(repaired):
            async with async_session() as session:
                await session.execute(
                    text("UPDATE posts SET width = height, height = width WHERE id IN (:a, :b)"),
                    {"a": photo["id"], "b": video["id"]},
                )
                if not repaired:
                    await session.execute(text("PRAGMA user_version = 1"))
                await session.commit()

        def now():
            return [self.client.get(f"/api/posts/{post['id']}").json() for post in (photo, video)]

        asyncio.run(as_an_older_version_left_them(repaired=False))
        Image.new("RGB", (300, 150), (0, 200, 0)).save(thumb)
        cursor = self.client.get("/api/sync/changes").json()["cursor"]
        asyncio.run(run_backfill())
        corrected, _ = now()
        self.assertNotEqual(corrected["thumbUrl"], photo["thumbUrl"])  # or browsers would show their old copy
        self.assertEqual(now(), [{**photo, "thumbUrl": corrected["thumbUrl"]}, video])  # their dates too
        self._assert_shown_upright(corrected["thumbUrl"])
        changes = self.client.get("/api/sync/changes", params={"since": cursor}).json()["changes"]
        self.assertEqual({change["key"] for change in changes}, {photo["sha256"], video["sha256"]})

        asyncio.run(as_an_older_version_left_them(repaired=True))
        asyncio.run(run_backfill())
        self.assertEqual([post["width"] for post in now()], [400, 96])

    def test_a_thumbnail_of_an_older_version_loses_the_text_of_its_picture(self):
        from PIL import Image
        from sqlalchemy import text

        from app.core import async_session, settings
        from app.library import run_backfill

        post = self._create(self._turned_photo(green=30), "phone.jpg").json()
        thumb = settings.thumbs_dir / post["thumbUrl"].removeprefix("/api/media/thumbs/")
        made = thumb.read_bytes()
        thumb.write_bytes(made[:2] + b"\xff\xfe\x00\x0cour street" + made[2:])

        async def not_repaired():
            async with async_session() as session:
                await session.execute(text("PRAGMA user_version = 3"))
                await session.commit()

        asyncio.run(not_repaired())
        asyncio.run(run_backfill())
        after = self.client.get(f"/api/posts/{post['id']}").json()
        self.assertNotEqual(after["thumbUrl"], post["thumbUrl"])  # or caches would keep the old one
        self.assertEqual(self.client.get(after["thumbUrl"]).content, made)

    def test_a_grey_picture_with_transparency_gets_a_thumbnail(self):
        from PIL import Image

        content = io.BytesIO()
        Image.new("LA", (40, 40), (120, 200)).save(content, "PNG")
        post = self._create(content.getvalue(), "grey.png").json()
        self.assertEqual(self.client.get(post["thumbUrl"]).status_code, 200)

    def test_failed_creation_leaves_no_file_behind(self):
        content, before = self._noise(), self._files()
        with disk_full_once_a_file_is_stored():
            self.assertEqual(self._create(content).status_code, 500)
        self.assertEqual(self._files(), before)
        self.assertEqual(self._create(content).status_code, 200)

    def test_what_is_half_made_is_never_among_the_stored_files(self):
        from app.core import settings
        from app.library.stored_files import place_file

        before, seen = self._files(), []

        def on_other_disks(move):
            def moved(source, target):
                if (settings.uploads_dir in Path(source).parents) != (settings.uploads_dir in Path(target).parents):
                    raise OSError(errno.EXDEV, "another disk")
                move(source, target)
            return moved

        def copy(source, target, *args, copy=shutil.copyfile, **options):
            seen.append(Path(target).suffix)
            return copy(source, target, *args, **options)

        def place(*args):
            self.assertEqual(self._files(), before)  # killed up to here, the server leaves nothing for good
            place_file(*args)

        content = self._noise()
        with patch("app.library.posts.place_file", side_effect=place), patch("shutil.copyfile", copy), \
                patch("os.replace", on_other_disks(os.replace)), patch("os.rename", on_other_disks(os.rename)):
            post = self._create(content).json()
        self.assertEqual(self.client.get(post["contentUrl"]).content, content)
        self.assertEqual(self.client.get(post["thumbUrl"]).status_code, 200)
        self.assertEqual(seen, [".part", ".part"])
        self.assertEqual(len(self._files() - before), 2)

    def test_an_error_does_not_tell_where_the_server_keeps_its_files(self):
        post, files = self._create(self._noise()).json(), [self._noise() for _ in range(3)]
        tokens = [self._token(content) for content in files[:2]]
        job = self.client.post("/api/upload-jobs", json={"kind": "local", "filename": "a.jpg", "size": len(files[2])}).json()
        path = f"/api/upload-jobs/{job['id']}"
        ready = self.client.put(f"{path}/content", content=files[2]).json()
        publish = {"artifactId": ready["artifacts"][0]["id"], "revision": ready["revision"]}

        with patch("app.library.posts.place_file", side_effect=PermissionError(13, "Denied", "/srv/secret/posts")):
            saved = self.client.post("/api/posts", json={"contentToken": tokens[0], "autoTag": False})
            change = {"type": "post", "contentToken": tokens[1]}
            pushed = self.client.post("/api/sync/push", json={"changes": [change]})
            smaller = self.client.post("/api/posts/bulk-optimize", json={"postIds": [post["id"]], "imageMaxDimension": 100})
            self.client.post(f"{path}/publish", json=publish)
            deadline = time.monotonic() + 10
            while (job := self.client.get(path)).json()["status"] != "failed" and time.monotonic() < deadline:
                time.sleep(0.05)
        for answer in (saved, pushed, smaller, job):
            self.assertIn("failed because of a problem on the server", answer.text)
            self.assertNotIn("secret", answer.text)

    def test_failed_replacement_keeps_the_original_file(self):
        content = self._noise()
        post = self._create(content).json()
        before = self._files()
        with disk_full_once_a_file_is_stored():
            try:
                self.client.post("/api/posts/bulk-optimize", json={"postIds": [post["id"]], "imageMaxDimension": 100})
            except OSError:
                pass
        self.assertEqual(self.client.get(post["contentUrl"]).content, content)
        self.assertEqual(self._files(), before)

    def test_same_file_sent_twice_at_once_keeps_the_winners_file(self):
        from app.media import create_thumbnail

        content = self._noise()
        both_past_the_duplicate_check = threading.Barrier(2, timeout=10)

        def thumbnail(*args):
            both_past_the_duplicate_check.wait()
            return create_thumbnail(*args)

        tokens = [self._token(content), self._token(content)]
        with patch("app.library.stored_files.create_thumbnail", side_effect=thumbnail), ThreadPoolExecutor(2) as pool:
            answers = list(pool.map(
                lambda token: self.client.post("/api/posts", json={"contentToken": token, "autoTag": False}), tokens
            ))
        created, refused = sorted(answers, key=lambda answer: answer.status_code)
        self.assertEqual((created.status_code, refused.status_code), (200, 409), refused.text)
        self.assertEqual(refused.json()["detail"]["postId"], created.json()["id"])
        self.assertEqual(self.client.get(created.json()["contentUrl"]).content, content)
        self.assertEqual(self.client.get(created.json()["thumbUrl"]).status_code, 200)

    def test_one_upload_becomes_one_post_however_often_it_is_asked(self):
        content = self._noise()
        token = self._token(content)
        ask = {"contentToken": token, "autoTag": False}
        with ThreadPoolExecutor(5) as pool:
            pushed = pool.submit(self.client.post, "/api/sync/push", json={"changes": [{"type": "post", "contentToken": token}]})
            answers = list(pool.map(lambda _: self.client.post("/api/posts", json=ask), range(4)))
        results = [(answer.status_code, answer.json().get("detail", {}).get("code")) for answer in answers]
        push = pushed.result().json()["results"][0]
        self.assertEqual(sorted([*results, (200 if push["status"] == "created" else 409, push.get("code"))]),
                         [(200, None), *[(409, "upload_used")] * 4], results)
        post_id = push.get("serverId") or next(answer.json()["id"] for answer in answers if answer.status_code == 200)
        self.assertEqual(self.client.get(self.client.get(f"/api/posts/{post_id}").json()["contentUrl"]).content, content)


if __name__ == "__main__":
    unittest.main()
