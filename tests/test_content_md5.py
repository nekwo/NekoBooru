import asyncio
import hashlib
import unittest

import auto_tag_support as support


class ContentMd5Tests(support.AutoTagApiTestCase):
    """Posts carry their file's MD5, the id boorus publish, and older posts get it backfilled."""

    def _stored_file_md5(self, post):
        from app.core import settings
        from app.models import Post

        async def read():
            from app.core import async_session

            async with async_session() as session:
                row = await session.get(Post, post["id"])
                return row.md5, hashlib.md5((settings.posts_dir / row.content_path).read_bytes()).hexdigest()

        return asyncio.run(read())

    async def _write_md5(self, post_id, value):
        from app.core import async_session
        from app.models import Post

        async with async_session() as session:
            row = await session.get(Post, post_id)
            row.md5 = value
            await session.commit()

    def _set_md5(self, post_id, value):
        asyncio.run(self._write_md5(post_id, value))

    def test_upload_stores_the_file_md5(self):
        post = self._upload_image_post()
        stored, actual = self._stored_file_md5(post)
        self.assertEqual(stored, actual)
        synced = [change["data"] for change in self.client.get("/api/sync/changes", params={"limit": 2000}).json()["changes"]
                  if change["type"] == "post" and change["key"] == post["sha256"]]
        self.assertEqual([data["md5"] for data in synced], [actual])

    def test_backfill_does_not_change_the_post_for_sync_clients(self):
        from app.library.content_md5 import backfill_md5s

        post = self._upload_image_post()

        async def forget_md5():
            from sqlalchemy import text

            from app.core import async_session

            async with async_session() as session:
                await session.execute(text("UPDATE posts SET md5 = NULL WHERE id = :id"), {"id": post["id"]})
                await session.commit()

        asyncio.run(forget_md5())
        cursor = self.client.get("/api/sync/changes").json()["cursor"]
        self.assertGreaterEqual(asyncio.run(backfill_md5s()), 1)
        after = self.client.get(f"/api/posts/{post['id']}").json()
        self.assertEqual(after["updatedAt"], post["updatedAt"])
        self.assertEqual(self.client.get("/api/sync/changes", params={"since": cursor}).json()["changes"], [])

    def test_backfill_keeps_a_value_saved_while_it_was_hashing(self):
        from unittest import mock

        from app.library.content_md5 import backfill_md5s

        post = self._upload_image_post()
        self._set_md5(post["id"], None)

        def hashed_while_the_file_was_replaced(_path):
            asyncio.run_coroutine_threadsafe(self._write_md5(post["id"], "new"), loop).result(5)
            return "old"

        async def run():
            nonlocal loop
            loop = asyncio.get_running_loop()
            await backfill_md5s()

        loop = None
        with mock.patch("app.library.content_md5.calculate_md5", side_effect=hashed_while_the_file_was_replaced):
            asyncio.run(run())
        self.assertEqual(self._stored_file_md5(post)[0], "new")

    def test_backfill_fills_posts_without_one_and_marks_missing_files(self):
        from app.core import settings
        from app.models import Post
        from app.library.content_md5 import backfill_md5s

        present = self._upload_image_post()
        gone = self._upload_image_post()
        for post in (present, gone):
            self._set_md5(post["id"], None)

        async def remove_file_and_backfill():
            from app.core import async_session

            async with async_session() as session:
                row = await session.get(Post, gone["id"])
                (settings.posts_dir / row.content_path).unlink()
            filled = await backfill_md5s()
            async with async_session() as session:
                return filled, (await session.get(Post, gone["id"])).md5

        filled, gone_md5 = asyncio.run(remove_file_and_backfill())
        self.assertGreaterEqual(filled, 1)
        self.assertEqual(gone_md5, "")  # unreadable: never re-selected
        stored, actual = self._stored_file_md5(present)
        self.assertEqual(stored, actual)


if __name__ == "__main__":
    unittest.main()
