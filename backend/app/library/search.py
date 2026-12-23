"""Running a search: a page of posts, and the posts before and after one."""
from sqlalchemy import ColumnElement, func, literal, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from ..ai import semantic_analysis_condition
from ..core import normalize_tag
from ..models import Post, PostTag, Tag, TagAlias
from .query import (
    ACCOUNT_KEYS,
    build_conditions,
    fuzzy_name_match,
    not_hidden,
    plain_words,
    posts_with_hash,
    safety_filters,
    searched_hashes,
    searched_tag,
    searched_tag_names,
    tokenize,
)

_MOST_WORDS = 30  # in a visitor's search


def _order_column(sort: str):
    """Map a sort key to the Post column it orders by."""
    return {
        "date": Post.created_at,
        "id": Post.id,
        "size": Post.file_size,
        "width": Post.width,
        "height": Post.height,
    }.get(sort, Post.created_at)


def _alias_target_map(
    session: Session, names: set[str], owner_ids: list[int] | None = None
) -> dict[str, str]:
    """Resolve any of the given normalized search terms that name a TagAlias to its target's name.

    Search matches Tag rows directly, so a query for an aliased spelling (e.g.
    "sango" for a tag merged into "coral_(pokemon)") would otherwise match
    nothing even though tagging a post with it resolves through the alias fine.
    Matching is fuzzy the same way tag names are (an unqualified "sango" finds
    the qualified alias "sango_pokemon"), so this is queried per name rather
    than with a single IN(). Shared by the plain tag-query path and semantic
    expansion, which each normalize their own search terms before calling this.

    ``owner_ids`` scopes the alias lookup to what the caller can see - aliases
    are private per library now, so without this an unrelated user's
    same-named alias could win the tiebreak and misroute the caller's search.
    """
    result: dict[str, str] = {}
    for name in names:
        stmt = (
            select(Tag.name)
            .join(TagAlias, TagAlias.target_id == Tag.id)
            .where(fuzzy_name_match(TagAlias.alias_name, name))
            .order_by(func.length(TagAlias.alias_name).asc())
            .limit(1)
        )
        if owner_ids is not None:
            stmt = stmt.where(TagAlias.owner_id.in_(owner_ids))
        target_name = session.execute(stmt).scalars().first()
        if target_name:
            result[name] = target_name
    return result


def _matching_tag_ids(
    session: Session, names: set[str], alias_map: dict[str, str], *where: ColumnElement[bool]
) -> dict[str, list[int]]:
    """The tags each searched name matches, read once however many statements a search takes."""
    return {
        name: list(session.execute(select(Tag.id).where(*where, searched_tag(name, alias_map))).scalars())
        for name in names
    }


def _semantic_expansion_conditions(
    session: Session, query: str, owner_ids: list[int] | None = None
) -> list:
    """Expand plain-language search words into known tags and saved AI analysis.

    This never runs a model at search time. Each user word becomes an OR group
    of matching tag names and persisted Qwen analysis text; groups are ANDed
    together so "pink bikini" favors posts containing both concepts.

    ``owner_ids`` scopes tag/alias lookups to what the caller can see (own
    library plus anything shared with them).
    """
    normalized_words = [n for n in map(normalize_tag, plain_words(query)) if n]
    # "a red banner" is about a red banner.
    normalized_words = [n for n in normalized_words if n not in {"a", "i"}] or normalized_words
    if not normalized_words:
        return []
    alias_map = _alias_target_map(session, set(normalized_words), owner_ids)

    groups = []
    for normalized in normalized_words:
        # Same normalizer as tag writes: this used to collapse the booru
        # qualifier syntax without merging the runs it created, so
        # "shimakaze_(kancolle)" became "shimakaze__kancolle" and matched
        # nothing. Semantic expansion replaces the plain tag conditions
        # entirely, so a miss here silently returned zero results.
        tag_stmt = (
            select(Tag.name)
            .where(searched_tag(normalized, alias_map))
            .order_by(Tag.usage_count.desc(), Tag.name.asc())
            .limit(24)
        )
        if owner_ids is not None:
            tag_stmt = tag_stmt.where(Tag.owner_id.in_(owner_ids))
        rows = session.execute(tag_stmt).scalars().all()
        tag_names = [name for name in rows if name]
        conditions = []
        if tag_names:
            subq = select(PostTag.c.post_id).join(Tag).where(Tag.name.in_(tag_names))
            conditions.append(Post.id.in_(subq))
        for term in dict.fromkeys((normalized, alias_map.get(normalized, normalized))):
            analysis_condition = semantic_analysis_condition(term)
            if analysis_condition is not None:
                conditions.append(analysis_condition)
        if conditions:
            groups.append(or_(*conditions))
    return groups


def _matching_conditions(
    session: Session,
    query: str,
    semantic_search: bool,
    owner_ids: list[int] | None,
    current_user_id: int | None,
    changeable: ColumnElement[bool] | None,
    hide: str,
) -> list:
    """The WHERE conditions of a search.

    Shared by :func:`search_posts` and :func:`get_post_neighbors` so the gallery
    list and the prev/next navigation always agree on which posts match.
    """
    semantic = _semantic_expansion_conditions(session, query, owner_ids) if semantic_search else []
    if semantic:
        conditions = [*build_conditions(safety_filters(query), {}, {}, current_user_id), *semantic]
    else:
        tokens = tokenize(query)
        names = searched_tag_names(tokens)
        alias_map = _alias_target_map(session, names, owner_ids)
        # A post's tags are those of its own library.
        visible = [Tag.owner_id.in_(owner_ids)] if owner_ids is not None else []
        tag_ids = _matching_tag_ids(session, names, alias_map, *visible)
        # Read once too: each of these looks at every post.
        hash_ids = {
            searched: list(session.execute(posts_with_hash(*searched, changeable=changeable)).scalars())
            for searched in searched_hashes(tokens)
        }
        conditions = build_conditions(query, tag_ids, hash_ids, current_user_id)
    conditions += not_hidden(hide)
    if owner_ids is not None:
        conditions.append(Post.owner_id.in_(owner_ids))
    return conditions


async def get_post_neighbors(
    session: AsyncSession,
    post_id: int,
    query: str = "",
    sort: str = "date",
    sort_order: str = "desc",
    semantic_search: bool = False,
    owner_ids: list[int] | None = None,
    current_user_id: int | None = None,
    changeable: ColumnElement[bool] | None = None,
    hide: str = "",
) -> dict:
    """Return the prev/next post ids around ``post_id`` within a filtered view.

    "prev" and "next" follow display order: prev is the post shown before this
    one in the list, next is the one after. So for the default newest-first
    view, the latest post has no prev (left does nothing) and right advances to
    the next-older post.

    ``owner_ids`` restricts every candidate (including ``post_id`` itself) to
    posts the caller can see - their own plus anything shared with them.
    """
    order_col = _order_column(sort)
    current_conditions = [Post.id == post_id, Post.deleted_at.is_(None)]
    if owner_ids is not None:
        current_conditions.append(Post.owner_id.in_(owner_ids))
    current = (
        await session.execute(select(Post.id, order_col).where(*current_conditions))
    ).first()
    if not current:
        return {"prev": None, "next": None}

    cur_id, cur_val = current[0], current[1]
    conditions = await session.run_sync(
        _matching_conditions, query, semantic_search, owner_ids, current_user_id, changeable, hide
    )
    descending = sort_order != "asc"

    # Strictly-before / strictly-after in value, breaking ties by id. Compared as
    # a pair, which lets SQLite start reading the index at this post.
    position = tuple_(order_col, Post.id)
    current_position = tuple_(literal(cur_val, order_col.type), literal(cur_id))
    less = position < current_position
    greater = position > current_position

    async def first_id(extra, ordering):
        stmt = select(Post.id).where(*conditions, extra).order_by(*ordering).limit(1)
        return (await session.execute(stmt)).scalars().first()

    if descending:  # list is (val desc, id desc): next = smaller, prev = larger
        nxt = await first_id(less, (order_col.desc(), Post.id.desc()))
        prev = await first_id(greater, (order_col.asc(), Post.id.asc()))
    else:  # list is (val asc, id asc): next = larger, prev = smaller
        nxt = await first_id(greater, (order_col.asc(), Post.id.asc()))
        prev = await first_id(less, (order_col.desc(), Post.id.desc()))

    return {"prev": prev, "next": nxt}


async def search_posts(
    session: AsyncSession,
    query: str = "",
    page: int = 1,
    per_page: int = 42,
    sort: str = "date",
    sort_order: str = "desc",
    semantic_search: bool = False,
    owner_ids: list[int] | None = None,
    current_user_id: int | None = None,
    changeable: ColumnElement[bool] | None = None,
    hide: str = "",
) -> tuple[list[Post], int]:
    """Search posts with tag-based query syntax.

    ``owner_ids`` restricts results to posts owned by the caller or shared
    with them; ``None`` means unrestricted (only used by internal/maintenance
    callers, never a user-facing endpoint). ``changeable`` is ``Rights.posts``:
    what those are called on the caller's own computer, and the hashes they had before
    their hidden details were taken out, are searched for hashes too. ``hide``: safety
    levels left out whatever the query says, see HIDE_PATTERN.

    The posts come without their tags and favorites; the list endpoint reads
    those itself with two flat queries instead of hydrating thousands of ORM
    objects per page.
    """
    conditions = await session.run_sync(
        _matching_conditions, query, semantic_search, owner_ids, current_user_id, changeable, hide
    )
    return await session.run_sync(_page_of, conditions, page, per_page, sort, sort_order)


class NotForVisitors(ValueError):
    """A search that only somebody with an account can make."""


def search_for_visitor(
    session: Session,
    allowed: ColumnElement[bool],
    owner_id: int,
    query: str,
    page: int,
    per_page: int,
    sort: str,
    sort_order: str,
    *,
    hide: str = "",
    known_total: int | None = None,
) -> tuple[list[Post], int]:
    """search_posts() for somebody without an account, among the ``allowed`` posts of one library.

    ``allowed`` stands beside the whole query, so no OR in it reaches past. Nor
    can a visitor search what they are not shown and so find out what it says:
    a hash is not looked for in file names and sources, and saved AI analysis
    not at all. Raises NotForVisitors for fav: and pool:, and for a query of
    more words than anybody types, as each one reads through the library's tags.
    ``known_total``: take this for the number of posts found instead of counting them.
    """
    tokens = tokenize(query)
    if any(token.filter_key in ACCOUNT_KEYS for token in tokens):
        raise NotForVisitors("fav: and pool: only work in your own library.")
    if len(tokens) > _MOST_WORDS:
        raise NotForVisitors(f"A search can have {_MOST_WORDS} words at most.")
    names = searched_tag_names(tokens)
    tag_ids = _matching_tag_ids(session, names, _alias_target_map(session, names, [owner_id]), Tag.owner_id == owner_id)
    hash_ids = {
        searched: list(session.execute(posts_with_hash(*searched, named=False)).scalars())
        for searched in searched_hashes(tokens)
    }
    conditions = [Post.owner_id == owner_id, *build_conditions(query, tag_ids, hash_ids), *not_hidden(hide), allowed]
    return _page_of(session, conditions, page, per_page, sort, sort_order, known_total)


def _page_of(
    session: Session,
    conditions: list,
    page: int,
    per_page: int,
    sort: str,
    sort_order: str,
    known_total: int | None = None,
) -> tuple[list[Post], int]:
    # The ids first: finding and sorting them needs only an index, not the posts' rows.
    stmt = select(Post.id).where(*conditions)

    # Apply sorting. Break ties by id (same direction) so the order is stable and
    # matches get_post_neighbors() exactly.
    order_col = _order_column(sort)
    if sort_order == "asc":
        stmt = stmt.order_by(order_col.asc(), Post.id.asc())
    else:
        stmt = stmt.order_by(order_col.desc(), Post.id.desc())

    # Apply pagination
    offset = (page - 1) * per_page
    ids = session.execute(stmt.offset(offset).limit(per_page)).scalars().all()

    if 0 < len(ids) < per_page or (page == 1 and not ids):
        total = offset + len(ids)  # the last page
    elif known_total is not None:
        total = max(known_total, offset + len(ids))
    else:
        total = session.execute(select(func.count(Post.id)).where(*conditions)).scalar() or 0

    rows = session.execute(select(Post).where(Post.id.in_(ids)))
    by_id = {post.id: post for post in rows.scalars()}
    return [by_id[post_id] for post_id in ids if post_id in by_id], total
