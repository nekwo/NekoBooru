"""The tag categories every library starts with."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .tag import TagCategory

# Default tag-category palette every library starts with. Each user gets
# their own copy of these rows (see ensure_default_categories) rather than
# one instance-wide set, matching how tags themselves are now per-user.
DEFAULT_TAG_CATEGORIES = [
    ("general", "#0075f8", 0),
    ("artist", "#f8a100", 1),
    ("character", "#00c853", 2),
    ("copyright", "#d500f9", 3),
    ("meta", "#ff5252", 4),
    # Social handles - the tweet username the extension can save, and
    # whatever other accounts get tagged later. Ordered last so adding
    # it leaves the existing categories' order untouched.
    ("user", "#00bcd4", 5),
]


async def ensure_default_categories(session: AsyncSession, user_id: int) -> None:
    """Seed any of ``DEFAULT_TAG_CATEGORIES`` this user doesn't have yet.

    Adds only what's missing rather than only seeding an empty set: a
    category introduced after a library was created would otherwise never
    appear in it. Called for every user at startup, and for a single user
    right after they're created (bootstrap_admin / create_user).
    """
    result = await session.execute(select(TagCategory.name).where(TagCategory.owner_id == user_id))
    existing = {name for (name,) in result.all()}
    missing = [
        TagCategory(owner_id=user_id, name=name, color=color, order=order)
        for name, color, order in DEFAULT_TAG_CATEGORIES
        if name not in existing
    ]
    if missing:
        session.add_all(missing)
        await session.commit()
