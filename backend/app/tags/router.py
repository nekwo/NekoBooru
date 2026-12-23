from dataclasses import dataclass
from typing import Literal, Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session, selectinload

from ..core import get_db, normalize_tag, qualified_display_name
from ..accounts import (
    BROWSE_BOORUS,
    LIBRARY_PATTERN,
    check_may,
    for_signed_in_user,
    get_current_user,
    library_to_manage,
    record_admin_action,
    visible_libraries,
    visible_owner_ids,
)
from ..boorus import fetch_danbooru_aliases, lookup_e621_name, lookup_sankaku_name
from ..models import PublishedBooru, Tag, TagCategory, TagImplication, TagAlias, User
from . import danbooru_aliases
from .aliases import TagAliasConflict, alias_tag, log_posts_with_tag
from .lookup import (
    alias_named,
    booru_closed_without,
    booru_closed_without_alias,
    booru_showing_more_when_renamed,
    booru_showing_more_without,
    booru_showing_more_without_alias,
    category_named,
    tag_named,
)
from .search import add_booru_suggestions, category_colors, search_tags, suggest_visible_tags
from .site_names import name_on_site

router = APIRouter(prefix="/api", tags=["tags"])


@dataclass
class ManagedTags:
    """The library whose tags, categories, aliases and implications a request is about."""

    db: AsyncSession
    user: User
    owner_id: int

    def record(self, about: str) -> None:
        """Tell the other admins of a change to the server library's; call it before the change is committed."""
        if self.owner_id != self.user.id:
            record_admin_action(self.db, self.user, "server_tags_changed", about)


async def managed_tags(
    library: Literal["mine", "server"] = Query("mine", description="Yours, or for admins the server library's"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ManagedTags:
    return ManagedTags(db, current_user, await library_to_manage(db, current_user, library))


def _stored_name(raw: str) -> tuple[str, str | None]:
    """The name a tag is stored and searched under, and the spelling to show."""
    name = normalize_tag(raw)
    if not name:
        raise HTTPException(status_code=400, detail="Tag name is empty")
    return name, qualified_display_name(raw)


async def _refuse_alias_name(db: AsyncSession, owner_id: int, name: str) -> None:
    """A tag under an alias's name could never be used: tagging resolves the alias first."""
    alias = await alias_named(db, owner_id, name)
    if alias:
        raise HTTPException(status_code=409, detail=f"{name} is already an alias of {alias.target.name}")


async def _managed_tag(tags: ManagedTags, name: str) -> Tag:
    tag = await tag_named(tags.db, tags.owner_id, name)
    if not tag:
        raise HTTPException(status_code=404, detail="Tag not found")
    return tag


async def _visible_tag(db: AsyncSession, user: User, name: str, *options) -> Tag:
    """This user's own tag, or else one from a library shared with them."""
    result = await db.execute(
        select(Tag)
        .options(*options)
        .where(Tag.name == name, Tag.owner_id.in_(await visible_owner_ids(db, user)))
        .order_by(Tag.owner_id != user.id, Tag.id)
    )
    tag = result.scalars().first()
    if not tag:
        raise HTTPException(status_code=404, detail="Tag not found")
    return tag


async def _managed_category(tags: ManagedTags, name: str) -> TagCategory:
    category = await category_named(tags.db, tags.owner_id, name)
    if not category:
        raise HTTPException(status_code=400, detail=f"Unknown category: {name}")
    return category


def _refuse_to_close(booru: PublishedBooru, why: str) -> None:
    """Until the caller says closeBooru."""
    _ask_first(booru, "closes_booru", f"{why} it shows nothing until its settings are saved again.")


def _refuse_to_show(booru: PublishedBooru, why: str) -> None:
    """Until the caller says showPosts."""
    _ask_first(booru, "shows_posts", f"{why} its visitors see these posts.")


def _ask_first(booru: PublishedBooru, code: str, what_happens: str) -> None:
    title = booru.title or booru.name
    raise HTTPException(status_code=409, detail={
        "code": code,
        "message": f"The public booru {title} {what_happens}",
        "booru": {"name": booru.name, "title": title},
    })


class CreateTagRequest(BaseModel):
    name: str
    category: str = "general"


class UpdateTagRequest(BaseModel):
    name: Optional[str] = None
    category: Optional[str] = None


class CreateImplicationRequest(BaseModel):
    antecedent: str  # Source tag
    consequent: str  # Implied tag


class CreateAliasRequest(BaseModel):
    alias: str  # Alias name
    target: str  # Canonical tag name
    # Set by Sankaku imports: the alias is Sankaku's own spelling of the target.
    sankakuName: Optional[str] = None


@router.get("/tags")
async def list_tags(
    q: str = Query("", description="Search query"),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
    sort: str = Query("usage"),  # usage, name, date
    order: str = Query("desc"),
    library: str = Query("", pattern=LIBRARY_PATTERN, description="Whose tags: mine, server, user:<name>, or all you may see"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List tags with search and pagination, scoped to what this user can see
    (their own library plus anything shared with them)."""
    owner_ids = list(await visible_libraries(db, current_user, library))
    tags, total = await search_tags(db, owner_ids, q, page, limit, sort, order)

    return {
        "results": [t.to_dict() for t in tags],
        "total": total,
        "page": page,
        "limit": limit,
    }


@router.get("/tags/autocomplete")
async def autocomplete_tags(
    request: Request,
    q: str = Query(..., min_length=1),
    limit: int = Query(10, ge=1, le=50),
    name_parts: bool = Query(False, alias="nameParts"),
    include_remote: bool = Query(False, alias="includeRemote"),
    force_remote: bool = Query(False, alias="forceRemote"),
    library: str = Query("", pattern=LIBRARY_PATTERN, description="Whose tags: mine, user:<name>, or all you may see"),
):
    """Get tag suggestions for autocomplete.

    With ``includeRemote`` the answer is ``{tags, unanswered}``: the local matches with
    suggestions from public boorus among them, for tags this library does not have yet -
    the case local autocomplete cannot help with at all - and the names of the boorus
    that did not answer. Remote rows carry ``remote: true`` and
    the source board's own category, and only appear when the setting is on -
    or with ``forceRemote``, for a field whose whole purpose is finding the
    booru's name for a tag (the Tags page's "Alias of..."). An account that may
    not use boorus gets its own tags alone.
    """

    def suggest(db: Session, user: User) -> tuple[list[dict], dict[str, str] | None]:
        colors = category_colors(db, user) if include_remote and user.can_browse_boorus else None
        return suggest_visible_tags(db, user, q, limit, name_parts=name_parts, library=library), colors

    rows, colors = await for_signed_in_user(request, suggest)
    unanswered: list[str] = []
    if colors is not None:
        rows, unanswered = await add_booru_suggestions(rows, colors, q, limit, force=force_remote)
    return {"tags": rows, "unanswered": unanswered} if include_remote else rows


@router.get("/tags/{tag_name}")
async def get_tag(tag_name: str, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Get a single tag by name - this user's own, or from a library shared with them."""
    tag = await _visible_tag(
        db,
        current_user,
        tag_name,
        selectinload(Tag.category),
        selectinload(Tag.implications_from).selectinload(TagImplication.consequent),
        selectinload(Tag.implications_to).selectinload(TagImplication.antecedent),
        selectinload(Tag.aliases),
    )

    data = tag.to_dict()
    data["implications"] = [impl.consequent.name for impl in tag.implications_from]
    data["impliedBy"] = [impl.antecedent.name for impl in tag.implications_to]
    data["aliases"] = [alias.alias_name for alias in tag.aliases]

    return data


@router.post("/tags")
async def create_tag(
    request: CreateTagRequest, tags: ManagedTags = Depends(managed_tags), db: AsyncSession = Depends(get_db)
):
    """Create a new tag."""
    name, display_name = _stored_name(request.name)
    if await tag_named(db, tags.owner_id, name):
        raise HTTPException(status_code=409, detail="Tag already exists")
    await _refuse_alias_name(db, tags.owner_id, name)
    category = await _managed_category(tags, request.category)

    tag = Tag(owner_id=tags.owner_id, name=name, display_name=display_name, category_id=category.id)
    db.add(tag)
    tags.record(f"{name} added")
    await db.commit()
    await db.refresh(tag, ["category"])

    return tag.to_dict()


@router.post("/tags/{tag_name}/sankaku-name")
async def resolve_sankaku_name(
    tag_name: str, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """Sankaku spells some qualified tags in full (honoka_(dead_or_alive) for honoka_(doa))."""
    tag = await _visible_tag(db, current_user, tag_name)
    name, found = await name_on_site(db, current_user, tag, "sankaku", lookup_sankaku_name)
    return {"sankakuName": name, "found": found}


@router.post("/tags/{tag_name}/e621-name")
async def resolve_e621_name(
    tag_name: str, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """e621 orders two-part names given-name first (yui_hirasawa for hirasawa_yui)
    and spells some qualifiers in full."""
    tag = await _visible_tag(db, current_user, tag_name)
    name, found = await name_on_site(db, current_user, tag, "e621", lookup_e621_name)
    return {"e621Name": name, "found": found}


@router.put("/tags/{tag_name}")
async def update_tag(
    tag_name: str,
    request: UpdateTagRequest,
    show_posts: bool = Query(False, alias="showPosts", description="Also when a public booru shows its posts under the new name"),
    tags: ManagedTags = Depends(managed_tags),
    db: AsyncSession = Depends(get_db),
):
    """Update a tag. One that the library's public booru excludes by its name is renamed as delete_tag() deletes it."""
    tag = await _managed_tag(tags, tag_name)
    changes = (request.name and f"renamed to {request.name}", request.category and f"put under {request.category}")
    tags.record(f"{tag_name} {' and '.join(filter(None, changes))}")

    if request.name is not None:
        new_name, display_name = _stored_name(request.name)
        # Check for conflicts
        if new_name != tag.name:
            if await tag_named(db, tags.owner_id, new_name):
                raise HTTPException(status_code=409, detail="Tag name already taken")
            await _refuse_alias_name(db, tags.owner_id, new_name)
            showing = None if show_posts else await booru_showing_more_when_renamed(db, tag)
            if showing:
                _refuse_to_show(showing, "leaves out the posts with this tag by its name. Under another name")
            tag.name = new_name
            tag.display_name = display_name
        elif display_name:
            tag.display_name = display_name

    if request.category is not None:
        tag.category_id = (await _managed_category(tags, request.category)).id

    await db.commit()
    await db.refresh(tag, ["category"])
    return tag.to_dict()


@router.delete("/tags/{tag_name}")
async def delete_tag(
    tag_name: str,
    close_booru: bool = Query(False, alias="closeBooru", description="Also when a public booru shows nothing without it"),
    show_posts: bool = Query(False, alias="showPosts", description="Also when a public booru shows its posts without it"),
    tags: ManagedTags = Depends(managed_tags),
    db: AsyncSession = Depends(get_db),
):
    """Delete a tag. One that the library's public booru excludes only once the caller knows what this does to it."""
    tag = await _managed_tag(tags, tag_name)
    closed = await booru_closed_without(db, tag)
    if closed and not close_booru:
        _refuse_to_close(closed, "leaves out the posts with this tag. Without the tag")
    showing = None if closed or show_posts else await booru_showing_more_without(db, tag)
    if showing:
        _refuse_to_show(showing, "leaves out the posts with this tag. Without the tag")

    tags.record(f"{tag_name} deleted")
    await db.execute(log_posts_with_tag(tag.id))
    await db.delete(tag)
    await db.commit()
    return {"success": True}


# Tag Categories
@router.get("/tag-categories")
async def list_categories(tags: ManagedTags = Depends(managed_tags), db: AsyncSession = Depends(get_db)):
    """List the library's tag categories - the palette its posts are tagged against."""
    result = await db.execute(
        select(TagCategory).where(TagCategory.owner_id == tags.owner_id).order_by(TagCategory.order)
    )
    categories = list(result.scalars().all())
    return [c.to_dict() for c in categories]


# Tag Implications
@router.get("/tag-implications")
async def list_implications(
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
    tags: ManagedTags = Depends(managed_tags),
    db: AsyncSession = Depends(get_db),
):
    """List the library's tag implications."""
    stmt = (
        select(TagImplication)
        .join(Tag, Tag.id == TagImplication.antecedent_id)
        .where(Tag.owner_id == tags.owner_id)
        .options(
            selectinload(TagImplication.antecedent),
            selectinload(TagImplication.consequent),
        )
        .offset((page - 1) * limit)
        .limit(limit)
    )
    result = await db.execute(stmt)
    implications = list(result.scalars().all())
    return [i.to_dict() for i in implications]


@router.post("/tag-implications")
async def create_implication(
    request: CreateImplicationRequest,
    tags: ManagedTags = Depends(managed_tags),
    db: AsyncSession = Depends(get_db),
):
    """Create a tag implication between two tags of the library."""
    antecedent = await tag_named(db, tags.owner_id, normalize_tag(request.antecedent))
    if not antecedent:
        raise HTTPException(status_code=404, detail=f"Tag not found: {request.antecedent}")
    consequent = await tag_named(db, tags.owner_id, normalize_tag(request.consequent))
    if not consequent:
        raise HTTPException(status_code=404, detail=f"Tag not found: {request.consequent}")

    # Check for existing implication
    existing = await db.execute(
        select(TagImplication).where(
            TagImplication.antecedent_id == antecedent.id,
            TagImplication.consequent_id == consequent.id,
        )
    )
    if existing.scalars().first():
        raise HTTPException(status_code=409, detail="Implication already exists")

    impl = TagImplication(antecedent_id=antecedent.id, consequent_id=consequent.id)
    db.add(impl)
    tags.record(f"{antecedent.name} implies {consequent.name}")
    await db.commit()
    await db.refresh(impl, ["antecedent", "consequent"])

    return impl.to_dict()


@router.delete("/tag-implications/{impl_id}")
async def delete_implication(
    impl_id: int, tags: ManagedTags = Depends(managed_tags), db: AsyncSession = Depends(get_db)
):
    """Delete a tag implication, if its antecedent tag belongs to the library."""
    result = await db.execute(
        select(TagImplication)
        .join(Tag, Tag.id == TagImplication.antecedent_id)
        .where(TagImplication.id == impl_id, Tag.owner_id == tags.owner_id)
    )
    impl = result.scalars().first()

    if not impl:
        raise HTTPException(status_code=404, detail="Implication not found")

    await db.delete(impl)
    tags.record("implication removed")
    await db.commit()
    return {"success": True}


# Tag Aliases
@router.get("/tag-aliases")
async def list_aliases(
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
    tags: ManagedTags = Depends(managed_tags),
    db: AsyncSession = Depends(get_db),
):
    """List the library's tag aliases."""
    stmt = (
        select(TagAlias)
        .options(selectinload(TagAlias.target))
        .where(TagAlias.owner_id == tags.owner_id)
        .offset((page - 1) * limit)
        .limit(limit)
    )
    result = await db.execute(stmt)
    aliases = list(result.scalars().all())
    return [a.to_dict() for a in aliases]


@router.post("/tag-aliases")
async def create_alias(
    request: CreateAliasRequest, tags: ManagedTags = Depends(managed_tags), db: AsyncSession = Depends(get_db)
):
    """Create a tag alias pointing at one of the library's tags.

    An alias name that is already a tag is merged into the target: its posts
    move over and the old tag is removed. A target that does not exist yet
    takes over the alias tag by renaming it.
    """
    tags.record(f"{request.alias} is an alias of {request.target}")
    try:
        result = await alias_tag(
            db, tags.owner_id, request.alias, request.target, sankaku_name=request.sankakuName
        )
    except TagAliasConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {**result.alias.to_dict(), "mergedPosts": result.merged_posts, "renamed": result.renamed}


class AliasSyncPair(BaseModel):
    alias: str
    target: str


class AliasSyncApplyRequest(BaseModel):
    pairs: list[AliasSyncPair]


@router.post("/tag-aliases/danbooru-sync/preview")
async def preview_danbooru_alias_sync(
    tags: ManagedTags = Depends(managed_tags), db: AsyncSession = Depends(get_db)
):
    """What Danbooru's current aliases would merge, rename or add here. Changes nothing."""
    check_may(tags.user, BROWSE_BOORUS)
    try:
        pairs = await fetch_danbooru_aliases()
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Could not read Danbooru's aliases: {exc}") from exc
    return await danbooru_aliases.preview_alias_sync(db, tags.owner_id, pairs)


@router.post("/tag-aliases/danbooru-sync/apply")
async def apply_danbooru_alias_sync(
    request: AliasSyncApplyRequest,
    tags: ManagedTags = Depends(managed_tags),
    db: AsyncSession = Depends(get_db),
):
    """Apply the preview's pairs the user kept."""
    pairs = [(pair.alias, pair.target) for pair in request.pairs]
    tags.record(f"{len(pairs)} aliases taken over from Danbooru")
    await db.commit()  # each pair is saved, or given up, by itself
    return await danbooru_aliases.apply_alias_sync(db, tags.owner_id, pairs)


@router.delete("/tag-aliases/{alias_id}")
async def delete_alias(
    alias_id: int,
    close_booru: bool = Query(False, alias="closeBooru", description="Also when a public booru shows nothing without it"),
    show_posts: bool = Query(False, alias="showPosts", description="Also when a public booru shows more posts without it"),
    tags: ManagedTags = Depends(managed_tags),
    db: AsyncSession = Depends(get_db),
):
    """Delete a tag alias. One that keeps posts out of the public booru is kept like an excluded tag, see delete_tag()."""
    result = await db.execute(
        select(TagAlias).where(TagAlias.id == alias_id, TagAlias.owner_id == tags.owner_id)
    )
    alias = result.scalars().first()

    if not alias:
        raise HTTPException(status_code=404, detail="Alias not found")
    closed = await booru_closed_without_alias(db, alias)
    if closed and not close_booru:
        _refuse_to_close(closed, "leaves out the posts of the tag that became this alias. Without the alias")
    showing = None if closed or show_posts else await booru_showing_more_without_alias(db, alias)
    if showing:
        _refuse_to_show(showing, "leaves out the posts this alias stands for. Without the alias")

    tags.record(f"{alias.alias_name} is no longer an alias")
    await db.delete(alias)
    await db.commit()
    return {"success": True}
