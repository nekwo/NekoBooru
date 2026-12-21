import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import insert, select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from app.database import Base  # noqa: E402
from app.models import Post, Tag, TagAlias, TagCategory, User  # noqa: E402
from app.models.post import PostTag  # noqa: E402
from app.services.entity_tag_cleanup import clean_entity_tags, repaired_name  # noqa: E402


class RepairedNameTests(unittest.TestCase):
    def test_repairs(self):
        for name, display, expected in (
            ("girls_039_frontline_2:_exilium", None, ("girls_frontline_2:_exilium", "girls' frontline 2: exilium")),
            ("jack_daniel_039_s", None, ("jack_daniel_s", "jack daniel's")),
            ("pop_039_n_music", None, ("pop_n_music", None)),
            ("sun_amp_moon", None, ("sun_moon", None)),
            ("haku_p_amp_d", "haku (p&amp;d)", ("haku_p_d", "haku (p&d)")),
            ("jack-o_039_-lantern", None, ("jack-o_-lantern", None)),
        ):
            self.assertEqual(repaired_name(name, display), expected, name)

    def test_leaves_real_names_and_emoticons_alone(self):
        for name, display in (
            ("twitter_user_dyn_39", None),
            ("gelbooru_3521039", None),
            ("39", None),
            ("ford_gt", None),
            ("gt_lt", None),
            ("gt_:3", None),
            ("unit_039_test", "unit 039 (test)"),
        ):
            self.assertIsNone(repaired_name(name, display), name)


class CleanupTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite://")
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.db = async_sessionmaker(self.engine, expire_on_commit=False)()
        self.db.add_all([User(id=1, username="a", password_hash="x"), User(id=2, username="b", password_hash="x")])
        await self.db.flush()
        self.db.add_all(
            [TagCategory(id=1, owner_id=1, name="general"), TagCategory(id=2, owner_id=1, name="copyright")]
        )
        for n in (1, 2, 3):
            self.db.add(Post(id=n, owner_id=1, sha256=str(n) * 64, filename=f"{n}.png", extension=".png",
                             file_size=1, width=1, height=1))
        await self.db.flush()

    async def asyncTearDown(self):
        await self.db.close()
        await self.engine.dispose()

    async def tag(self, name, posts=(), owner=1, category=1, display=None):
        tag = Tag(owner_id=owner, name=name, display_name=display, category_id=category, usage_count=len(posts))
        self.db.add(tag)
        await self.db.flush()
        for post_id in posts:
            await self.db.execute(insert(PostTag).values(post_id=post_id, tag_id=tag.id))
        await self.db.commit()
        return tag

    async def library(self, owner=1):
        self.db.expire_all()
        tags = (await self.db.execute(select(Tag).where(Tag.owner_id == owner))).scalars().all()
        result = {}
        for tag in tags:
            posts = await self.db.execute(select(PostTag.c.post_id).where(PostTag.c.tag_id == tag.id))
            result[tag.name] = (sorted(posts.scalars()), tag.usage_count)
        return result

    async def test_preview_then_apply(self):
        await self.tag("girls_039_frontline", [1, 2], category=2)
        kept = await self.tag("girls_frontline", [2, 3])
        await self.tag("jack_daniel_039_s", [1])
        await self.tag("wendy_039_s", [3])
        await self.tag("girls_039_frontline", owner=2)
        before = await self.library()

        planned = await clean_entity_tags(self.db, 1, skip=["wendy_039_s"])
        self.assertEqual([(f.old, f.new, f.action) for f in planned], [
            ("girls_039_frontline", "girls_frontline", "merge"),
            ("jack_daniel_039_s", "jack_daniel_s", "rename"),
        ])
        self.assertEqual(await self.library(), before)

        self.assertEqual(await clean_entity_tags(self.db, 1, apply=True, skip=["wendy_039_s"]), planned)
        self.assertEqual(await self.library(), {
            "girls_frontline": ([1, 2, 3], 3),
            "jack_daniel_s": ([1], 1),
            "wendy_039_s": ([3], 1),
        })
        await self.db.refresh(kept)
        self.assertEqual((kept.display_name, kept.category_id), ("girls' frontline", 2))
        self.assertEqual(list(await self.library(2)), ["girls_039_frontline"])
        self.assertEqual(await clean_entity_tags(self.db, 1, apply=True, skip=["wendy_039_s"]), [])

    async def test_two_broken_spellings_of_one_new_name(self):
        await self.tag("a_039_s_b", [1])
        await self.tag("a_s_amp_b", [2])
        await clean_entity_tags(self.db, 1, apply=True)
        self.assertEqual(await self.library(), {"a_s_b": ([1, 2], 2)})

    async def test_follows_the_users_alias(self):
        target = await self.tag("gfl", [1])
        self.db.add(TagAlias(owner_id=1, alias_name="girls_frontline", target_id=target.id))
        await self.db.commit()
        await self.tag("girls_039_frontline", [2])
        await clean_entity_tags(self.db, 1, apply=True)
        self.assertEqual(await self.library(), {"gfl": ([1, 2], 2)})


if __name__ == "__main__":
    unittest.main()
