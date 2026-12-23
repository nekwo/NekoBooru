"""Which posts a visitor may see. Nothing else decides it: search, counts, suggestions, single posts and files ask here."""
from __future__ import annotations

from functools import lru_cache

from sqlalchemy import ColumnElement, and_, exists, false, select, union_all
from sqlalchemy.orm import aliased

from ..library import not_blocked
from ..models import Post, PostTag, PublishedBooru, Tag, TagAlias
from ..tags import when_made

_Tag = tuple[int | None, str | None, str]  # as PublishedBooru.excluded_tags has them


def visible_posts(booru: PublishedBooru) -> ColumnElement[bool]:
    """A condition on posts, to stand beside whatever else a query asks for. Whether the booru is open is not asked here.

    What is missing lets nothing out: no rating ticked, no tag chosen without
    ``everything``, a required tag the library no longer has, or an excluded one
    that was deleted and so no longer tells which posts to keep in.
    """
    return _condition(*what_it_shows(booru))


def what_it_shows(booru: PublishedBooru) -> tuple:
    """All that visible_posts() goes by: boorus with the same of it show the same posts."""
    return (
        booru.owner_id,
        tuple(booru.ratings),
        tuple(booru.required_tags),
        tuple((tag_id, made, name) for tag_id, made, name in booru.excluded_tags),
        bool(booru.everything),
    )


# Putting it together takes far longer than asking it, and every picture of a page does.
@lru_cache(maxsize=256)
def _condition(
    owner_id: int, ratings: tuple[str, ...], required: tuple[str, ...], excluded: tuple[_Tag, ...], everything: bool
) -> ColumnElement[bool]:
    if not required and not everything:
        return false()
    return and_(
        Post.owner_id == owner_id,
        Post.deleted_at.is_(None),
        Post.safety.in_(ratings),
        *(_has_tag(_required(owner_id, name)) for name in required),
        *(exists(_still_there(owner_id, tag)) for tag in excluded if tag[0] is not None),
        *([~_has_tag(_excluded(owner_id, excluded))] if excluded else []),
        not_blocked(),
    )


def _has_tag(tag_ids) -> ColumnElement[bool]:
    # An alias: the query around it may be reading post_tags too, and that is another row.
    link = PostTag.alias()
    return exists(
        select(link.c.post_id).where(link.c.post_id == Post.id, link.c.tag_id.in_(tag_ids)).correlate(Post)
    )


def _required(owner_id: int, name: str):
    tag = aliased(Tag)
    return select(tag.id).where(tag.owner_id == owner_id, tag.name == name).correlate(None)


def _still_there(owner_id: int, excluded: _Tag):
    """SELECT the very tag that was excluded, or the one it was merged into. Another of the same name is not on its posts."""
    tag_id, made, _ = excluded
    tag, alias = aliased(Tag), aliased(TagAlias)
    return union_all(
        select(tag.id)
        .where(tag.id == tag_id, when_made(tag).is_not_distinct_from(made), tag.owner_id == owner_id)
        .correlate(None),
        select(alias.target_id)
        .where(
            alias.replaced_tag_id == tag_id, alias.replaced_tag_made.is_not_distinct_from(made), alias.owner_id == owner_id
        )
        .correlate(None),
    )


def _excluded(owner_id: int, tags: tuple[_Tag, ...]):
    """SELECT the ids of these excluded tags, also of one that was renamed or merged into another since."""
    ids = [tag_id for tag_id, _, _ in tags if tag_id is not None]
    names = [name for _, _, name in tags]
    tag, alias = aliased(Tag), aliased(TagAlias)
    # One SELECT each: joined by OR, SQLite reads every tag of the library.
    return union_all(
        select(tag.id).where(tag.id.in_(ids), tag.owner_id == owner_id).correlate(None),
        select(tag.id).where(tag.name.in_(names), tag.owner_id == owner_id).correlate(None),
        select(alias.target_id).where(alias.alias_name.in_(names), alias.owner_id == owner_id).correlate(None),
        select(alias.target_id).where(alias.replaced_tag_id.in_(ids), alias.owner_id == owner_id).correlate(None),
    )
