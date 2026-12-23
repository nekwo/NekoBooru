"""Comments and notes as an account sees them: what was written and, where several people may write, who did."""
from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from ..accounts import read_visible_libraries
from ..models import Comment, Note, Post, User


def with_authors(db: DbSession, user: User, post_id: int, written: Sequence[Comment | Note]) -> list[dict]:
    """What was written on one post, each with ``author``: a name, or None when nobody knows it.

    Also None for the owner of a private library, where nobody else writes.
    """
    names = names_of_authors(db, written)
    if names:
        owner_id = db.scalar(select(Post.owner_id).where(Post.id == post_id))
        if not read_visible_libraries(db, user).is_server_library(owner_id):
            names.pop(owner_id, None)
    return [{**each.to_dict(), "author": names.get(each.author_id)} for each in written]


def names_of_authors(db: DbSession, written: Sequence[Comment | Note]) -> dict[int, str]:
    ids = {each.author_id for each in written} - {None}
    return dict(db.execute(select(User.id, User.username).where(User.id.in_(ids))).tuples().all()) if ids else {}
