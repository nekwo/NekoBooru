"""Finding stored posts, ready for Post.to_dict()."""
from __future__ import annotations

import json
from collections.abc import Iterable, Sequence

from sqlalchemy import ColumnElement, Select, func, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session, selectinload

from ..accounts import Libraries, visible_libraries
from ..models import Favorite, Post, PostTag, Tag, TagCategory, User, tag_detail_dict
from .image_cdn import picture_links


def select_posts():
    """SELECT posts with everything Post.to_dict() reads, which cannot be loaded later under async."""
    return select(Post).options(selectinload(Post.tags).selectinload(Tag.category), selectinload(Post.favorites))


async def post_by_id(db: AsyncSession, post_id: int, allowed: ColumnElement[bool]) -> Post | None:
    """The post, a deleted one too, if it is among the ``allowed`` ones."""
    result = await db.execute(select_posts().where(Post.id == post_id, allowed))
    return result.scalars().first()


async def post_dict(db: AsyncSession, user: User, post: Post) -> dict:
    """A post from select_posts() as the API shows it to this user."""
    libraries = await visible_libraries(db, user)
    shown = post.to_dict(user.id, **_whose(post, libraries, await _adders(db, [post])))
    return {**shown, **picture_links()(post)}


def _whose(post: Post, libraries: Libraries, adders: dict[int, str]) -> dict:
    return {
        "shared_by": libraries.get(post.owner_id),
        "can_edit": libraries.rights.may_change(post),
        "in_server_library": libraries.is_server_library(post.owner_id),
        "added_by": None if post.added_by_id == post.owner_id else adders.get(post.added_by_id),
    }


async def _adders(db: AsyncSession, posts: Sequence[Post]) -> dict[int, str]:
    """The names of those who added posts to somebody else's library."""
    ids = {post.added_by_id for post in posts if post.added_by_id not in (None, post.owner_id)}
    if not ids:
        return {}
    return dict((await db.execute(select(User.id, User.username).where(User.id.in_(ids)))).tuples().all())


async def post_by_sha256(db: AsyncSession, sha256: str, owner_id: int) -> Post | None:
    """This library's post of the file; other libraries may have one too."""
    result = await db.execute(select_posts().where(Post.sha256 == sha256, Post.owner_id == owner_id))
    return result.scalars().first()


def has_file() -> ColumnElement[bool]:
    """Every post but the marks that deleted_posts leaves: to be asked wherever deleted posts count."""
    return Post.file_removed_at.is_(None)


def ids_of_file(sha256: str, original_sha256: str | None):
    """SELECT the ids of every post of this file, also when either had its metadata taken out before."""
    hashes = [sha256, original_sha256] if original_sha256 else [sha256]
    # One SELECT each: joined by OR, SQLite reads through the whole library instead of using the indexes.
    return union_all(
        select(Post.id).where(Post.sha256.in_(hashes)), select(Post.id).where(Post.original_sha256.in_(hashes))
    )


async def post_of_file(db: AsyncSession, sha256: str, original_sha256: str | None, owner_id: int) -> Post | None:
    """This library's post of the file as in ids_of_file(); a live one if there is one, and a mark last."""
    result = await db.execute(
        select_posts()
        .where(Post.id.in_(ids_of_file(sha256, original_sha256)), Post.owner_id == owner_id)
        .order_by(Post.deleted_at.is_not(None), Post.file_removed_at.is_not(None), Post.id)
    )
    return result.scalars().first()


def among(ids: Iterable[int]):
    """These ids for ``column.in_()``, as one value.

    SQLite limits how many values a statement may have, and a word can match
    more tags than that. Naming each one is also slow for hundreds of them.
    """
    return select(func.json_each(json.dumps(list(ids))).table_valued("value").c.value)


async def post_page_dicts(
    db: AsyncSession, posts: Sequence[Post], current_user_id: int | None, libraries: Libraries
) -> list[dict]:
    """Post.to_dict() for a page of posts from these libraries, fetching tags and favorites as flat rows."""
    ids = [post.id for post in posts]
    if not ids:
        return []
    details = await db.run_sync(tag_details_of, ids)
    own_favorites = select(Favorite.post_id).where(
        Favorite.post_id.in_(among(ids)), Favorite.user_id == current_user_id
    )
    favorited = set((await db.execute(own_favorites)).scalars())

    adders = await _adders(db, posts)
    links = picture_links()
    return [
        {
            **post.to_dict(
                current_user_id,
                tag_details=details[post.id],
                is_favorited=post.id in favorited,
                **_whose(post, libraries, adders),
            ),
            **links(post),
        }
        for post in posts
    ]


def tag_details_of(db: Session, ids: Sequence[int]) -> dict[int, list[dict]]:
    """The tagDetails of each of these posts.

    A page averages ~40 tags per post; selectinload() hydrated every one as a
    Tag (plus its category) ORM object, which cost more than the search itself.
    Most of them are on several posts of the page, so each tag is read once and
    its entry shared: do not change one in place. Ordered by tag_id per post,
    the same order the selectinload returned.
    """
    links = sorted(_in_one_row(
        db, select(PostTag.c.post_id, PostTag.c.tag_id).where(PostTag.c.post_id.in_(among(ids)))
    ))
    tags = _in_one_row(
        db,
        select(
            Tag.id, Tag.name, Tag.display_name, Tag.sankaku_name, Tag.e621_name, Tag.usage_count,
            TagCategory.name, TagCategory.color,
        )
        .outerjoin(TagCategory, TagCategory.id == Tag.category_id)
        .where(Tag.id.in_(among({tag_id for _, tag_id in links})))
    )
    entries = {tag_id: tag_detail_dict(*columns) for tag_id, *columns in tags}
    details: dict[int, list[dict]] = {post_id: [] for post_id in ids}
    for post_id, tag_id in links:
        if tag_id in entries:  # not deleted since the links were read
            details[post_id].append(entries[tag_id])
    return details


def _in_one_row(db: Session, rows: Select) -> list[list]:
    """What ``rows`` selects, numbers and text only.

    The driver lets the other threads go first after every single row. On a busy server
    a page of posts, with its thousand rows of tags, waited for them a thousand times.
    """
    as_one = func.json_group_array(func.json_array(*rows.selected_columns))
    return json.loads(db.scalar(rows.with_only_columns(as_one, maintain_column_froms=True)))
