"""Tags a post inherits from near-identical posts in the same library."""
from __future__ import annotations

import json
import math
import re

from sqlalchemy import func, select

from ..models import Post, PostTag, Tag
from ..tags import SOCIAL_USER_TAG
from .auto_tagger import AutoTagOptions

# Tags that name where one copy came from (gelbooru_123, twitter_456,
# twitter_user_name), not what the image shows. A near-duplicate's copy has its
# own, so inheriting them would label an X upload as that Gelbooru post.
_SOURCE_ID_TAG = re.compile(
    r"^(?:danbooru|e621|moebooru|gelbooru|safebooru|sankaku|pixiv|twitter)_\d+$"
)


def _is_source_tag(name: str) -> bool:
    return bool(_SOURCE_ID_TAG.match(name) or SOCIAL_USER_TAG.match(name))


def _near_hash_distance(a: str | None, b: str) -> int | None:
    # SQLite may ask about an unhashed post before it applies the other filters.
    try:
        return (int(a, 16) ^ int(b, 16)).bit_count()
    except (TypeError, ValueError):
        return None


async def _inherit_tags_from_similar(
    db, phash: str, exclude_id: int | None, opts: AutoTagOptions, owner_id: int | None = None,
    size: tuple[int, int] | None = None,
) -> tuple[list[str], dict]:
    """Return (tags, evidence) from library posts with a near-identical perceptual hash.

    Uses a linear scan of stored phashes (fine for a personal library), inside
    SQLite on the connection's own thread, so other requests go on. Only posts that already have >= inheritSimilarMinTags human-curated tags
    contribute, so fresh untagged entries can't pollute the inheritance pool.

    ``owner_id`` restricts the candidate pool to that user's own posts - tag
    inheritance must stay inside one library, never pull from another user's
    private (or merely shared-with-you) posts.
    """
    try:
        int(phash, 16)
    except (TypeError, ValueError):
        return [], {}

    max_dist = opts.inheritSimilarMaxDistance
    min_tags = opts.inheritSimilarMinTags
    connection = await (await db.connection()).get_raw_connection()
    await connection.driver_connection.create_function(
        "near_hash_distance", 2, _near_hash_distance, deterministic=True
    )
    distance = func.near_hash_distance(Post.phash, phash)
    conditions = [
        Post.phash != "",
        distance <= max_dist,
        Post.deleted_at.is_(None),
    ]
    if exclude_id is not None:
        conditions.append(Post.id != exclude_id)
    if owner_id is not None:
        conditions.append(Post.owner_id == owner_id)

    # Tags load for the near matches only: loading every post with its tags made
    # each preview hydrate the whole library (~8k posts, ~340k tag rows).
    scored = await db.execute(select(Post.id, distance, Post.width, Post.height).where(*conditions).order_by(Post.id))
    near = {
        post_id: dist for post_id, dist, width, height in scored.all() if _same_shape(size, (width, height))
    }

    tags_by_post: dict[int, list[str]] = {post_id: [] for post_id in near}
    if near:
        tag_rows = await db.execute(
            select(PostTag.c.post_id, Tag.name)
            .join(Tag, Tag.id == PostTag.c.tag_id)
            # As one value: SQLite limits how many a statement may have.
            .where(PostTag.c.post_id.in_(select(func.json_each(json.dumps(list(near))).table_valued("value").c.value)))
        )
        for post_id, name in tag_rows.all():
            tags_by_post[post_id].append(name)

    tag_votes: dict[str, int] = {}
    matched: list[dict] = []
    for post_id, dist in near.items():
        post_tag_names = tags_by_post[post_id]
        if len(post_tag_names) < min_tags:
            continue
        matched.append({"id": post_id, "distance": dist, "tagCount": len(post_tag_names)})
        for name in post_tag_names:
            if _is_source_tag(name):
                continue
            tag_votes[name] = tag_votes.get(name, 0) + 1

    if not matched:
        return [], {"kind": "similar_posts", "matchedPosts": 0}

    inherited = [t for t, _ in sorted(tag_votes.items(), key=lambda x: -x[1])]
    evidence = {
        "kind": "similar_posts",
        "matchedPosts": len(matched),
        "posts": sorted(matched, key=lambda x: x["distance"])[:5],
    }
    return inherited, evidence


def _same_shape(a: tuple[int, int] | None, b: tuple[int, int] | None) -> bool:
    # A dHash is only 64 bits, and smooth or gradient-heavy pictures share most
    # of them: a landscape Gelbooru post and a portrait X photo landed 8 bits
    # apart. Copies of one picture keep its shape, so a different aspect ratio
    # (or an unknown one) is a different picture.
    if not a or not b or not all(a) or not all(b):
        return False
    return abs(math.log((a[0] / a[1]) / (b[0] / b[1]))) < 0.05


async def merge_similar_post_tags(
    db, result, phash: str | None, exclude_id: int | None, opts: AutoTagOptions, owner_id: int | None = None,
    size: tuple[int, int] | None = None,
) -> None:
    """Fold near-duplicate posts' tags into ``result`` in place.

    Inheritance is part of auto-tagging, so it is off whenever auto-tagging is:
    with ``enabled`` false a preview must leave the post's tags untouched.
    """
    if not (opts.enabled and opts.inheritSimilarTags and phash):
        return
    inherited_tags, inherited_evidence = await _inherit_tags_from_similar(
        db, phash, exclude_id, opts, owner_id=owner_id, size=size
    )
    if not inherited_tags:
        return
    existing_set = set(result.tags)
    result.tags.extend(t for t in inherited_tags if t not in existing_set)
    for tag in inherited_tags:
        if tag not in result.categories:
            result.categories[tag] = "general"
    result.evidence = {**(result.evidence or {}), "similarPosts": inherited_evidence}
